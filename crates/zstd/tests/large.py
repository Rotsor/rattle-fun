"""`exact.py --large`: inputs around 3500 MiB, where libzstd 1.5.7 starts to lower the indexes in its tables, past 4 GiB, and one of 7.4 GB,
where it does so twice. For each case the frames of `compress --exact=1.5.7` and of the reference's `zprocess` have to be the same file,
and our `decompress` and the system's libzstd have to get the input back from it.

It takes 75 minutes, some 20 GB of disk in the folder of temporary files (TMPDIR), which it deletes, and up to 16 GB of memory.
`renumber.py` tests far more of this on small inputs, but with other limits than the real ones.
"""

import ctypes
import filecmp
import mmap
import os
import random
import subprocess
import sys
import tempfile
import threading
import time

import exact

MB = 1 << 20
EDGE = 3500 * MB
DECOMPRESS = os.path.join(exact.CRATES, "bazel-bin/zstd/decompress/decompress")
THEIRS = os.path.join(exact.WORKSPACE, "corpus", "libzstd", "1.5.7", "zprocess")
TWICE = 7_400_000_000
# an index is the position and 2, and for btultra2, whose first block is read twice, that block's length too
FIRST, FIRST_ULTRA2 = EDGE - 1, EDGE - 1 - 128 * 1024
# where the second correction happens for windows from 512 KB to 128 MB, and the other places worth varied data
VARIED = [(0, 24 * MB), (EDGE - 150 * MB, EDGE + 40 * MB), ((1 << 32) - 8 * MB, (1 << 32) + 8 * MB), (2 * EDGE - 8 * MB, 2 * EDGE + 8 * MB)]


def varied(rng, text, binary, size):
    """Pieces of text and of a program, some with bytes changed, noise and runs"""
    k = rng.random()
    if k < 0.06:
        return rng.randbytes(min(size, 60_000))
    if k < 0.1:
        return bytes([rng.randrange(256)]) * min(size, 90_000)
    source = text if k < 0.6 else binary
    a, n = rng.randrange(len(source) - 1000), min(size, rng.choice([700, 20_000, 300_000, MB]))
    piece = bytearray(source[a:a + n])
    for _ in range(len(piece) // rng.choice([200, 5000, 1 << 30])):
        piece[rng.randrange(len(piece))] = rng.randrange(256)
    return piece


def write(path, size, everywhere):
    """The input: varied data everywhere, or only at VARIED and a little elsewhere, with a repeated text between"""
    rng = random.Random(17)
    text, binary = exact.sources()
    filler = text[:300] * (MB // 300)
    with open(path, "wb") as f:
        at = 0
        while at < size:
            inside = everywhere or any(a <= at < b for a, b in VARIED)
            piece = varied(rng, text, binary, size - at) if inside or rng.random() < 0.01 else filler[rng.randrange(300):]
            piece = piece[:size - at]
            f.write(piece)
            at += len(piece)


def timed(words, source, output, size):
    """Runs a program from the first bytes of a file to a file: its status, seconds and peak memory in MB"""
    with open(output, "wb") as out:
        head = subprocess.Popen(["head", "-c", str(size), source], stdout=subprocess.PIPE)
        started = time.time()
        process = subprocess.Popen(words, stdin=head.stdout, stdout=out)
        head.stdout.close()
        _, status, usage = os.wait4(process.pid, 0)
        process.returncode = os.waitstatus_to_exitcode(status)
        head.wait()
    return process.returncode, time.time() - started, usage.ru_maxrss // 1024


def ours_back(frame, source, size):
    """Whether our `decompress` gives the input back"""
    with open(frame, "rb") as f:
        back = subprocess.Popen([DECOMPRESS], stdin=f, stdout=subprocess.PIPE)
        same = subprocess.run(["cmp", "-n", str(size), "-", source], stdin=back.stdout, capture_output=True).returncode == 0
        # and that nothing follows
        more = back.stdout.read(1)
        back.stdout.close()
        return back.wait() == 0 and same and not more


def libzstd_back(frame, source, size):
    """Whether the system's libzstd gives the input back"""
    z = ctypes.CDLL("libzstd.so.1")
    libc = ctypes.CDLL(None)
    z.ZSTD_decompress.restype = ctypes.c_size_t
    z.ZSTD_decompress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
    libc.memcmp.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    data = open(frame, "rb").read()
    with open(source, "rb") as f, mmap.mmap(f.fileno(), 0, flags=mmap.MAP_PRIVATE) as wanted, mmap.mmap(-1, size + 1) as out:
        there, here = ctypes.c_char.from_buffer(wanted), ctypes.c_char.from_buffer(out)
        n = z.ZSTD_decompress(ctypes.addressof(here), size + 1, data, len(data))
        good = n == size and libc.memcmp(ctypes.addressof(here), ctypes.addressof(there), size) == 0
        del there, here
    return good


def cases():
    """The file, the level and the size. Those of cheap levels are varied everywhere."""
    for level in (1, 3):
        for size in (FIRST - 1, FIRST, FIRST + 1, FIRST + 131072, (1 << 32) - 2, (1 << 32) - 1, 1 << 32, 4_500_000_000):
            yield "varied", level, size
    for level in (-100, -1, 2, 4, 5):
        yield "varied", level, FIRST + 100_000_000
    yield "varied", 1, TWICE
    yield "varied", 3, TWICE
    yield "filled", 5, TWICE
    yield "filled", 9, TWICE
    for level in range(6, 23):
        first = FIRST_ULTRA2 if level >= 19 else FIRST
        # each strategy's last size without a correction and first with one
        if level in (7, 9, 13, 16, 18, 19, 22):
            yield "filled", level, first - 1
            yield "filled", level, first
        yield "filled", level, EDGE + 40 * MB
    for level in (9, 15, 17, 22):
        yield "filled", level, (1 << 32) + 6 * MB


def main(program, levels):
    listed = [c for c in cases() if not levels or c[1] in levels]
    failures, started, lock = 0, time.time(), threading.Condition()
    room = 16_000_000_000
    with tempfile.TemporaryDirectory() as folder:
        for kind in ("varied", "filled"):
            sizes = [c[2] for c in listed if c[0] == kind]
            if sizes:
                write(os.path.join(folder, kind), max(sizes), kind == "varied")

        def one(number, kind, level, size):
            source = os.path.join(folder, kind)
            a, b = (os.path.join(folder, f"{number}.{who}") for who in ("ours", "theirs"))
            wrong = []
            code, seconds, peak = timed([program, exact.option_of(level), "--exact=1.5.7"], source, a, size)
            code2, seconds2, peak2 = timed([THEIRS, str(level)], source, b, size)
            if code or code2:
                wrong.append(f"exit status {code}, libzstd's {code2}")
            elif not filecmp.cmp(a, b, shallow=False):
                wrong.append(exact.difference(open(a, "rb").read(), open(b, "rb").read()))
            if not ours_back(a, source, size):
                wrong.append("`decompress` doesn't give the input back")
            # in a process of its own, as what this one has mapped would count in the peaks of those that it starts
            if subprocess.run([sys.executable, __file__, a, source, str(size)]).returncode:
                wrong.append("libzstd doesn't give the input back")
            n = os.path.getsize(a)
            os.unlink(a)
            os.unlink(b)
            return wrong, (f"{level} on {kind}, {size} bytes to {n}: {seconds:.0f} s and {peak} MB, libzstd {seconds2:.0f} s and {peak2} MB")

        def work(number, case, needs):
            nonlocal failures, room
            try:
                wrong, said = one(number, *case)
            except Exception as error:
                wrong, said = [repr(error)], f"{case}"
            with lock:
                failures += bool(wrong)
                print(("FAIL " + "; ".join(wrong) + ": " if wrong else "  ") + said, flush=True)
                room += needs
                lock.notify_all()

        threads = []
        for number, case in enumerate(listed):
            # the largest process has an input, its output and tables of up to 1 GB
            needs = int(case[2] * (1.35 if case[0] == "varied" else 1.05)) + 1_000_000_000
            with lock:
                lock.wait_for(lambda: room >= needs)
                room -= needs
            threads.append(threading.Thread(target=work, args=(number, case, needs)))
            threads[-1].start()
        for thread in threads:
            thread.join()
    print(f"large inputs, 1.5.7: {len(listed)} frames, {time.time() - started:.0f}s, {failures} failures")
    return failures


if __name__ == "__main__":
    sys.exit(0 if libzstd_back(sys.argv[1], sys.argv[2], int(sys.argv[3])) else 1)
