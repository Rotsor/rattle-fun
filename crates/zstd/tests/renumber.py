#!/usr/bin/env python3
"""Tests what `--exact=1.5.7` does with inputs of more than 3500 MiB (`encoder/src/renumber.rt`) on small ones.

libzstd lowers the indexes in its tables before a block whose end has an index over ZSTD_CURRENT_MAX. This builds a copy of libzstd 1.5.7
that has three of its constants in variables: that limit, a largest windowLog, so that the limit can be low, and the
windowLog from which long-distance matching is on. `tests/loop` takes the same three (`encoder::Limits`), and the frames have to be the same, byte for
byte. The copy also counts how often it lowered the indexes. The source in `corpus/` stays as it is.

Usage, from crates/, after `../bin/bazel build //zstd/tests/loop`:

    python3 zstd/tests/renumber.py                      # every level, on inputs of 1 to 5 MB: some minutes
    python3 zstd/tests/renumber.py --inputs 40 --seed 7
    python3 zstd/tests/renumber.py --wide               # with libzstd's own windows, so inputs of up to 700 MB: long
    python3 zstd/tests/renumber.py --often              # against ZSTD_WINDOW_OVERFLOW_CORRECT_FREQUENTLY too

`--often` compares with a second copy, of which only that macro is set, which is libzstd's own way to test this. It lowers the indexes at
other moments than ours, and the frames are the same all the same: libzstd means what it finds not to depend on that.

That the limits are really `LIMITS` in `compress`, and what happens near 2^32, only `exact.py --large` tests.
"""

import argparse
import collections
import concurrent.futures
import ctypes
import glob
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time

import exact

LOOP = os.path.join(exact.CRATES, "bazel-bin/zstd/tests/loop/loop")
MB = 1 << 20
LEVELS = [-131072, -1000, -20, -3, -1, *range(1, 23)]
NAMES = ["fast", "dfast", "greedy", "lazy", "lazy2", "btlazy2", "btopt", "btultra", "btultra2"]

# Each has to occur exactly once in its file.
PATCHES = [
    ("compress/zstd_compress_internal.h", "#define ZSTD_CURRENT_MAX (MEM_64bits() ? 3500U MB : 2000U MB)",
     "extern __thread U32 test_index, test_window, test_far, test_count, test_far_count, test_strategy;\n#define ZSTD_CURRENT_MAX test_index"),
    ("compress/zstd_compress.c", "    return (cParams->strategy >= ZSTD_btopt && cParams->windowLog >= 27) ?",
     "    return (cParams->strategy >= ZSTD_btopt && cParams->windowLog >= test_far) ?"),
    ("compress/zstd_compress.c", "static ZSTD_ParamSwitch_e ZSTD_resolveEnableLdm(",
     "__thread U32 test_index = 3500U << 20, test_window = 27, test_far = 27, test_count, test_far_count, test_strategy;\n"
     "void test_limits(U32 index, U32 window, U32 far) { test_index = index; test_window = window; test_far = far; test_count = test_far_count = 0; }\n"
     "U32 test_counted(int which) { return which == 0 ? test_count : which == 1 ? test_far_count : test_strategy; }\n"
     "static ZSTD_ParamSwitch_e ZSTD_resolveEnableLdm("),
    ("compress/zstd_compress.c", "        U32 const correction = ZSTD_window_correctOverflow(&ms->window, cycleLog, maxDist, ip);",
     "        U32 const correction = (test_count++, ZSTD_window_correctOverflow(&ms->window, cycleLog, maxDist, ip));"),
    ("compress/zstd_ldm.c", "            U32 const ldmHSize = 1U << params->hashLog;\n            U32 const correction",
     "            U32 const ldmHSize = (test_far_count++, 1U << params->hashLog);\n            U32 const correction"),
    # the table that a window of 2^27 bytes has
    ("compress/zstd_ldm.c", "params->windowLog - params->hashRateLog, ZSTD_HASHLOG_MAX);", "27 - params->hashRateLog, ZSTD_HASHLOG_MAX);"),
    # the window, before it is adjusted to the input's size
    ("compress/zstd_compress.c", "        return ZSTD_adjustCParams_internal(cp, srcSizeHint, dictSize, mode, ZSTD_ps_auto);",
     "        if (cp.windowLog > test_window) cp.windowLog = test_window;\n        test_strategy = cp.strategy;\n"
     "        return ZSTD_adjustCParams_internal(cp, srcSizeHint, dictSize, mode, ZSTD_ps_auto);"),
]


def patched(folder, often):
    """The copy of libzstd 1.5.7, built in the folder"""
    name = "often" if often else "limits"
    source, path = os.path.join(folder, name), os.path.join(folder, name + ".so")
    shutil.copytree(os.path.join(exact.WORKSPACE, "corpus", "libzstd", "1.5.7", "source"), source)
    for file, old, new in PATCHES:
        file = os.path.join(source, file)
        text = open(file).read()
        assert text.count(old) == 1, f"{old!r} occurs {text.count(old)} times"
        open(file, "w").write(text.replace(old, new))
    files = [f for part in ("common", "compress") for f in glob.glob(os.path.join(source, part, "*.c"))]
    subprocess.run(["cc", "-O3", "-shared", "-fPIC", "-Wl,-Bsymbolic", "-DZSTD_DISABLE_ASM",
                    *(["-DZSTD_WINDOW_OVERFLOW_CORRECT_FREQUENTLY=1"] if often else []), *files, "-o", path], check=True)
    z = ctypes.CDLL(path)
    z.ZSTD_compressBound.restype = z.ZSTD_compress.restype = ctypes.c_size_t
    z.ZSTD_compressBound.argtypes = z.ZSTD_isError.argtypes = [ctypes.c_size_t]
    z.ZSTD_compress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int]
    z.test_limits.argtypes = [ctypes.c_uint] * 3
    return z


def theirs(z, data, level, limits):
    """The copy's frame, and how often it lowered the indexes, those of the long-distance table, and its strategy"""
    cap = z.ZSTD_compressBound(len(data))
    dst = ctypes.create_string_buffer(cap)
    z.test_limits(*limits)
    n = z.ZSTD_compress(dst, cap, data, len(data), level)
    assert not z.ZSTD_isError(n)
    return ctypes.string_at(dst, n), [z.test_counted(k) for k in range(3)]


def parameters(level, window):
    """The logs of the window and of the cycle, by LIBZSTD_157 in `levels.rt`, for more than 256 KB and that largest windowLog"""
    text = open(os.path.join(exact.HERE, "..", "encoder", "src", "levels.rt")).read()
    if level < 0:
        wlog, clog, bt = 19, 12, False
    else:
        table = text[text.index("const LIBZSTD_157"):]
        row = re.findall(r"\((\d+), (\d+), \d+, \d+, \d+, \d+, (\w+)\)", table)[level - 1]
        wlog, clog, bt = int(row[0]), int(row[1]), row[2].startswith("BT")
    wlog = min(wlog, window)
    return wlog, min(clog - bt, wlog)


def cases(rng, inputs, wide):
    """Each input at every level, with limits as low as libzstd's formula allows and some higher ones"""
    text, binary = exact.sources()
    for i in range(inputs):
        for level in LEVELS:
            window = 27 if wide else rng.choice([17, 17, 18, 19])
            wlog, cycle = parameters(level, window)
            # the window has to be in the input when the indexes are lowered, also for btultra2, whose are up to 128 KiB larger
            least = (1 << wlog) + (2 << cycle) + 3 * 131072 + 16
            index = least + rng.choice([0, 0, 1, rng.randrange(100_000), rng.randrange(2 * MB)])
            size = index + rng.choice([-131074, -3, -2, -1, 0, 1, 131072]) if rng.random() < 0.15 else 2 * index + rng.randrange(6 * MB)
            # only btultra2 has long-distance matching, at level 22, and its parameters differ by strategy
            far = wlog if level >= 19 and rng.random() < 0.6 else 27
            yield f"input {i}", made_up(rng, text, binary, size), level, (index, window, far)


def made_up(rng, text, binary, size):
    """Pieces of all kinds and copies from near and far, some farther than the window"""
    out = bytearray()
    while len(out) < size:
        k = rng.random()
        if k < 0.35 and len(out) > 100:
            n = rng.choice([40, 1000, 30_000, 300_000, size // 6 + 1])
            back = rng.randrange(1, min(len(out), rng.choice([1 << 10, 1 << 17, (1 << 17) + 300, 1 << 18, 1 << 19, 1 << 30])) + 1)
            piece = bytearray(out[len(out) - back:][:rng.randrange(1, n + 1)])
            for _ in range(len(piece) // rng.choice([30, 1000, 1 << 30])):
                piece[rng.randrange(len(piece))] = rng.randrange(256)
            out += piece
        elif k < 0.45:
            out += bytes([rng.randrange(256)]) * rng.choice([100, 9000, 200_000])
        elif k < 0.5:
            out += rng.randbytes(rng.choice([20, 3000, 200_000]))
        elif k < 0.6:
            out += exact.repeats(rng, 20_000, text)
        else:
            a = rng.randrange(1 << 22)
            out += rng.choice([text, binary])[a:a + rng.choice([500, 50_000, 400_000])]
    return bytes(out[:size])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--inputs", type=int, default=10, help="how many for each level")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--levels", help="only these, as in 1,3 or, with a negative one first, --levels=-3,1")
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--often", action="store_true")
    parser.add_argument("--loop", default=LOOP)
    parser.add_argument("--workers", type=int, default=0)
    args = parser.parse_args()
    if args.levels:
        LEVELS[:] = [int(k) for k in args.levels.split(",")]
    started, failures = time.time(), 0
    frames, lowered, far, size = (collections.Counter() for _ in range(4))
    with tempfile.TemporaryDirectory() as folder:
        z, z_often = patched(folder, False), patched(folder, True) if args.often else None

        def one(name, data, level, limits):
            path = os.path.join(folder, f"{name}-{level}")
            with open(path, "wb") as f:
                f.write(data)
            run = subprocess.run([args.loop, f"{level}y/" + "/".join(map(str, limits)), "1", path], capture_output=True)
            os.unlink(path)
            want, counted = theirs(z, data, level, limits)
            wrong = "loop failed" if run.returncode else None if run.stdout == want else exact.difference(run.stdout, want)
            if z_often and not wrong:
                other, counted_often = theirs(z_often, data, level, (3500 << 20, limits[1], limits[2]))
                if other != want:
                    wrong = "ZSTD_WINDOW_OVERFLOW_CORRECT_FREQUENTLY gives another frame"
                counted.append(counted_often[0])
            return wrong, counted

        # as many at once as leave room for the inputs' copies, the frames and the tables
        workers = args.workers or (2 if args.wide else 10)
        with concurrent.futures.ThreadPoolExecutor(workers) as pool:
            jobs = collections.deque()
            rng = random.Random(args.seed)
            made = cases(rng, args.inputs, args.wide)

            def finish():
                nonlocal failures
                name, n, level, limits, job = jobs.popleft()
                wrong, counted = job.result()
                strategy = NAMES[counted[2] - 1]
                frames[strategy] += 1
                lowered[strategy] += counted[0]
                far[strategy] += counted[1]
                size[strategy] += n
                if wrong:
                    failures += 1
                    print(f"FAIL {level} on {name} of seed {args.seed}, {n} bytes, limits {limits}, lowered {counted[0]} times: {wrong}", flush=True)
            for name, data, level, limits in made:
                jobs.append((name, len(data), level, limits, pool.submit(one, name, data, level, limits)))
                if len(jobs) >= workers + 1:
                    finish()
            while jobs:
                finish()
    for strategy in NAMES:
        if frames[strategy]:
            print(f"  {strategy}: {frames[strategy]} frames of {size[strategy]} bytes, indexes lowered {lowered[strategy]} times"
                  + (f", and {far[strategy]} times in the long-distance table" if far[strategy] else ""))
    print(f"lowered limits, seed {args.seed}: {sum(frames.values())} frames, {sum(lowered.values())} times lowered, "
          f"{time.time() - started:.0f}s, {failures} failures")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
