#!/usr/bin/env python3
"""Tests `compress --exact` (`encoder::compress_exact`): its output must be, byte for byte, what
libzstd 1.4.8's `ZSTD_compress` writes at the same level, and for each difference this names the
first block that differs, and where in it.

Usage, from crates/, after `../bin/bazel build //zstd/...`:

    python3 zstd/tests/exact.py                      # the fixed inputs, at every level: about a minute
    python3 zstd/tests/exact.py --fuzz 2000 --seed 7 # made-up inputs instead, at levels at random
    python3 zstd/tests/exact.py --big                # inputs larger than the window, at every level

A level and size that `encoder::covers` doesn't cover (libzstd's optimal parsers) must give the frame
that `compress` gives at that level, marked as such by its header (`is_fallback`), and a warning on
standard error that names both. At those it covers, that frame counts as a failure, reported apart,
and so does any warning. Without `--exact` there is never a warning. A warning that can't be written
must change nothing else.

`against_libzstd.py` runs the fixed inputs and some made-up ones too.
"""

import argparse
import collections
import concurrent.futures
import ctypes
import os
import random
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CRATES = os.path.dirname(os.path.dirname(HERE))
WORKSPACE = os.path.dirname(CRATES)
COMPRESS = os.path.join(CRATES, "bazel-bin/zstd/compress/compress")
KB = 1 << 10

z = ctypes.CDLL("libzstd.so.1")
z.ZSTD_versionNumber.restype = ctypes.c_uint
z.ZSTD_compressBound.restype = ctypes.c_size_t
z.ZSTD_compressBound.argtypes = [ctypes.c_size_t]
z.ZSTD_isError.argtypes = [ctypes.c_size_t]
z.ZSTD_compress.restype = ctypes.c_size_t
z.ZSTD_compress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int]


def libzstd(data, level):
    """What libzstd's one-shot ZSTD_compress writes"""
    cap = z.ZSTD_compressBound(len(data))
    dst = ctypes.create_string_buffer(cap)
    n = z.ZSTD_compress(dst, cap, data, len(data), level)
    assert not z.ZSTD_isError(n)
    return ctypes.string_at(dst, n)


def ours(program, data, level):
    """What the program writes to standard output and to standard error"""
    run = subprocess.run([program, f"-{level}", "--exact"], input=data, capture_output=True)
    return (run.stdout if run.returncode == 0 else None), run.stderr


def warning(level, size):
    """The program's line on standard error for a level and size that aren't covered"""
    return (f"compress: warning: --exact doesn't cover level {level} for an input of {size} bytes. "
            "The output is a valid frame, but not libzstd's.\n").encode()


def covers(level, size):
    """`encoder::covers`, for sizes below 3.5 GiB"""
    return level <= (10 if size <= 16 * KB else 12 if size <= 256 * KB else 15)


def is_fallback(frame):
    """`encoder::is_fallback`: the header of `compress_level`'s frames"""
    return len(frame) > 5 and frame[4] & 0x20 == 0 and frame[5] == 13 << 3


def blocks(frame):
    """The header's length, and each block's place, type, Block_Size, and content's place and length"""
    flags = frame[4]
    single = flags >> 5 & 1
    at = 5 + (1 - single) + [single, 2, 4, 8][flags >> 6]
    header, out = at, []
    while True:
        h = int.from_bytes(frame[at:at + 3], "little")
        kind, size = h >> 1 & 3, h >> 3
        length = 1 if kind == 1 else size
        out.append((at, ["raw", "RLE", "compressed", "reserved"][kind], size, at + 3, length))
        at += 3 + length
        if h & 1 or at >= len(frame):
            return header, out


def sections(content):
    """Of a compressed block: the literals' type and sizes, and the sequences' count and modes"""
    kind, form = content[0] & 3, content[0] >> 2 & 3
    if kind < 2:
        head = [1, 2, 1, 3][form]
        n = int.from_bytes(content[:head], "little") >> (3 if head == 1 else 4)
        size = n if kind == 0 else 1
    else:
        head, bits = [(3, 10), (3, 10), (4, 14), (5, 18)][form]
        h = int.from_bytes(content[:head], "little") >> 4
        n, size = h & (1 << bits) - 1, h >> bits
    at = head + size
    b = content[at]
    count, at = (b, at + 1) if b < 128 else ((b - 128 << 8) + content[at + 1], at + 2) if b < 255 else (
        content[at + 1] + (content[at + 2] << 8) + 0x7F00, at + 3)
    names = ["predefined", "RLE", "FSE", "repeat"]
    modes = [names[content[at] >> k & 3] for k in (6, 4, 2)] if count else []
    return f"{['raw', 'RLE', 'Huffman', 'treeless'][kind]} literals, {n} in {head}+{size} bytes; {count} sequences {modes}"


def difference(a, b):
    """Where two frames first differ: ours and libzstd's"""
    header_a, blocks_a = blocks(a)
    header_b, blocks_b = blocks(b)
    if a[:header_a] != b[:header_b]:
        return f"the header differs: {a[:header_a].hex()}, not {b[:header_b].hex()}"
    for i, (x, y) in enumerate(zip(blocks_a, blocks_b)):
        p, q = a[x[0]:x[3] + x[4]], b[y[0]:y[3] + y[4]]
        if p != q:
            at = next((k for k, (u, v) in enumerate(zip(p, q)) if u != v), min(len(p), len(q)))
            inside = [f"{t[1]} of {t[2]}" + (f" ({sections(f[t[3]:t[3] + t[4]])})" if t[1] == "compressed" else "")
                      for t, f in ((x, a), (y, b))]
            return f"block {i} of {len(blocks_b)} differs from its byte {at}: {inside[0]}, not {inside[1]}"
    return f"{len(blocks_a)} blocks, not {len(blocks_b)}"


def compare(program, name, data, level):
    """What is wrong, or None; and the kinds of blocks and sections that libzstd wrote"""
    got, said = ours(program, data, level)
    if got is None:
        return "the program failed", []
    if not covers(level, len(data)):
        wrong = (None if said == warning(level, len(data)) else f"said {said!r}, where the level isn't covered") if (
            is_fallback(got)) else "not marked as a fallback, where the level isn't covered"
        return wrong, ["not covered"]
    want = libzstd(data, level)
    kinds = []
    for _, kind, _, at, length in blocks(want)[1]:
        kinds.append(f"block {kind}")
        if kind == "compressed":
            words = sections(want[at:at + length])
            kinds.append(words.split()[0] + " literals")
            for code, mode in zip(("ll", "of", "ml"), words.split("sequences ")[1].strip("[]").replace("'", "").split(", ")):
                kinds.append(f"{code} {mode}" if mode else "no sequences")
    if got == want:
        return (f"libzstd's bytes, but a warning: {said!r}" if said else None), kinds
    if is_fallback(got):
        return "FALLBACK used where the level is covered", kinds
    return difference(got, want), kinds


def run(program, cases, title):
    """Compares each (name, data, level), several at a time, and returns the number of failures"""
    started = time.time()
    failures, compared, skipped, size = 0, 0, 0, 0
    seen = collections.Counter()
    levels = collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(max(1, (os.cpu_count() or 2) - 2)) as pool:
        jobs = [(c, pool.submit(compare, program, *c)) for c in cases]
        for (name, data, level), job in jobs:
            wrong, kinds = job.result()
            seen.update(kinds)
            if covers(level, len(data)):
                compared += 1
                size += len(data)
                levels[level] += 1
            else:
                skipped += 1
            if wrong:
                failures += 1
                if failures <= 40:
                    print(f"FAIL --exact -{level} on {name}, {len(data)} bytes: {wrong}")
    print(f"{title}: {compared} frames of {size} bytes compared with libzstd's, {skipped} at levels that aren't "
          f"covered, {time.time() - started:.1f}s, {failures} failures")
    print("  by level: " + ", ".join(f"-{k} {v}" for k, v in sorted(levels.items())))
    print("  in libzstd's frames: " + ", ".join(f"{k} {v}" for k, v in sorted(seen.items())))
    return failures


def sources():
    """Text (Rattle's sources) and a program, some MB each"""
    root = os.path.join(WORKSPACE, "rattle", "rattle")
    names = subprocess.run(["git", "-C", root, "ls-files", "*.rs", "*.rt", "*.antt", "*.md"], capture_output=True,
                           text=True, check=True).stdout.split("\n")
    text, size = [], 0
    for name in names:
        path = os.path.join(root, name)
        if os.path.isfile(path):
            text.append(open(path, "rb").read())
            size += len(text[-1])
            if size > 9_000_000:
                break
    return b"".join(text), open(os.path.join(WORKSPACE, "bin", "antt"), "rb").read()[:6_000_000]


def repeats(rng, n, text):
    """Bytes at random, copies from anywhere before, and text"""
    out = bytearray(rng.randbytes(20))
    spread = rng.choice([1 << 8, 1 << 12, 1 << 17, 1 << 30])
    fresh = rng.random() * 0.6
    while len(out) < n:
        k = rng.random()
        if k < fresh:
            out += rng.randbytes(rng.randrange(1, rng.choice([4, 30, 300])))
        elif k < 0.95:
            d = rng.randrange(1, min(len(out), spread) + 1)
            m = rng.randrange(3, rng.choice([8, 40, 400, 5000]))
            out += (out[-d:][:m] * (m // d + 1))[:m]
        else:
            a = rng.randrange(len(text))
            out += text[a:a + rng.randrange(1, 500)]
    return bytes(out[:n])


def skewed(rng, n):
    """Bytes at random, some more frequent: from two values to all, from nearly even to steep"""
    k = rng.choice([2, 3, 5, 17, 64, 130, 200, 256])
    base = rng.choice([1.001, 1.01, 1.05, 1.3, 2.0, 1.618])
    values = rng.sample(range(256), k)
    return bytes(rng.choices(values, weights=[base ** -i for i in range(k)], k=n))


def mixed(rng, text, binary, n):
    """Pieces of all kinds, so that raw, RLE and compressed blocks follow each other"""
    out = b""
    while len(out) < n:
        m = rng.choice([rng.randrange(1, 3000), 128 * KB, 128 * KB + rng.randrange(-20, 20), rng.randrange(1, 300 * KB)])
        k = rng.randrange(6)
        a = rng.randrange(1 << 22)
        out += [lambda: rng.randbytes(m), lambda: bytes([rng.randrange(256)]) * m, lambda: text[a:a + m],
                lambda: binary[a:a + m], lambda: skewed(rng, m), lambda: repeats(rng, min(m, 50000), text)][k]()
    return out[:n]


BOUNDARIES = [16 * KB, 128 * KB, 256 * KB]


def some_size(rng):
    k = rng.random()
    if k < 0.2:
        return rng.randrange(0, 80)
    if k < 0.45:
        return rng.randrange(0, 3000)
    if k < 0.65:
        return rng.randrange(0, 40 * KB)
    if k < 0.8:
        return rng.randrange(0, 300 * KB)
    if k < 0.9:
        return max(0, rng.choice(BOUNDARIES + [384 * KB, 256, 65536 + 256, KB]) + rng.randrange(-10, 11))
    return rng.randrange(0, 1500 * KB)


def made_up(rng, text, binary):
    n = some_size(rng)
    k = rng.randrange(10)
    a = rng.randrange(1 << 22)
    if k == 0:
        return "random", rng.randbytes(n)
    if k == 1:
        return "text", text[a:a + n]
    if k == 2:
        return "binary", binary[a:a + n]
    if k == 3:
        p = rng.randbytes(rng.randrange(1, 40))
        return "a pattern", (p * (n // len(p) + 1))[:n]
    if k in (4, 5):
        return "skewed", skewed(rng, n)
    if k == 6:
        return "a run", bytes([rng.randrange(256)]) * n
    if k in (7, 8):
        return "repeats", repeats(rng, n, text)
    return "mixed", mixed(rng, text, binary, n)


def fuzz(seed, count):
    rng = random.Random(seed)
    text, binary = sources()
    cases = []
    for i in range(count):
        kind, data = made_up(rng, text, binary)
        top = max(level for level in range(16) if covers(level, len(data)))
        for level in {rng.randrange(1, 5), rng.randrange(5, top + 1), rng.randrange(0, 16)}:
            cases.append((f"input {i} of seed {seed} ({kind})", data, level))
    return cases


def copies(rng, lengths, gaps=None):
    """A block at random, then one of copies of these lengths from places at random in it, each after
    as many bytes at random as `gaps` says, or 3; the bytes around a copy never lengthen it"""
    first = rng.randbytes(128 * KB)
    out = bytearray(first)
    longer = first[0]
    for n, gap in zip(lengths, gaps or [3] * len(lengths)):
        while True:
            a = rng.randrange(1, len(first) - n - 1)
            between = rng.randbytes(gap)
            if (between + first[a:a + 1])[0] != longer and (out + between)[-1] != first[a - 1]:
                break
        out += between + first[a:a + n]
        longer = first[a + n]
    return bytes(out + rng.randbytes(20))


def rare():
    """Inputs for the branches of libzstd that gcov showed the others not to reach"""
    rng = random.Random(3)
    # Number_of_Sequences in three bytes: 32512 or more. The second block has the words of the first
    # in another order, and no word is followed by the same byte as before
    words = list({rng.randbytes(4) for _ in range(33_000)})[:32 * KB]
    after = {w: v[0] for w, v in zip(words, words[1:])}
    order = words[:]
    rng.shuffle(order)
    for i in range(1, len(order)):
        while after.get(order[i - 1]) == order[i][0]:
            j = rng.randrange(i, len(order))
            order[i], order[j] = order[j], order[i]
    yield "32768 words in another order", b"".join(words + order)
    # RLE literals
    for n in (100, 3000, 6000):
        yield "copies after one byte", one_literal(rng, n)
    # FSE_normalizeM2: many match lengths once each, one or two some times, and two to four often; and
    # exactly 22 lengths once each. Levels differ in what they find, so that a few of each are needed
    for once, some, times, often, most in ((27, 1, 6, 3, 72), (25, 1, 11, 4, 107), (27, 1, 13, 3, 132),
                                           (25, 2, 14, 2, 181), (28, 1, 9, 3, 81), (13, 1, 13, 2, 113),
                                           (13, 1, 8, 2, 74), (28, 1, 10, 3, 96)):
        for _ in range(4):
            values = rng.sample(range(5, 5 + once + some + often), once + some + often)
            lengths = values[:once] + values[once:once + some] * times + values[once + some:] * most
            rng.shuffle(lengths)
            yield "rare and frequent match lengths", copies(rng, lengths)
    for n in (21, 22, 22, 22, 22, 23):
        lengths = rng.sample(range(5, 5 + n), n)
        yield "each match length once", copies(rng, lengths)
    for n in (21, 22, 22, 22, 23):
        gaps = [*range(16), 16, 18, 20, 22, 24, 28, 32][:n]
        rng.shuffle(gaps)
        yield "each literals' length once", copies(rng, [rng.randrange(8, 30) for _ in gaps], gaps)


def one_literal(rng, n):
    """A block at random, and one of copies from it, with the same byte before each"""
    block = rng.randbytes(128 * KB).replace(b"a", b"b")
    places = [rng.randrange(len(block) - 12) for _ in range(n)]
    return block + b"".join(b"a" + block[a:a + 12] for a in places)


def fixed():
    """Inputs of each kind and size class, at every level"""
    rng = random.Random(1)
    text, binary = sources()
    noise = rng.randbytes(1 << 20)
    inputs = {}

    def add(name, data):
        inputs.setdefault(data, name)

    for n in list(range(0, 24)) + [62, 63, 64, 65, 127, 128, 129, 255, 256, 257, 511, 513, 1023, 1024, 1025, 2000, 5000]:
        add("text", text[4000:4000 + n])
        add("random", noise[:n])
        add("a run", b"r" * n)
    for edge in BOUNDARIES + [384 * KB, 65536 + 256]:
        for n in (edge - 1, edge, edge + 1, edge + 6, edge + 7, edge + 200):
            add("text", text[100_000:100_000 + n])
            add("binary", binary[300_000:300_000 + n])
            if n - edge in (0, 1, 7):
                add("random", noise[:n])
                add("a run", bytes(n))
                add("skewed", skewed(rng, n))
                add("repeats", repeats(rng, n, text))
    for n in (9000, 40_000, 200_000, 700_000):
        for _ in range(3):
            add("skewed", skewed(rng, n))
            add("repeats", repeats(rng, n, text))
            add("mixed", mixed(rng, text, binary, n))
    # nearly incompressible: random, with some bytes repeated or a value left out
    for share in (0.005, 0.015, 0.02, 0.05):
        n = 150_000
        add("nearly random", b"".join(noise[i:i + 1000] + noise[i:i + int(1000 * share)] for i in range(0, n, 1000)))
    for top in (200, 240, 250, 254):
        add("random below a value", bytes(b % top for b in noise[:140_000]))
    block = 128 * KB
    add("raw, then a run, then text", noise[:block] + bytes(block) + text[:block] + noise[:block] + text[block:3 * block])
    add("text, runs, text", text[:block] + b"a" * (2 * block) + text[:2 * block] + b"b" * 7)
    add("runs", b"a" * block + b"b" * block + b"b" * 24 + b"c" * 30)
    for name, data in rare():
        add(name, data)
    add("text 2 MB", text[:2_000_000])
    add("binary 2 MB", binary[:2_000_000])
    cases = [(name, data, level) for data, name in inputs.items() for level in range(16)]
    # above 15 nothing is ported, and `compress` takes its level 15
    return cases + [("text", text[:n], level) for n in (0, 1000, 300_000) for level in (16, 19, 22, 99)]


def options(program):
    """The two options in either order, one alone, and none"""
    data = b"options, options, options and options; " * 9
    frames = {}
    for words in (["-7", "--exact"], ["--exact", "-7"], ["--exact"], ["-3", "--exact"], [], ["-3"], ["-7"]):
        frames[" ".join(words)] = subprocess.run([program, *words], input=data, capture_output=True).stdout
    good = (frames["-7 --exact"] == frames["--exact -7"] == libzstd(data, 7)
            and frames["--exact"] == frames["-3 --exact"] == libzstd(data, 3)
            and frames[""] == frames["-3"] and all(is_fallback(frames[k]) for k in ("", "-7")))
    print("options in either order: " + ("0 failures" if good else "FAIL"))
    return 0 if good else 1


def warnings(program):
    """When there is a warning, and that one that can't be written changes neither the output nor the status"""
    failures = 0

    def check(name, good):
        nonlocal failures
        if not good:
            failures += 1
            print(f"FAIL warnings: {name}")

    data = b"warnings, warnings and warnings; " * 9
    unread, broken = os.pipe()
    os.close(unread)
    full = os.open("/dev/full", os.O_WRONLY)
    shell = ["sh", "-c", 'exec "$0" "$@" 2>&-']
    # -14 isn't covered at this size, and -7 is
    for words, said in ((["-14", "--exact"], warning(14, len(data))), (["--exact", "-14"], warning(14, len(data))),
                        (["-99", "--exact"], warning(99, len(data))), (["-7", "--exact"], b""), (["--exact"], b""),
                        ([], b""), (["-14"], b""), (["-99"], b""), (["-14", "--exactly"], b""),
                        (["-14", "x", "--exact"], b"")):
        name = " ".join(words) or "no arguments"
        run = subprocess.run([program, *words], input=data, capture_output=True)
        check(f"{name}: exit status {run.returncode}, said {run.stderr!r}", (run.returncode, run.stderr) == (0, said))
        if said:
            plain = subprocess.run([program, words[0] if words[0] != "--exact" else words[1]], input=data,
                                   capture_output=True)
            check(f"{name}: the output isn't the one without --exact", plain.stdout == run.stdout)
        for where, command, errors in (("closed", [*shell, program, *words], None), ("full", [program, *words], full),
                                       ("a broken pipe", [program, *words], broken)):
            other = subprocess.run(command, input=data, stdout=subprocess.PIPE, stderr=errors)
            check(f"{name}, standard error {where}: exit status {other.returncode}, {len(other.stdout)} bytes",
                  (other.returncode, other.stdout) == (0, run.stdout))
        # when the output can't be written, the status says so, and there is nothing to warn of
        failed = subprocess.run([program, *words], input=data, stdout=full, stderr=subprocess.PIPE)
        check(f"{name}, standard output full: exit status {failed.returncode}, said {failed.stderr!r}",
              (failed.returncode, failed.stderr) == (1, b""))
    os.close(broken)
    os.close(full)
    print(f"warnings: {failures} failures")
    return failures


def big():
    """Larger than the window at every level: up to 4 MB there"""
    rng = random.Random(2)
    text, binary = sources()
    data = text[:5_000_000] + rng.randbytes(1_000_000) + binary + text[:3_000_000] + mixed(rng, text, binary, 3_000_000)
    return [(name, d, level) for name, d in [("sources, a program and noise", data), ("20 MB of zeros", bytes(20_000_000))]
            for level in range(1, 16)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--program", default=COMPRESS)
    parser.add_argument("--levels", help="only these, as in 1,3")
    parser.add_argument("--fuzz", type=int, default=0, metavar="INPUTS")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--big", action="store_true")
    args = parser.parse_args()
    assert z.ZSTD_versionNumber() == 10408, "this compares with libzstd 1.4.8"
    cases = big() if args.big else fuzz(args.seed, args.fuzz) if args.fuzz else fixed()
    if args.levels:
        wanted = {int(k) for k in args.levels.split(",")}
        cases = [c for c in cases if c[2] in wanted]
    failures = run(args.program, cases, "big inputs" if args.big else f"fuzz, seed {args.seed}" if args.fuzz else "fixed inputs")
    failures += options(args.program) + warnings(args.program)
    print("FAILED" if failures else "PASSED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
