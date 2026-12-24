#!/usr/bin/env python3
"""Tests the reference decoder (`//zstd/reference`) against libzstd.

1. Streams that libzstd writes, over many inputs and settings, must decode to their input.
2. Corrupted streams: whenever both decoders accept one, they must give the same bytes. Where only
   one of them accepts, it is reported by kind, since the reference follows RFC 8878 and libzstd
   is looser in places.
3. The program `//zstd/decompress`, one stream at a time: it must exit with 0 and write what the
   reference gives, or exit with 2 and write nothing where the reference refuses, and exit with 1
   when a write fails.
4. The program `//zstd/compress`, on each input: it must exit with 0, write no more than its bound,
   and both libzstd and the reference must decode what it writes to the input. It must exit with 1
   when a write fails.
5. The same at each level, `compress -0` to `compress -15`; the sizes are printed beside libzstd's
   at the same level.
6. `compress --exact=VERSION`, for 1.4.8 and 1.5.7: byte for byte what that `ZSTD_compress` writes at the same level, wherever
   `encoder::covers` says so, and a warning on standard error elsewhere, which may fail to be written.
   Without `--exact`, no warning. The inputs, and more ways to run them, are in `exact.py`.

Usage, from crates/:  python3 zstd/tests/against_libzstd.py [--quick] [--seed N]
"""

import argparse
import collections
import concurrent.futures
import ctypes
import os
import random
import struct
import subprocess
import sys
import time

import exact

HERE = os.path.dirname(os.path.abspath(__file__))
CRATES = os.path.dirname(os.path.dirname(HERE))
REFERENCE = os.path.join(CRATES, "bazel-bin/zstd/reference/reference")
DECOMPRESS = os.path.join(CRATES, "bazel-bin/zstd/decompress/decompress")
COMPRESS = os.path.join(CRATES, "bazel-bin/zstd/compress/compress")
ANTT = os.path.join(os.path.dirname(CRATES), "bin/antt")
REPO = os.path.join(os.path.dirname(CRATES), "rattle")

z = ctypes.CDLL("libzstd.so.1")
z.ZSTD_compressBound.restype = ctypes.c_size_t
z.ZSTD_compressBound.argtypes = [ctypes.c_size_t]
z.ZSTD_isError.restype = ctypes.c_uint
z.ZSTD_isError.argtypes = [ctypes.c_size_t]
z.ZSTD_getErrorName.restype = ctypes.c_char_p
z.ZSTD_getErrorName.argtypes = [ctypes.c_size_t]
z.ZSTD_createCCtx.restype = ctypes.c_void_p
z.ZSTD_freeCCtx.argtypes = [ctypes.c_void_p]
z.ZSTD_CCtx_setParameter.restype = ctypes.c_size_t
z.ZSTD_CCtx_setParameter.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
z.ZSTD_CCtx_setPledgedSrcSize.restype = ctypes.c_size_t
z.ZSTD_CCtx_setPledgedSrcSize.argtypes = [ctypes.c_void_p, ctypes.c_ulonglong]
z.ZSTD_compress2.restype = ctypes.c_size_t
z.ZSTD_compress2.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
z.ZSTD_compressStream2.restype = ctypes.c_size_t
z.ZSTD_decompress.restype = ctypes.c_size_t
z.ZSTD_decompress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
z.ZSTD_XXH64.restype = ctypes.c_ulonglong
z.ZSTD_XXH64.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulonglong]

# zstd.h, 1.4
C_LEVEL, C_WINDOW_LOG, C_STRATEGY = 100, 101, 107
C_LDM = 160
C_CONTENT_SIZE, C_CHECKSUM, C_DICT_ID = 200, 201, 202
E_CONTINUE, E_FLUSH, E_END = 0, 1, 2


class InBuffer(ctypes.Structure):
    _fields_ = [("src", ctypes.c_void_p), ("size", ctypes.c_size_t), ("pos", ctypes.c_size_t)]


class OutBuffer(ctypes.Structure):
    _fields_ = [("dst", ctypes.c_void_p), ("size", ctypes.c_size_t), ("pos", ctypes.c_size_t)]


z.ZSTD_compressStream2.argtypes = [ctypes.c_void_p, ctypes.POINTER(OutBuffer), ctypes.POINTER(InBuffer), ctypes.c_int]


def check(code):
    if z.ZSTD_isError(code):
        raise RuntimeError(z.ZSTD_getErrorName(code).decode())
    return code


def compress(data, level=3, checksum=False, content_size=True, window_log=0, strategy=0, ldm=False, chunks=None):
    """One frame. With `chunks`, it streams the data in pieces of those sizes, flushing after each."""
    cctx = z.ZSTD_createCCtx()
    try:
        check(z.ZSTD_CCtx_setParameter(cctx, C_LEVEL, level))
        check(z.ZSTD_CCtx_setParameter(cctx, C_CHECKSUM, int(checksum)))
        check(z.ZSTD_CCtx_setParameter(cctx, C_CONTENT_SIZE, int(content_size)))
        if window_log:
            check(z.ZSTD_CCtx_setParameter(cctx, C_WINDOW_LOG, window_log))
        if strategy:
            check(z.ZSTD_CCtx_setParameter(cctx, C_STRATEGY, strategy))
        if ldm:
            check(z.ZSTD_CCtx_setParameter(cctx, C_LDM, 1))
        cap = z.ZSTD_compressBound(len(data)) + 1024 + 64 * (len(chunks) if chunks else 0)
        dst = ctypes.create_string_buffer(cap)
        src = ctypes.create_string_buffer(data, len(data)) if data else ctypes.create_string_buffer(1)
        if not chunks:
            n = check(z.ZSTD_compress2(cctx, dst, cap, src, len(data)))
            return dst.raw[:n]
        out = OutBuffer(ctypes.cast(dst, ctypes.c_void_p), cap, 0)
        pos = 0
        for size in chunks + [None]:
            end = len(data) if size is None else min(len(data), pos + size)
            inp = InBuffer(ctypes.cast(src, ctypes.c_void_p).value + pos, end - pos, 0)
            mode = E_END if size is None else E_FLUSH
            while True:
                left = check(z.ZSTD_compressStream2(cctx, ctypes.byref(out), ctypes.byref(inp), mode))
                if left == 0 and inp.pos == inp.size:
                    break
            pos = end
        return dst.raw[:out.pos]
    finally:
        z.ZSTD_freeCCtx(cctx)


def libzstd_decode(stream, cap):
    """libzstd's answer: the bytes, None for an error, or "big" if they didn't fit."""
    dst = ctypes.create_string_buffer(max(cap, 1))
    src = ctypes.create_string_buffer(stream, len(stream)) if stream else ctypes.create_string_buffer(1)
    n = z.ZSTD_decompress(dst, cap, src, len(stream))
    if z.ZSTD_isError(n):
        name = z.ZSTD_getErrorName(n).decode()
        return "big" if "too small" in name.lower() else None
    return dst.raw[:n]


def reference_decode(streams):
    """The reference's answers: bytes, or None for a refusal."""
    batch = b"".join(struct.pack("<I", len(s)) + s for s in streams)
    run = subprocess.run([REFERENCE], input=batch, capture_output=True)
    if run.returncode != 0:
        raise RuntimeError(f"reference exited with {run.returncode}: {run.stderr[-2000:]!r}")
    out, i, answers = run.stdout, 0, []
    for _ in streams:
        (n,) = struct.unpack("<I", out[i:i + 4])
        i += 4
        if n == 0xFFFFFFFF:
            answers.append(None)
        else:
            answers.append(out[i:i + n])
            i += n
    assert i == len(out), "trailing output"
    return answers


def decompress_program(stream, reference):
    """None if `decompress` agrees with the reference's answer for the stream, else what it did."""
    run = subprocess.run([DECOMPRESS], input=stream, capture_output=True)
    if reference is None:
        right = run.returncode == 2 and run.stdout == b""
    else:
        right = run.returncode == 0 and run.stdout == reference
    return None if right else f"exit {run.returncode}, {len(run.stdout)} bytes written"


def skippable(payload, nibble=0):
    return struct.pack("<II", 0x184D2A50 + nibble, len(payload)) + payload


def corpus(rng, quick):
    """(name, bytes) for each input."""
    files = []
    for root in ["docs", "examples/zlib/format/src", "library/core/src/num"]:
        folder = os.path.join(REPO, "rattle", root)
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                files.append(path)
    text = b"".join(open(p, "rb").read() for p in files)
    binary = open(os.path.join(CRATES, "..", "bin", "antt"), "rb").read()
    inputs = [
        ("empty", b""),
        ("one byte", b"x"),
        ("all bytes", bytes(range(256))),
        ("short text", b"Hello, hello, hello, zstd world!\n"),
        ("abc repeated", b"abc" * 3000),
        ("zeros 300K", bytes(300_000)),
        ("one byte repeated, then another", b"a" * 70_000 + b"b" * 70_000),
        ("random 1K", rng.randbytes(1000)),
        ("random 200K", rng.randbytes(200_000)),
        ("two letters, random", bytes(rng.choice(b"ab") for _ in range(50_000))),
        ("skewed letters", bytes(rng.choices(range(256), weights=[2.0 ** -(i / 6) for i in range(256)], k=100_000))),
        ("text 20K", text[:20_000]),
        ("text 400K", text[:400_000]),
        ("binary 100K", binary[100_000:200_000]),
        ("random with repeats", b"".join(rng.choice([rng.randbytes(rng.randrange(1, 300)), text[rng.randrange(0, 10_000):][:rng.randrange(3, 2000)]]) for _ in range(400))),
    ]
    if not quick:
        inputs += [
            ("text all", text),
            ("binary 3M", binary[:3_000_000]),
        ]
    return inputs


def settings(data):
    """(name, keyword arguments for `compress`)."""
    out = []
    for level in [-5, -1, 1, 2, 3, 5, 7, 9, 12, 16, 19, 22]:
        out.append((f"level {level}", dict(level=level)))
    out.append(("checksum", dict(level=3, checksum=True)))
    out.append(("no content size", dict(level=6, content_size=False)))
    out.append(("window 2^10", dict(level=19, window_log=10, checksum=True)))
    out.append(("window 2^12, fast", dict(level=1, window_log=12)))
    out.append(("window 2^17, ldm", dict(level=12, window_log=17, ldm=True)))
    if len(data) > 1:
        cut = [max(1, len(data) // 7), 1, 5000, len(data) // 3]
        out.append(("streamed, flushed", dict(level=4, chunks=cut, checksum=True)))
        out.append(("streamed, small pieces", dict(level=-1, chunks=[97] * 40, content_size=False)))
    return out


def corrupt(rng, stream):
    kind = rng.randrange(4)
    s = bytearray(stream)
    if kind == 0 and s:
        i = rng.randrange(len(s))
        s[i] ^= 1 << rng.randrange(8)
        return "bit flip", bytes(s)
    if kind == 1 and s:
        for _ in range(rng.randrange(1, 4)):
            s[rng.randrange(len(s))] = rng.randrange(256)
        return "bytes replaced", bytes(s)
    if kind == 2:
        return "truncated", bytes(s[:rng.randrange(len(s) + 1)])
    if s:
        # a bit flipped after the header, where the entropy-coded data is
        i = rng.randrange(min(len(s), 6), len(s)) if len(s) > 6 else rng.randrange(len(s))
        s[i] ^= 1 << rng.randrange(8)
        return "bit flip, body", bytes(s)
    return "empty", b""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--corruptions", type=int, default=20, help="per valid stream")
    parser.add_argument("--save", help="a folder for an example of each disagreement")
    args = parser.parse_args()
    rng = random.Random(args.seed)
    failures = 0

    # ---- valid streams
    cases = []
    for name, data in corpus(rng, args.quick):
        for setting, kw in settings(data):
            cases.append((f"{name} / {setting}", data, compress(data, **kw)))
    a, b = b"first frame\n" * 10, bytes(range(200)) * 50
    cases.append(("two frames", a + b, compress(a, level=3) + compress(b, level=19, checksum=True)))
    cases.append(("skippable frames around one", a, skippable(b"meta") + compress(a) + skippable(b"", 15)))
    cases.append(("only a skippable frame", b"", skippable(b"x" * 100, 7)))
    cases.append(("empty frame, then a frame", a, compress(b"") + compress(a, level=-3)))
    total = sum(len(c[1]) for c in cases)
    started = time.time()
    reference_answers = reference_decode([c[2] for c in cases])
    seconds = time.time() - started
    for (name, data, stream), got in zip(cases, reference_answers):
        if got != data:
            failures += 1
            what = "refused" if got is None else f"gave {len(got)} bytes, not {len(data)}"
            print(f"FAIL {name}: {len(stream)} bytes of stream {what}")
    print(f"valid streams: {len(cases)} streams, {total} bytes decoded in {seconds:.1f}s, {failures} failures")

    # ---- XXH64 on its own, through checksummed frames of every length up to 100
    hashed = [(n, rng.randbytes(n)) for n in range(101)]
    got = reference_decode([compress(d, level=1, checksum=True) for _, d in hashed])
    bad = [n for (n, d), g in zip(hashed, got) if g != d]
    print(f"checksums of 0..100 bytes: {len(bad)} failures {bad[:10]}")
    failures += len(bad)

    # ---- corrupted streams
    trials = []
    for name, data, stream in cases:
        for _ in range(args.corruptions):
            kind, broken = corrupt(rng, stream)
            trials.append((name, kind, len(data), broken))
    answers = reference_decode([t[3] for t in trials])
    tally = collections.Counter()
    examples = {}
    for (name, kind, size, broken), ours in zip(trials, answers):
        theirs = libzstd_decode(broken, max(4 * size, 1 << 20) + 1000)
        if theirs == "big":
            verdict = "libzstd: output too big; reference " + ("refused" if ours is None else "accepted")
        elif ours is None and theirs is None:
            verdict = "both refused"
        elif ours is not None and theirs is not None:
            verdict = "both accepted, same bytes" if ours == theirs else "BOTH ACCEPTED, DIFFERENT BYTES"
        elif ours is None:
            verdict = "only libzstd accepted"
        else:
            verdict = "only the reference accepted"
        tally[verdict] += 1
        examples.setdefault(verdict, (name, kind, broken))
        if verdict.startswith("BOTH"):
            failures += 1
    print(f"corrupted streams: {len(trials)}")
    for verdict, count in tally.most_common():
        print(f"  {count:6}  {verdict}")
    for verdict, (name, kind, broken) in examples.items():
        if verdict not in ("both refused", "both accepted, same bytes"):
            print(f"  example of '{verdict}': {name}, {kind}, {len(broken)} bytes")
            if args.save:
                os.makedirs(args.save, exist_ok=True)
                file = os.path.join(args.save, "".join(c if c.isalnum() else "_" for c in verdict) + ".zst")
                open(file, "wb").write(broken)

    # ---- the program, one stream at a time
    sample = [(name, stream, got) for (name, _, stream), got in zip(cases, reference_answers)]
    sample += [("no input", b"", None)]
    picked = rng.sample(range(len(trials)), min(len(trials), 400))
    sample += [(f"{trials[i][0]}, {trials[i][1]}", trials[i][3], answers[i]) for i in picked]
    started = time.time()
    wrong = 0
    for name, stream, reference in sample:
        what = decompress_program(stream, reference)
        if what:
            wrong += 1
            print(f"FAIL decompress on {name}: {what}, the reference " + ("refused" if reference is None else f"gave {len(reference)} bytes"))
    with open("/dev/full", "wb") as full:
        run = subprocess.run([DECOMPRESS], input=compress(a), stdout=full, capture_output=False, stderr=subprocess.DEVNULL)
    if run.returncode != 1:
        wrong += 1
        print(f"FAIL decompress into /dev/full: exit {run.returncode}, not 1")
    print(f"decompress program: {len(sample)} streams and one failed write in {time.time() - started:.1f}s, {wrong} failures")
    failures += wrong

    # ---- the compressor
    inputs = {}
    for name, data, _ in cases:
        inputs.setdefault(data, name)
    extra = [("empty", b""), ("one byte", b"x"), ("128 KiB of zeros", bytes(131072)),
             ("128 KiB and 1 of zeros", bytes(131073)), ("300 KB at random", rng.randbytes(300_000)),
             ("a run, then bytes at random", b"a" * 70_000 + rng.randbytes(70_000)),
             ("a pattern of 3 bytes", b"abc" * 100_000)]
    if os.path.exists(ANTT):
        extra.append(("3 MB of a program", open(ANTT, "rb").read()[:3_000_000]))
    for name, data in extra:
        inputs.setdefault(data, name)
    started = time.time()
    written, wrong = [], 0
    for data, name in inputs.items():
        run = subprocess.run([COMPRESS], input=data, capture_output=True)
        bound = 18 + 3 * (len(data) // 131072 + 1) + len(data)
        if run.returncode != 0 or len(run.stdout) > bound or run.stderr:
            wrong += 1
            print(f"FAIL compress on {name}: exit {run.returncode}, {len(run.stdout)} bytes, bound {bound}, said {run.stderr!r}")
        written.append((name, data, run.stdout))
    seconds = time.time() - started
    for (name, data, stream), got in zip(written, reference_decode([w[2] for w in written])):
        theirs = libzstd_decode(stream, len(data) + 1)
        if got != data or theirs != data:
            wrong += 1
            print(f"FAIL compress on {name}: the reference " + ("agrees" if got == data else "disagrees")
                  + ", libzstd " + ("agrees" if theirs == data else "disagrees"))
    for name, data, stream in written[:50]:
        if decompress_program(stream, data):
            wrong += 1
            print(f"FAIL decompress on what compress wrote for {name}")
    with open("/dev/full", "wb") as full:
        run = subprocess.run([COMPRESS], input=a, stdout=full, capture_output=False, stderr=subprocess.DEVNULL)
    if run.returncode != 1:
        wrong += 1
        print(f"FAIL compress into /dev/full: exit {run.returncode}, not 1")
    size_in = sum(len(d) for _, d, _ in written)
    size_out = sum(len(s) for _, _, s in written)
    size_lib = sum(len(compress(d, level=3)) for _, d, _ in written)
    print(f"compress program: {len(written)} inputs, {size_in} bytes to {size_out} ({100 * size_out / size_in:.1f}%; "
          f"libzstd's level 3: {100 * size_lib / size_in:.1f}%) in {seconds:.1f}s, {wrong} failures")
    failures += wrong

    # ---- the compressor at each level
    started = time.time()
    wrong, rows = 0, []
    for level in range(16):
        streams = []
        with concurrent.futures.ThreadPoolExecutor(max(1, (os.cpu_count() or 2) - 2)) as pool:
            runs = list(pool.map(lambda w: subprocess.run([COMPRESS, f"-{level}"], input=w[1], capture_output=True), written))
        for (name, data, _), run in zip(written, runs):
            bound = 18 + 3 * (len(data) // 131072 + 1) + len(data)
            if run.returncode != 0 or len(run.stdout) > bound or run.stderr:
                wrong += 1
                print(f"FAIL compress -{level} on {name}: exit {run.returncode}, {len(run.stdout)} bytes, bound {bound}, said {run.stderr!r}")
            streams.append(run.stdout)
        for (name, data, _), stream, got in zip(written, streams, reference_decode(streams)):
            theirs = libzstd_decode(stream, len(data) + 1)
            if got != data or theirs != data:
                wrong += 1
                print(f"FAIL compress -{level} on {name}: the reference " + ("agrees" if got == data else "disagrees")
                      + ", libzstd " + ("agrees" if theirs == data else "disagrees"))
        size_out = sum(len(s) for s in streams)
        size_lib = sum(len(compress(d, level=level)) for _, d, _ in written)
        rows.append(f"-{level} {100 * size_out / size_in:.2f}% (libzstd {100 * size_lib / size_in:.2f}%)")
    print(f"compress program at each level, {time.time() - started:.1f}s, {wrong} failures: " + ", ".join(rows))
    failures += wrong

    # ---- the byte-exact mode
    if args.quick:
        failures += sum(exact.run(COMPRESS, exact.fuzz(args.seed, 300, v), f"--exact, made-up inputs of seed {args.seed}", v) for v in exact.VERSIONS)
    else:
        failures += sum(exact.run(COMPRESS, exact.fixed(v), "--exact, fixed inputs", v) for v in exact.VERSIONS)
        failures += sum(exact.run(COMPRESS, exact.fuzz(args.seed, 1000, v), f"--exact, made-up inputs of seed {args.seed}", v) for v in exact.VERSIONS)
        failures += sum(exact.run(COMPRESS, exact.big(v), "--exact, inputs larger than the window", v) for v in exact.VERSIONS)
    failures += exact.options(COMPRESS) + exact.warnings(COMPRESS)

    print("FAILED" if failures else "PASSED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
