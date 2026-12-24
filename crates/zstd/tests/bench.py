#!/usr/bin/env python3
"""The speed and ratio of `//zstd/compress`, beside libzstd 1.4.8's.

Usage, from crates/, after `../bin/bazel build //zstd/...`:

    python3 zstd/tests/bench.py                 # ratio and MB/s at levels 1 to 15: ours, and libzstd's
    python3 zstd/tests/bench.py --levels 1,3    # some levels
    python3 zstd/tests/bench.py --decompress    # also the speed of our `decompress`
    python3 zstd/tests/bench.py --profile       # where `compress` spends its time, by function
    python3 zstd/tests/bench.py --hot FUNCTION  # and within one function, by instruction
    python3 zstd/tests/bench.py --save DIR      # save what `compress` writes for the check inputs
    python3 zstd/tests/bench.py --check DIR     # and compare with a saved folder, byte for byte

The inputs are made the same way on every run, from files in this workspace:
- text: the files of the Rattle repository (`rattle/`) that `git ls-files` lists with the
  extensions .rs, .antt and .rt, in its order (sorted by path), concatenated, the first 8,000,000
  bytes;
- binary: the first 3,000,000 bytes of `bin/antt`, the AnTT checker. It changes when AnTT is
  rebuilt, so the script prints a hash of each input.

The check inputs, for `--save` and `--check`, are those two, the inputs of `against_libzstd.py`
(its corpus with seed 1, and the extra inputs of its compressor test), and slices of many sizes of
the text, the binary and bytes at random (seeded), so that blocks with few or many sequences and
literals, and inputs of one block or more, all occur.

Both compressors run as processes, the same way, so that the comparison is like for like: our
`compress -LEVEL`, and libzstd's `ZSTD_compress` at the same level in `zprocess.c`,
next to this script, which reads and writes as `compress` does and which it builds with `cc` against
`libzstd.so.1`. (Until 2026-12-23 it was `zfilter.c`, which reads its input more slowly than our
program and so made libzstd look slower than it is.) Each reads its input
from a file and writes to a pipe, pinned to one core (`--core`, by `taskset`), and each time is the
best of `--reps` runs. The
profiler is `sample.c`, also built with `cc`; `--profile`, `--hot`, `--save` and `--check` run
`compress` at `--level`, the default 3.
"""

import argparse
import bisect
import collections
import ctypes
import hashlib
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CRATES = os.path.dirname(os.path.dirname(HERE))
WORKSPACE = os.path.dirname(CRATES)
COMPRESS = os.path.join(CRATES, "bazel-bin/zstd/compress/compress")
DECOMPRESS = os.path.join(CRATES, "bazel-bin/zstd/decompress/decompress")
RATTLE = os.path.join(WORKSPACE, "rattle")
ANTT = os.path.join(WORKSPACE, "bin", "antt")

z = ctypes.CDLL("libzstd.so.1")
z.ZSTD_compressBound.restype = ctypes.c_size_t
z.ZSTD_compressBound.argtypes = [ctypes.c_size_t]
z.ZSTD_compress.restype = ctypes.c_size_t
z.ZSTD_compress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
z.ZSTD_isError.restype = ctypes.c_uint
z.ZSTD_isError.argtypes = [ctypes.c_size_t]


# ---- inputs

def text_input():
    """The first 8,000,000 bytes of Rattle's sources, in `git ls-files` order."""
    names = subprocess.run(["git", "-C", RATTLE, "ls-files", "-z", "*.rs", "*.antt", "*.rt"],
                           capture_output=True, check=True).stdout.split(b"\0")
    parts, size = [], 0
    for name in names:
        if not name:
            continue
        with open(os.path.join(RATTLE.encode(), name), "rb") as f:
            part = f.read()
        parts.append(part)
        size += len(part)
        if size >= 8_000_000:
            break
    return b"".join(parts)[:8_000_000]


def binary_input():
    """The first 3,000,000 bytes of the AnTT checker."""
    with open(ANTT, "rb") as f:
        return f.read(3_000_000)


def bench_inputs():
    return [("text", text_input()), ("binary", binary_input())]


def check_inputs(bench):
    """(name, bytes) for each input of `--save` and `--check`."""
    text, binary = bench[0][1], bench[1][1]
    inputs = list(bench)
    # against_libzstd.py's inputs
    sys.path.insert(0, HERE)
    import against_libzstd
    rng = random.Random(1)
    inputs += [("corpus " + name, data) for name, data in against_libzstd.corpus(rng, False)]
    rng = random.Random(2)
    inputs += [
        ("128 KiB of zeros", bytes(131072)),
        ("128 KiB and 1 of zeros", bytes(131073)),
        ("300 KB at random", rng.randbytes(300_000)),
        ("a run, then bytes at random", b"a" * 70_000 + rng.randbytes(70_000)),
        ("a pattern of 3 bytes", b"abc" * 100_000),
        ("two frames' input", b"first frame\n" * 10 + bytes(range(200)) * 50),
    ]
    # slices of many sizes: around the limits of 1 stream of literals (1024), the 4-bit weights
    # (128 symbols), the predefined tables (64 sequences), Size_Format 2 (16 KiB) and a block
    # (128 KiB)
    sizes = [2, 3, 4, 5, 7, 8, 9, 16, 31, 64, 100, 127, 128, 129, 255, 256, 500, 1000, 1023, 1024,
             1025, 2000, 4095, 4096, 5000, 10000, 16383, 16384, 16385, 30000, 65535, 65536, 100000,
             131071, 131072, 131073, 200000, 262144, 262145, 400000, 1000000]
    noise = random.Random(3).randbytes(1_000_000)
    for size in sizes:
        for name, source in (("text", text), ("binary", binary), ("random", noise)):
            at = (size * 7919) % (len(source) - size + 1)
            inputs.append((f"{name} {size} at {at}", source[at:at + size]))
    # text with bytes at random mixed in, and a binary's bytes in a skewed order
    mixed = bytearray(text[:500_000])
    for i in range(0, len(mixed), 97):
        mixed[i] = noise[i % len(noise)]
    inputs.append(("text with noise", bytes(mixed)))
    inputs.append(("binary, sorted runs", bytes(sorted(binary[:200_000]))))
    seen, out = set(), []
    for name, data in inputs:
        if data not in seen:
            seen.add(data)
            out.append((name, data))
    return out


def file_name(name):
    return "".join(c if c.isalnum() or c in "-." else "_" for c in name)


# ---- timing

def run_ours(command, path, reps, core=None):
    """The output and the best time of the command with the file as standard input."""
    if isinstance(command, str):
        command = [command]
    if core is not None:
        command = ["taskset", "-c", str(core)] + command
    best, out = 1e9, None
    for _ in range(reps):
        with open(path, "rb") as f:
            t = time.perf_counter()
            r = subprocess.run(command, stdin=f, stdout=subprocess.PIPE)
            t = time.perf_counter() - t
        if r.returncode != 0:
            raise RuntimeError(f"{command} exited with {r.returncode}")
        best, out = min(best, t), r.stdout
    return out, best


def build_filter(tmp):
    """libzstd's `ZSTD_compress` as a process, like ours: `zprocess LEVEL < input > output`."""
    exe = os.path.join(tmp, "zprocess")
    subprocess.run(["cc", "-O2", "-o", exe, os.path.join(HERE, "zprocess.c"), "-l:libzstd.so.1"], check=True)
    return exe


def libzstd(data, level, reps):
    """In this process, through ctypes: only for streams to decode, not for timing."""
    cap = z.ZSTD_compressBound(len(data))
    dst = ctypes.create_string_buffer(cap)
    n = z.ZSTD_compress(dst, cap, data, len(data), level)
    if z.ZSTD_isError(n):
        raise RuntimeError("ZSTD_compress failed")
    return dst.raw[:n], None


def bench(args, inputs, tmp):
    levels = [int(x) for x in args.levels.split(",")] if args.levels else []
    zprocess = build_filter(tmp)
    header = f"{'':8} {'level':>5} {'ours':>18} {'libzstd':>18} {'time, ours / libzstd':>21}"
    if args.decompress:
        header += f"  {'decompress, ours':>18} {'decompress, libzstd':>20}"
    print(header)
    for name, data in inputs:
        path = os.path.join(tmp, name)
        with open(path, "wb") as f:
            f.write(data)
        mb = len(data) / 1e6
        for level in levels:
            stream, t = run_ours([args.compress, f"-{level}"], path, args.reps, args.core)
            theirs, u = run_ours([zprocess, str(level)], path, args.reps, args.core)
            row = (f"{name:8} {level:5} {100 * len(stream) / len(data):6.2f}% {mb / t:5.0f} MB/s"
                   f" {100 * len(theirs) / len(data):6.2f}% {mb / u:5.0f} MB/s {t / u:21.2f}")
            if args.decompress:
                for k, s in enumerate([stream, theirs]):
                    spath = os.path.join(tmp, f"{name}.{k}.zst")
                    with open(spath, "wb") as f:
                        f.write(s)
                    back, t = run_ours(args.decompress_prog, spath, args.reps, args.core)
                    if back != data:
                        raise RuntimeError(f"decompress gave the wrong bytes for {name}")
                    row += f"  {mb / t:13.0f} MB/s"
            print(row)


# ---- profile

def build_sampler(tmp):
    exe = os.path.join(tmp, "sample")
    subprocess.run(["cc", "-O2", "-o", exe, os.path.join(HERE, "sample.c")], check=True)
    return exe


def symbols(prog):
    """(address, name) of each function, sorted."""
    out = []
    for line in subprocess.run(["nm", "-C", prog], capture_output=True, text=True, check=True).stdout.splitlines():
        p = line.split(" ", 2)
        if len(p) == 3 and p[1] in "tTwW":
            out.append((int(p[0], 16), p[2]))
    out.sort()
    return out


def samples(sampler, prog, path, reps, level=None):
    out = []
    for _ in range(reps):
        run = subprocess.run([sampler, path, prog] + ([f"-{level}"] if level is not None else []),
                             capture_output=True, text=True)
        out += [int(x, 16) for x in run.stdout.split()]
    return out


def profile(args, inputs, tmp):
    sampler = build_sampler(tmp)
    syms = symbols(args.compress)
    addrs = [a for a, _ in syms]
    tables = []
    for name, data in inputs:
        path = os.path.join(tmp, name)
        with open(path, "wb") as f:
            f.write(data)
        c = collections.Counter()
        got = samples(sampler, args.compress, path, args.profile_reps, args.level)
        for a in got:
            i = bisect.bisect_right(addrs, a) - 1
            c[syms[i][1] if i >= 0 else "?"] += 1
        tables.append((name, c, len(got)))
    names = collections.Counter()
    for _, c, n in tables:
        for f, k in c.items():
            names[f] += k / n
    print("| Function | " + " | ".join(name for name, _, _ in tables) + " |")
    print("|---|" + "---|" * len(tables))
    for f, _ in names.most_common(args.top):
        print(f"| `{f[:100]}` | " + " | ".join(f"{100 * c[f] / n:.1f}%" for _, c, n in tables) + " |")
    print("| samples | " + " | ".join(str(n) for _, _, n in tables) + " |")


def hot(args, inputs, tmp):
    """Each instruction's share of the function's samples."""
    sampler = build_sampler(tmp)
    syms = symbols(args.compress)
    starts = [a for a, n in syms if n == args.hot]
    if not starts:
        sys.exit(f"no function named {args.hot!r}; see the names that --profile prints")
    start = starts[0]
    end = min(a for a, _ in syms if a > start)
    name, data = inputs[0]
    path = os.path.join(tmp, name)
    with open(path, "wb") as f:
        f.write(data)
    got = samples(sampler, args.compress, path, args.profile_reps, args.level)
    c = collections.Counter(a for a in got if start <= a < end)
    n = sum(c.values())
    print(f"{args.hot} on {name}: {n} of {len(got)} samples")
    dis = subprocess.run(["objdump", "-d", "--no-show-raw-insn", f"--start-address={start:#x}",
                          f"--stop-address={end:#x}", args.compress], capture_output=True, text=True).stdout
    for line in dis.splitlines():
        p = line.strip().split(":", 1)
        try:
            a = int(p[0], 16)
        except ValueError:
            continue
        print(f"{100 * c.get(a, 0) / n if n else 0:5.1f} {line.strip()}")


# ---- saved outputs

def save_or_check(args, inputs, tmp):
    folder = args.save or args.check
    if args.save:
        os.makedirs(folder, exist_ok=True)
    same = differ = 0
    for name, data in inputs:
        path = os.path.join(tmp, "input")
        with open(path, "wb") as f:
            f.write(data)
        stream, _ = run_ours([args.compress, f"-{args.level}"], path, 1)
        target = os.path.join(folder, file_name(name) + ".zst")
        if args.save:
            with open(target, "wb") as f:
                f.write(stream)
            continue
        if not os.path.exists(target):
            print(f"MISSING {target}")
            differ += 1
            continue
        with open(target, "rb") as f:
            saved = f.read()
        if saved == stream:
            same += 1
        else:
            differ += 1
            at = next((i for i, (a, b) in enumerate(zip(saved, stream)) if a != b), min(len(saved), len(stream)))
            print(f"DIFFERS {name}: {len(stream)} bytes, saved {len(saved)}, first difference at byte {at}")
    if args.save:
        print(f"saved {len(inputs)} outputs in {folder}")
        return 0
    print(f"{same} the same, {differ} different, of {len(inputs)}")
    return 1 if differ else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--compress", default=COMPRESS, help="the compressor to run")
    parser.add_argument("--decompress-prog", default=DECOMPRESS, help="the decompressor to run")
    parser.add_argument("--reps", type=int, default=3, help="runs of each timing, of which the best counts")
    parser.add_argument("--levels", default=",".join(map(str, range(1, 16))), help="the levels to time, ours and libzstd's")
    parser.add_argument("--level", type=int, default=3, help="the level of --profile, --hot, --save and --check")
    parser.add_argument("--core", type=int, default=2, help="the core to pin each process to")
    parser.add_argument("--decompress", action="store_true", help="also time `decompress`")
    parser.add_argument("--profile", action="store_true", help="the share of each function in the time of `compress`")
    parser.add_argument("--hot", metavar="FUNCTION", help="the profile of one function, on the text")
    parser.add_argument("--profile-reps", type=int, default=10, help="runs of the profiler")
    parser.add_argument("--top", type=int, default=15, help="the profile's rows")
    parser.add_argument("--only", choices=["text", "binary"], help="time or profile one input")
    parser.add_argument("--save", metavar="DIR", help="save what `compress` writes for the check inputs")
    parser.add_argument("--check", metavar="DIR", help="compare what `compress` writes with a saved folder")
    args = parser.parse_args()
    inputs = bench_inputs()
    for name, data in inputs:
        print(f"{name}: {len(data)} bytes, sha256 {hashlib.sha256(data).hexdigest()[:16]}")
    tmp = tempfile.mkdtemp(prefix="zstd-bench-")
    try:
        if args.save or args.check:
            return save_or_check(args, check_inputs(inputs), tmp)
        if args.only:
            inputs = [i for i in inputs if i[0] == args.only]
        if args.hot:
            hot(args, inputs, tmp)
        elif args.profile:
            profile(args, inputs, tmp)
        else:
            bench(args, inputs, tmp)
        return 0
    finally:
        shutil.rmtree(tmp)


if __name__ == "__main__":
    sys.exit(main())
