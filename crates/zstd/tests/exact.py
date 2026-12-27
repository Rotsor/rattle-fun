#!/usr/bin/env python3
"""Tests `compress --exact=VERSION` (`encoder::compress_exact`): its output must be, byte for byte, what
that version of libzstd's `ZSTD_compress` writes at the same level, and for each difference this names the
first block that differs, and where in it.

Usage, from crates/, after `../bin/bazel build //zstd/...`:

    python3 zstd/tests/exact.py                      # the fixed inputs, at every level: some minutes
    python3 zstd/tests/exact.py --fuzz 2000 --seed 7 # made-up inputs instead, at levels at random
    python3 zstd/tests/exact.py --big                # inputs larger than the window, at every level
    python3 zstd/tests/exact.py --huge               # over 64 MiB, where 1.5.7 has long-distance matching at level 22
    python3 zstd/tests/exact.py --large              # around 3500 MiB, 4 GiB and 7.4 GB, for 1.5.7: `large.py`, which says what it takes
    python3 zstd/tests/exact.py --version 1.4.8      # this version only

`renumber.py` tests what 1.5.7 does over 3500 MiB on small inputs, with a changed copy of libzstd.

A level of -N here is `--fast=N`. A level and size that `encoder::covers` and `covers_fast` don't cover (for 1.4.8, libzstd's
optimal parsers and its negative levels) must give the frame
that `compress` gives at that level, whose header `is_fallback` knows, and a warning on
standard error that names them and the version. At those it covers, that frame counts as a failure, reported apart,
and so does any warning. Without `--exact` there is never a warning. A warning that can't be written
must change nothing else.

`against_libzstd.py` runs the fixed inputs and some made-up ones too.
"""

import argparse
import collections
import concurrent.futures
import ctypes
import glob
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

VERSIONS = ["1.4.8", "1.5.7"]


def library(version):
    """This version of libzstd: the system's, or one built from the release that `tune.py` fetches"""
    path = "libzstd.so.1"
    if version != "1.4.8":
        folder = os.path.join(WORKSPACE, "corpus", "libzstd", version)
        path = os.path.join(folder, "libzstd.so")
        if not os.path.exists(path):
            files = [f for part in ("common", "compress") for f in glob.glob(os.path.join(folder, "source", part, "*.c"))]
            assert files, f"no source of libzstd {version}: `tune.py` fetches it"
            subprocess.run(["cc", "-O3", "-shared", "-fPIC", "-Wl,-Bsymbolic", "-DZSTD_DISABLE_ASM", *files, "-o", path], check=True)
    z = ctypes.CDLL(path)
    z.ZSTD_versionNumber.restype = ctypes.c_uint
    major, minor, patch = map(int, version.split("."))
    assert z.ZSTD_versionNumber() == major * 10000 + minor * 100 + patch, f"{path} isn't {version}"
    z.ZSTD_compressBound.restype = ctypes.c_size_t
    z.ZSTD_compressBound.argtypes = [ctypes.c_size_t]
    z.ZSTD_isError.argtypes = [ctypes.c_size_t]
    z.ZSTD_compress.restype = ctypes.c_size_t
    z.ZSTD_compress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int]
    return z


LIBRARIES = {version: library(version) for version in VERSIONS}


def libzstd(data, level, version="1.4.8"):
    """What libzstd's one-shot ZSTD_compress writes"""
    z = LIBRARIES[version]
    cap = z.ZSTD_compressBound(len(data))
    dst = ctypes.create_string_buffer(cap)
    n = z.ZSTD_compress(dst, cap, data, len(data), level)
    assert not z.ZSTD_isError(n)
    return ctypes.string_at(dst, n)


def option_of(level):
    """The program's option for the level"""
    return f"-{level}" if level >= 0 else f"--fast={-level}"


def ours(program, data, level, version):
    """What the program writes to standard output and to standard error"""
    run = subprocess.run([program, option_of(level), f"--exact={version}"], input=data, capture_output=True)
    return (run.stdout if run.returncode == 0 else None), run.stderr


def warning(level, size, version):
    """The program's line on standard error for a level and size that aren't covered"""
    return (f"compress: warning: --exact={version} doesn't cover level {level} for an input of {size} bytes. "
            "The output is a valid frame, but not libzstd's.\n").encode()


UNSUPPORTED = (f"compress: warning: --exact needs a version of libzstd that is supported: "
               "--exact=1.4.8 or --exact=1.5.7. The output is a valid frame, but not libzstd's.\n").encode()


def covers(level, size, version):
    """`encoder::covers`"""
    if version == "1.5.7":
        return level <= 22
    return 0 <= level <= (10 if size <= 16 * KB else 12 if size <= 256 * KB else 15)


def is_fallback(frame):
    """`encoder::is_fallback`: the header of `compress_level`'s frames. libzstd's have it too at levels 17 to 19 of 1.5.7 over 8 MiB."""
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


def compare(program, version, name, data, level):
    """What is wrong, or None; and the kinds of blocks and sections that libzstd wrote"""
    got, said = ours(program, data, level, version)
    if got is None:
        return "the program failed", []
    if not covers(level, len(data), version):
        wrong = (None if said == warning(level, len(data), version) else f"said {said!r}, where the level isn't covered") if (
            is_fallback(got)) else "not marked as a fallback, where the level isn't covered"
        return wrong, ["not covered"]
    want = libzstd(data, level, version)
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
    if said:
        return "FALLBACK used where the level is covered", kinds
    return difference(got, want), kinds


def run(program, cases, title, version="1.4.8", workers=None):
    """Compares each (name, data, level), several at a time, and returns the number of failures"""
    started = time.time()
    failures, compared, skipped, size = 0, 0, 0, 0
    seen = collections.Counter()
    levels = collections.Counter()
    with concurrent.futures.ThreadPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 2)) as pool:
        jobs = [(c, pool.submit(compare, program, version, *c)) for c in cases]
        for (name, data, level), job in jobs:
            wrong, kinds = job.result()
            seen.update(kinds)
            if covers(level, len(data), version):
                compared += 1
                size += len(data)
                levels[level] += 1
            else:
                skipped += 1
            if wrong:
                failures += 1
                if failures <= 40:
                    print(f"FAIL --exact={version} -{level} on {name}, {len(data)} bytes: {wrong}")
    print(f"{title}, {version}: {compared} frames of {size} bytes compared with libzstd's, {skipped} at levels that aren't "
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
# 1.5.7's levels that have a search of their own, or another step
LEVELS = {"1.4.8": [*range(16)], "1.5.7": [-131072, -300, -20, -3, -2, -1, *range(23)]}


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


def fuzz(seed, count, version="1.4.8"):
    rng = random.Random(seed)
    text, binary = sources()
    cases = []
    for i in range(count):
        kind, data = made_up(rng, text, binary)
        top = max(level for level in LEVELS[version] if covers(level, len(data), version))
        levels = {rng.randrange(1, 5), rng.randrange(5, top + 1) if top >= 5 else rng.randrange(1, top + 1),
                  rng.randrange(0, 16)}
        if version == "1.5.7":
            # mostly the optimal parsers, which start at level 11, 13 or 16
            levels = {rng.randrange(11, 17), rng.randrange(16, 23), rng.randrange(17, 23), rng.randrange(0, 11),
                      -rng.choice([1, 2, 3, 4, 7, 30, 1000, 131072, 200_000])}
        for level in sorted(levels):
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
    # (not a set: its order differs from run to run, and for some orders the loop below never ends)
    words = list(dict.fromkeys(rng.randbytes(4) for _ in range(33_000)))[:32 * KB]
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
    # RLE_Mode for the match lengths, or for the literals lengths, with the other varied
    for n in (3, 40, 2000):
        yield "one match length", copies(rng, [9] * n, [rng.randrange(1, 20) for _ in range(n)])
        yield "one literals' length", copies(rng, [rng.randrange(8, 60) for _ in range(n)], [3] * n)


def one_literal(rng, n):
    """A block at random, and one of copies from it, with the same byte before each"""
    block = rng.randbytes(128 * KB).replace(b"a", b"b")
    places = [rng.randrange(len(block) - 12) for _ in range(n)]
    return block + b"".join(b"a" + block[a:a + 12] for a in places)


def raw_parts(rng):
    """One block for 1.5.7's optimal parsers that is split so that a part with sequences is written raw, as they save too little, while
    the next one repeats their offset: libzstd then writes the offset out (ZSTD_seqStore_resolveOffCodes). About one in six does."""
    distance, n = rng.choice([100, 500, 2000]), rng.randrange(150, 330)
    gap, m, near, longest = rng.randrange(150, max(151, 100_000 // n)), rng.randrange(3, 7), rng.randrange(2, 9), rng.randrange(5, 25)
    bytes_of = rng.choice([b"etaoinshr", b"01", bytes(range(64))])
    out = bytearray(rng.randbytes(distance))

    def dense(n):
        for _ in range(n):
            out.extend(rng.choice(bytes_of) for _ in range(rng.randrange(1, near + 1)))
            copy(rng.randrange(4, longest))

    def copy(n):
        for _ in range(n):
            out.append(out[-distance])

    before = rng.random() < 0.3
    if before:
        dense(n)
    for _ in range(n):
        out.extend(rng.randbytes(gap))
        copy(m)
    dense(2 * n if before else n)
    # so that the window is of 2^17 bytes, from which on blocks are split
    out.extend(rng.randbytes(1) * (66_000 - len(out)))
    return bytes(out)


def splits():
    """For libzstd 1.5.7's splitting of full blocks, after a block that saves something: bytes that change their nature
    once, at each multiple of 8 KiB and near it, or gradually; savings of about 3 bytes, which it takes to split;
    and matches as far as each window reaches"""
    rng = random.Random(4)
    text, binary = sources()
    noise = rng.randbytes(1 << 18)
    block = 128 * KB

    def kinds():
        return [text[a:a + block], binary[a:a + block], skewed(rng, block), noise[:block]]

    for at in range(8, 128, 8):
        for shift in (0, rng.randrange(-300, 300)):
            a = rng.randrange(1 << 22)
            before, after = rng.sample(kinds(), 2)
            change = at * KB + shift
            yield f"a change after {at} KiB", text[:block] + before[:change] + after[change:] + text[a:a + 40_000]
    for share in (0.05, 0.1, 0.2, 0.3, 0.5, 0.8):
        # each byte is from the second kind, the more often the further in
        a = rng.randrange(1 << 22)
        first, second = text[a:a + block], bytes(b ^ 0x55 for b in text[a:a + block])
        yield "a gradual change", text[:block] + bytes(
            y if rng.random() < share * i / block else x for i, (x, y) in enumerate(zip(first, second))) + text[:9000]
    for a in range(0, 1 << 20, 150_000):
        yield "text and binary in turn", b"".join(
            (text if rng.random() < 0.5 else binary)[a + i:a + i + 8 * KB + rng.randrange(40)] for i in range(0, 512 * KB, 8 * KB))
    for n in range(12, 48):
        # the copy of n bytes is all that the first block saves
        yield "savings of a few bytes", noise[:block - n] + noise[1000:1000 + n] + text[:50 * KB] + noise[:78 * KB] + text[:20_000]
    # the last of a block's tables described in 2 bytes, and the sequences in 1
    for n in (*range(60, 90, 2), 100, 130):
        for m in (8, 11, 20):
            word, odd = rng.randbytes(m), rng.randbytes(1) + rng.randbytes(1)
            pieces = b"".join(bytes([i % 251]) + word for i in range(n))
            start = (noise[:60 * KB] * 3)[:block - 30 * (m + 1)] + b"".join(bytes([200 + i]) + word for i in range(30))
            yield "sequences that take few bits", start + pieces + odd + word + b"end" * 4
    # RLE literals, that the fast searches see
    for n in (100, 280):
        words = [rng.randbytes(16) for _ in range(300)]
        first = b"".join(rng.choice(words) + rng.randbytes(2) for _ in range(7282))[:block]
        yield "known words after one byte", first + b"".join(b"a" + w for w in words[:n])
    for log in (19, 20, 21):
        for near in (-2, -1, 0, 1, 2, 3, 200):
            for lead in (0, 77):
                piece = noise[5000:6000]
                yield "a match as far as the window", (
                    noise[:lead] + piece + bytes((1 << log) + near - len(piece)) + piece + text[:300])


def last_repeats():
    """A last block of 1.5.7's lazy searches whose sequences are all repeats of the last offset, one literal before each, but
    for the last, which repeats the offset before right away. The section is then a description of 2 bytes for the
    literal lengths and 1 byte of bits, and libzstd leaves the block raw. (1.4.8 would need matches of 3 bytes.)"""
    rng = random.Random(9)
    first = bytearray(rng.randbytes(128 * KB))
    last, before = 5900, 2521
    for at, offset in ((4000, before), (6000, last)):
        first[at - 1] = first[at - 1 - offset] ^ 1
        first[at:at + 1400] = first[at - offset:at - offset + 1400]
        first[at + 1400] = first[at + 1400 - offset] ^ 1
    for n in (4, 5, 6, 10, 18, 19, 23):
        for length in (8, 20):
            data = bytearray(first)
            for _ in range(n - 1):
                data.append(data[-last] ^ 0x5A)
                for _ in range(length):
                    data.append(data[-last])
            for _ in range(length):
                data.append(data[-before])
            data.append(data[-before] ^ 0x33)
            yield "repeats, and one of the offset before", bytes(data) + rng.randbytes(40)


def fixed(version="1.4.8"):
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
    for edge in BOUNDARIES + [384 * KB, 65536 + 256] + ([32 * KB, 64 * KB, 1 << 20] if version == "1.5.7" else []):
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
    for name, data in (*rare(), *last_repeats()):
        add(name, data)
    add("text 2 MB", text[:2_000_000])
    add("binary 2 MB", binary[:2_000_000])
    if version == "1.5.7":
        for name, data in optimal():
            add(name, data)
    cases = [(name, data, level) for data, name in inputs.items() for level in LEVELS[version]]
    cases += [(name, data, level) for name, data in splits() for level in LEVELS[version]]
    # above 15 nothing is ported for 1.4.8, and above 22 for 1.5.7; `compress` takes its level 15
    return cases + [("text", text[:n], level) for n in (0, 1000, 300_000) for level in (16, 19, 22, 23, 99, -5)
                    if level not in LEVELS[version]]


def optimal():
    """For 1.5.7's optimal parsers: matches as long as their limits, of 3 bytes, at the end of a block, right after each other;
    and blocks that are split after the search, whose parts are of different kinds, one of them raw or RLE"""
    rng = random.Random(12)
    text, binary = sources()
    noise = rng.randbytes(1 << 18)
    for n in (3, 4, 7, 12, 13, 24, 32, 33, 48, 64, 128, 256, 257, 384, 512, 577, 999, 1000, 1001, 4095, 4096, 4097, 9000):
        piece = noise[:n]
        yield "a match of a length and shorter ones", b"".join(
            piece + noise[20_000 + i * 11:20_000 + i * 11 + i % 11] + text[i * 40:i * 40 + 30] for i in range(12))
    for n in (3000, 40_000, 200_000):
        # words of 3 bytes, near and far
        words = [noise[i * 3:i * 3 + 3] for i in range(400)]
        yield "words of 3 bytes", b"".join(rng.choice(words) + (noise[:1] if rng.random() < 0.3 else b"") for _ in range(n // 3))
        yield "numbers", b"".join(b"%d," % rng.randrange(3000) for _ in range(n // 5))
    for order in range(6):
        parts = [text[:40_000], binary[2_000_000:2_030_000], noise[:20_000], bytes(9000), skewed(rng, 15_000),
                 repeats(rng, 30_000, text)]
        rng.shuffle(parts)
        yield "a block of parts of several kinds", b"".join(parts) + text[500_000:560_000]
        yield "the same, after a block", text[1_000_000:1_000_000 + 128 * KB] + b"".join(parts) * 2
    for share in (3, 10, 40):
        # few sequences, but more than 300, far apart in noise: parts that are written raw, with repeats around them
        out = bytearray(text[:60_000])
        for i in range(500):
            out += noise[i * 200:i * 200 + 4 * share] + out[-5000 - i % 3:][:5 + i % 9]
        yield "matches in noise", bytes(out) + text[:30_000]
    for seed in range(24):
        yield "a raw part with sequences before their repeats", raw_parts(random.Random(seed))
    for gap in (0, 1, 2, 3):
        base = noise[:3000]
        out = bytearray(base)
        for i in range(2000):
            a = rng.randrange(2900)
            out += base[a:a + rng.randrange(4, 60)] + noise[i * gap:i * gap + gap]
        yield "copies right after each other", bytes(out)


def options(program):
    """The two options in either order, one alone, both of one kind, and none"""
    data = b"options, options, options and options; " * 9
    frames, good = {}, True
    for version in VERSIONS:
        exact = f"--exact={version}"
        for words in (["-7", exact], [exact, "-7"], [exact], ["-3", exact], ["--exact", exact], ["--exact=", exact],
                      [exact, "-0"], [], ["-3"], ["-7"]):
            frames[" ".join(words)] = subprocess.run([program, *words], input=data, capture_output=True).stdout
        seven = libzstd(data, 7, version) if covers(7, len(data), version) else frames["-7"]
        good = (good and frames[f"-7 {exact}"] == frames[f"{exact} -7"] == seven
                and frames[exact] == frames[f"-3 {exact}"] == frames[f"{exact} -0"] == libzstd(data, 3, version)
                and frames[f"--exact {exact}"] == frames[f"--exact= {exact}"] == frames[exact]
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
    # at this size 1.4.8 covers -3 but not -14, and 1.5.7 both, but not -99; the last word that asks for a version counts
    cases = [([], b""), (["--fast=3"], b""), (["--fast=3", "--exact"], UNSUPPORTED), (["-14"], b""), (["-99"], b""), (["-14", "--exactly"], b""), (["-14", "x", "--exact"], b"")]
    for word in ("--exact", "--exact=", "--exact=1.4", "--exact=1.4.80", "--exact=1.5.6", "--exact=x" + "y" * 300):
        cases += [([word], UNSUPPORTED), (["-14", word], UNSUPPORTED), ([word, "-3"], UNSUPPORTED)]
    for version in VERSIONS:
        exact = f"--exact={version}"
        said = warning(14, len(data), version) if version == "1.4.8" else b""
        cases += [([option_of(k), exact], warning(k, len(data), version) if version == "1.4.8" else b"") for k in (-1, -45, -999_999)]
        cases += [([w, exact], b"") for w in ("--fast=", "--fast=0", "--fast=x", "--fast=1000000", "--fast", "--fast=3x")]
        cases += [(["-14", exact], said), ([exact, "-14"], said), (["-99", exact], warning(99, len(data), version)),
                  (["-3", exact], b""), ([exact], b""), (["-14", exact + " "], UNSUPPORTED), (["-14", "x", exact], b""),
                  ([exact, "--exact"], UNSUPPORTED), (["--exact", exact], b"")]
    for words, said in cases:
        name = " ".join(words) or "no arguments"
        run = subprocess.run([program, *words], input=data, capture_output=True)
        check(f"{name}: exit status {run.returncode}, said {run.stderr!r}", (run.returncode, run.stderr) == (0, said))
        if said:
            # `--exact` where it has no frame stops at level 15
            plain = subprocess.run([program, *("-15" if w == "-99" else w for w in words if not w.startswith("--exact"))],
                                   input=data, capture_output=True)
            check(f"{name}: the output isn't the one without --exact, of level 15 at most", plain.stdout == run.stdout)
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


def big(version="1.4.8"):
    """Larger than the window at every level: up to 4 MB there"""
    rng = random.Random(2)
    text, binary = sources()
    data = text[:5_000_000] + rng.randbytes(1_000_000) + binary + text[:3_000_000] + mixed(rng, text, binary, 3_000_000)
    return [(name, d, level) for name, d in [("sources, a program and noise", data), ("20 MB of zeros", bytes(20_000_000))]
            for level in LEVELS[version] if level]


def huge(version):
    """On both sides of 64 MiB, and larger than a window of 128 MiB: copies of all lengths from anywhere before, some changed"""
    rng = random.Random(13)
    text, binary = sources()
    out = bytearray(text + binary + rng.randbytes(2_000_000))
    while len(out) < 150_000_000:
        a, n = rng.randrange(len(out)), rng.choice([40, 100, 3000, 200_000, 2_000_000])
        piece = bytearray(out[a:a + rng.randrange(20, n)])
        for _ in range(len(piece) // rng.choice([100, 5000, 1 << 30])):
            piece[rng.randrange(len(piece))] = rng.randrange(256)
        out += piece + rng.randbytes(rng.randrange(30))
    edge = 1 << 26
    cases = [(f"copies, {n} bytes", bytes(out[:n]), level) for n in (edge - 1, edge, edge + 1, edge + 200) for level in (22,)]
    cases += [("copies", bytes(out[:90_000_000]), level) for level in (-1, 1, 3, 9, 16, 19, 20, 21)]
    zeros = bytearray(70_000_000)
    for _ in range(3000):
        zeros[rng.randrange(len(zeros))] = rng.randrange(256)
    return [c for c in cases + [("copies", bytes(out[:150_000_000]), 22), ("nearly zeros", bytes(zeros), 22),
                                ("noise", rng.randbytes(edge + 300_000), 22)] if covers(c[2], len(c[1]), version)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--program", default=COMPRESS)
    parser.add_argument("--levels", help="only these, as in 1,3")
    parser.add_argument("--fuzz", type=int, default=0, metavar="INPUTS")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--big", action="store_true")
    parser.add_argument("--huge", action="store_true")
    parser.add_argument("--large", action="store_true")
    parser.add_argument("--version", choices=VERSIONS)
    args = parser.parse_args()
    if args.large:
        import large
        failures = large.main(args.program, args.levels and [int(k) for k in args.levels.split(",")])
        print("FAILED" if failures else "PASSED")
        sys.exit(1 if failures else 0)
    failures = 0
    for version in [args.version] if args.version else VERSIONS:
        failures += one(args, version)
    failures += options(args.program) + warnings(args.program)
    print("FAILED" if failures else "PASSED")
    sys.exit(1 if failures else 0)


def one(args, version):
    cases = (huge(version) if args.huge else big(version) if args.big else fuzz(args.seed, args.fuzz, version) if args.fuzz
             else fixed(version))
    if args.levels:
        wanted = {int(k) for k in args.levels.split(",")}
        cases = [c for c in cases if c[2] in wanted]
    return run(args.program, cases, "huge inputs" if args.huge else "big inputs" if args.big else f"fuzz, seed {args.seed}" if args.fuzz else "fixed inputs", version,
               6 if args.huge else None)


if __name__ == "__main__":
    sys.exit(main())
