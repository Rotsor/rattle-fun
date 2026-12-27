#!/usr/bin/env python3
"""The score of `../TUNING.md`: how far our compressor is from libzstd's speed/size curve: 1.5.7's,
with 1.4.8's reported after it (until 2026-12-24 it was 1.4.8's alone).

Usage, from crates/, after `python3 -I zstd/tests/corpus.py`:

    ../bin/bazel build //zstd/compress //zstd/tests/loop
    python3 zstd/tests/tune.py --save NAME          # keep the current build in corpus/builds/NAME
    python3 zstd/tests/tune.py NAME                 # its score on development, levels 1 to 15
    python3 zstd/tests/tune.py NAME --quick         # levels 1, 3, 5, 7 and 9
    python3 zstd/tests/tune.py NAME --high --under 2         # levels 16 to 22, on the files of less than 2 MB
    python3 zstd/tests/tune.py NAME OTHER           # two builds, and OTHER's score over NAME's
    python3 zstd/tests/tune.py NAME OTHER --decompress          # the time libzstd 1.5.7 takes to decompress their frames (1.4.8 until 2026-12-25)
    python3 zstd/tests/tune.py NAME [OTHER] --joint             # the joint score too: size, compression and decompression
    python3 zstd/tests/tune.py NAME OTHER --validation "WHY"    # one look at validation, logged; with --joint, the same look
    python3 zstd/tests/tune.py NAME --profile json/gsoc-2018.json --level 3

    python3 zstd/tests/tune.py NAME --half 1        # only what was development until phase 9; 2: what was validation
    python3 zstd/tests/tune.py NAME OTHER --validation "WHY" --set validation2   # the set of phases 9 and 10

A build is a folder in `corpus/builds/` (or a path) with two programs: `compress`, the product, and
`loop`, below. `--levels`, `--kinds` and `--rounds` make a run smaller or more careful.

THE SCORE. For each file, libzstd's (time, size) at levels 1 to 15 are points in log time and
log size, and the reference is their lower convex hull, from the fastest point to the smallest. The
score of a level of ours is our size over the reference's at our time. Slower than the hull's end, the
reference is its smallest size. Faster than its start, it goes on with the slope between its two
ends, since there is no level 0 to ask; the table counts these files (`<`). "Time" is our time over
the reference's at our size, at its nearest end if our size is off the curve. It means nothing where
all of libzstd's levels give about the same size, so files whose curve spans less than 2% are left out
of it, and `same level` has all files: our time over that of libzstd's same level.
Averages are geometric: over a kind's files, then over kinds.
Levels 16 to 22 are scored apart from the others (`--high`), against the hull of libzstd's levels 1 to 22, whose times are cached
apart too, so that the scores of levels 1 to 15 stay what they were.

THE TIMES. All programs are timed the same way, one at a time, pinned to one core (`--core`), each
time the best of at least three rounds, or two if it is over 0.1 s; in a round, the programs compared run one right after the other, in
an order that turns. A round is thrown away and run again if other processes used the machine or the
program waited for its core; a job whose two best rounds disagree by more than 2% (5% if long) gets more of them.

- Files of 1 MB or more: the whole process, from standard input to /dev/null: `compress -LEVEL`, and
  `zprocess.c` with libzstd. Both are static programs, and start and stop in about 0.25 ms.
- Smaller files take less than a process does to start. One process compresses all of them in turn,
  several times over, and takes each file's least time by its own clock: `loop`, which calls our
  `compress_level`, and `zloop.c`, which calls libzstd's `ZSTD_compress`. Both make their tables and
  their output anew for each file. The files alternate because one alone, again and again, teaches the
  processor's branch predictor its bytes: that took a third off the time of 5 KB files. So these are the
  times of a warm process, and the large files' those of a cold one. `loop` is built from the same
  `encoder` as `compress`, and the script checks that they write the same bytes.

What isn't compressing is made the same for both sides, or it would hide or fake a difference:
- `zprocess.c` reads its input as `compress` does. `zfilter.c`, which `bench.py` used before, takes 2 ms
  longer for 8 MB, or 8% of the time at level 1.
- glibc's `memset` clears blocks over 2 KB with `rep stosb`, which on this machine (Zen 3) seems to
  leave them out of the caches. libzstd clears its tables so, and then took up to twice as long as with ordinary
  stores, as ours are cleared, on files of 100 to 700 KB in a warm process (up to 13% on 1 MB in a cold
  one). GLIBC_TUNABLES turns this off, so our reference is faster than libzstd usually is here.
- `zloop.c` keeps the memory that it frees, as Rattle's allocator does.

The curves are timed once and cached in `corpus/cache/` (`--curves` times them again). Absolute times
can't be cached fairly, since the machine drifts by more than what we look for. So each run times
1.4.8 again at the same level, next to ours, and our time on the cached curve is 1.4.8's cached time
there times the ratio of the two, for both versions' curves. Only ratios between libzstd's own levels, timed together, come from
the cache. The newest libzstd's curve is timed together with 1.4.8's.

THE JOINT SCORE (`--joint`; phase 15 of TUNING.md) is score * (D / D_ref) ^ p. D is the time that libzstd 1.5.7's decoder takes for
our frame, D_ref the same for libzstd's own frame at our compression time: between the hull's two levels around it, in logs, as the size
is. Off the hull, D_ref is that of its nearest end. The price p is one per level, the same for all files, read off the mean curve of development: 0.19 at
level 1, 0.10 at 2, 0.07 at 3 to 8 and 0.05 from 9 on (`price_of`). All is printed at p and at 2p, as a change has to be better at both.
`--reprice FILE,...` prints the joint score again from the `--json` of an earlier run, or of several with other levels, without timing anything,
with today's prices.
- The timing: `zloop.c d` with libzstd 1.5.7 reads all frames into memory, then decodes them one after the other, over and over, each into
  a new block of memory that the process has already touched. The files under 1 MB are one process with 12 passes, the others another with 3;
  each has at least three rounds, and the least time counts. Ours and libzstd's frames go through the same program, so both are warm alike.
- The drift: libzstd 1.5.7's decoding curve (its own frames of all levels, timed in the same rounds) is cached in `corpus/cache/`, as the
  compression curves are. Each run decodes libzstd's frames of the same level beside ours, in the same rounds, and D is the
  cached time of those frames times the ratio of the two.
- For two builds, the turning price is the p at which the change neither gains nor loses, and on which side of it the second build is better
  ("none": the same verdict at every price). For the row of all levels it is one p for all of them; "times p" says it as a multiple of the levels' prices.
- `--joint` adds about 8 s for a level and build; two builds at levels 1 to 15 take some 20 minutes in all.
- Our own decoder isn't timed here; `whole.py` does that.

THE NOISE, from one build against itself on 2026-12-23, on an idle machine (3 runs at levels 1 to 15 and 4
quick ones): the overall score changed by at most 0.0001, one level's by 0.0006, one kind's over all levels
by 0.001, and one kind's at one level by 0.004 (95% of them by 0.001). In time at the same level: 0.2%
overall, 0.9% for a level, 1.2% for a kind at a level (95%). Two builds that differed only in where their
functions lie changed the overall score by 0.0001 too (in
quick runs, with an earlier way of timing the small files). A run takes 4 minutes for one build and 6 for two (without `--joint`);
a quick one, under a minute.

VALIDATION is `validation5` since 2026-12-25. It was `validation4` in phases 11 and 12, `validation3` in the retest after phase 10 and `validation2` in phases 9 and 10 (`--set NAME`),
and before them what is now half 2 of development (`--half 2`). It
prints scores by kind and nothing about single files, and each look adds a line to
`validation.log` before it starts, with the reason. `--final` is the same for the sealed test set.
"""

import argparse
import concurrent.futures
import ctypes
import datetime
import hashlib
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import tarfile
import tempfile
import time
import types
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CRATES = os.path.dirname(os.path.dirname(HERE))
CORPUS = os.path.join(os.path.dirname(CRATES), "corpus")
CACHE = os.path.join(CORPUS, "cache")
BUILDS = os.path.join(CORPUS, "builds")
LOG = os.path.join(HERE, "validation.log")

LEVELS = list(range(1, 16))
HIGH = list(range(16, 23))
PRICES = {1: 0.19, 2: 0.10, **dict.fromkeys(range(3, 9), 0.07)}  # of decompression time in the joint score: the mean curve's slope at a level
PRICE = 0.05  # and at the other levels: its average from level 1 to 15
HALVES = ["development", "validation"]  # the manifest's names of the two halves of development
QUICK = [1, 3, 5, 7, 9]
LARGE = 1_000_000  # from here on, a file is timed as a process
LONG = 0.1  # seconds: longer runs vary less, and get two rounds, or up to four if those disagree
ENVIRONMENT = {"GLIBC_TUNABLES": "glibc.cpu.x86_rep_stosb_threshold=1000000000"}  # see above
FLAT = 1.02  # a curve that spans less in size says nothing of the time at equal size
OLD, NEW = "1.4.8", "1.5.7"
LIBZSTD = {
    OLD: ("https://github.com/facebook/zstd/releases/download/v1.4.8/zstd-1.4.8.tar.gz",
          "32478297ca1500211008d596276f5367c54198495cf677e9439f4791a4c69f24"),
    NEW: ("https://github.com/facebook/zstd/releases/download/v1.5.7/zstd-1.5.7.tar.gz",
          "eb33e51f49a15e023950cd7825ca74a4a2b43db8354825ac24fc1b7ee09e6fa3"),
    # for `final.py` only; the release's own zstd-1.6.0.tar.gz.sha256 says the same
    "1.6.0": ("https://github.com/facebook/zstd/releases/download/v1.6.0/zstd-1.6.0.tar.gz",
              "2ba599ae2a257976278e7e71e998433a387bfd18aa7b78678229fd5d84f5e9b8"),
}
# zstd's own Makefile has -O3. Static, as our programs are, so that they start alike.
FLAGS = ["-O3", "-static-pie", "-fPIE"]


def file_sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def geomean(values):
    values = list(values)
    return math.exp(sum(map(math.log, values)) / len(values)) if values else math.nan


# ---- the programs

class Program:
    """Something that compresses: `whole` as a process, `loop` many times in one."""

    def __init__(self, name, whole, loop, prefix):
        self.name, self.whole, self.loop, self.prefix = name, whole, loop, prefix
        self.key = hashlib.sha256((file_sha(whole) + file_sha(loop)).encode()).hexdigest()[:16]

    def command(self, paths, level, passes):
        """A command, and the path of its standard input. Without passes, it is for one large file."""
        if passes:
            return [self.loop, str(level), str(passes), *paths], None
        return [self.whole, f"{self.prefix}{level}"], paths[0]


def passes_at(level):
    """How often `loop` goes over the small files, which take from 15 ms at level 1 to 0.5 s at 15"""
    return 6 if level < 5 else 3 if level < 10 else 2


def libzstd(version):
    """zprocess and zloop with this libzstd, built once from its release in `corpus/libzstd/`."""
    folder = os.path.join(CORPUS, "libzstd", version)
    whole, loop = os.path.join(folder, "zprocess"), os.path.join(folder, "zloop")
    if not (os.path.exists(whole) and os.path.exists(loop)):
        url, sha = LIBZSTD[version]
        archive = os.path.join(CORPUS, "downloads", f"zstd-{version}.tar.gz")
        if not os.path.exists(archive):
            with urllib.request.urlopen(url, timeout=120) as r, open(archive, "wb") as f:
                f.write(r.read())
        if file_sha(archive) != sha:
            sys.exit(f"{archive} isn't the release that was pinned")
        source = os.path.join(folder, "source")
        os.makedirs(source, exist_ok=True)
        top = f"zstd-{version}/lib/"
        with tarfile.open(archive) as f:
            for m in f.getmembers():
                if m.isreg() and m.name.startswith(top) and ".." not in m.name:
                    path = os.path.join(source, m.name[len(top):])
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, "wb") as g:
                        g.write(f.extractfile(m).read())
        code = [os.path.join(source, d, n) for d in ("common", "compress", "decompress")
                for n in sorted(os.listdir(os.path.join(source, d))) if n.endswith((".c", ".S"))]
        for exe, main in ((whole, "zprocess.c"), (loop, "zloop.c")):
            subprocess.run(["cc", *FLAGS, "-I", source, "-I", os.path.join(source, "common"), "-o", exe,
                            os.path.join(HERE, main), *code, "-lpthread"], check=True)
    return Program("libzstd " + version, whole, loop, "")


def build_named(name):
    folder = name if os.sep in name else os.path.join(BUILDS, name)
    whole, loop = os.path.join(folder, "compress"), os.path.join(folder, "loop")
    for path in (whole, loop):
        if not os.path.exists(path):
            sys.exit(f"no {path}; see --save")
    return Program(os.path.basename(name.rstrip(os.sep)), whole, loop, "-")


def save_build(name):
    folder = os.path.join(BUILDS, name)
    if os.path.exists(folder):
        sys.exit(f"{folder} is there already")
    # `loop` is `manual`: after `bazel build //zstd/...` alone, an older one would be copied
    subprocess.run([os.path.join(CRATES, "../bin/bazel"), "build", "//zstd/compress", "//zstd/decompress",
                    "//zstd/tests/loop"], cwd=CRATES, check=True)
    os.makedirs(folder)
    with open(os.path.join(folder, "SHA256SUMS"), "w") as f:
        for program, source in (("compress", "compress/compress"), ("decompress", "decompress/decompress"),
                                ("loop", "tests/loop/loop")):
            path = os.path.join(folder, program)
            shutil.copyfile(os.path.join(CRATES, "bazel-bin/zstd", source), path)
            os.chmod(path, 0o555)
            f.write(f"{file_sha(path)}  {program}\n")
    print(open(os.path.join(folder, "SHA256SUMS")).read(), end="")


# ---- sizes

def load(name):
    path = os.path.join(CACHE, name)
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {}


def store(name, table):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name)
    with open(path + ".part", "w") as f:
        json.dump(table, f)
    os.replace(path + ".part", path)


def decodes(frame, path):
    """Whether the system's libzstd decodes the frame to the file."""
    z = ctypes.CDLL("libzstd.so.1")
    z.ZSTD_decompress.restype = ctypes.c_size_t
    z.ZSTD_decompress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
    with open(path, "rb") as f:
        data = f.read()
    out = ctypes.create_string_buffer(len(data) + 1)
    return z.ZSTD_decompress(out, len(data) + 1, frame, len(frame)) == len(data) and out.raw[:len(data)] == data


def frame_of(program, f, level):
    with open(f["path"], "rb") as i:
        return subprocess.run([program.whole, f"{program.prefix}{level}"], stdin=i, stdout=subprocess.PIPE, check=True).stdout


def size_of(program, f, level):
    frame = frame_of(program, f, level)
    if not decodes(frame, f["path"]):
        sys.exit(f"{program.name} at level {level}: a frame doesn't decode to its input")
    if f["size"] < LARGE:
        again = subprocess.run([program.loop, str(level), "1", f["path"]], capture_output=True, check=True).stdout
        if again != frame:
            sys.exit(f"{program.name}: `loop` and `compress` write different bytes at level {level}; are they one build?")
    return len(frame)


def sizes(program, files, levels):
    """{(file, level): size}, cached by the program's checksum; on all cores, before any timing."""
    name = f"sizes-{program.key}.json"
    table = load(name)
    missing = [(f, l) for f in files for l in levels if f"{f['sha256']} {l}" not in table]
    if missing:
        with concurrent.futures.ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
            for (f, l), n in zip(missing, pool.map(lambda job: size_of(program, *job), missing)):
                table[f"{f['sha256']} {l}"] = n
        store(name, table)
    return {(f["sha256"], l): table[f"{f['sha256']} {l}"] for f in files for l in levels}


# ---- times

class Clock:
    """Times programs on one core, and watches what else the machine does."""

    def __init__(self, core, patience):
        self.core, self.patience = core, patience
        self.everywhere = os.sched_getaffinity(0)
        self.tick = os.sysconf("SC_CLK_TCK")
        self.thrown, self.waited, self.runs = 0, 0.0, 0
        self.null = os.open(os.devnull, os.O_RDWR)
        self.note = tempfile.TemporaryFile()

    def __enter__(self):
        os.sched_setaffinity(0, {self.core})
        self.wait_for_quiet()
        return self

    def __exit__(self, *_):
        os.sched_setaffinity(0, self.everywhere)

    def busy(self):
        """Seconds that all cores worked, and that this process and its children did."""
        with open("/proc/stat") as f:
            v = list(map(int, f.readline().split()[1:9]))
        own = os.times()
        return (sum(v) - v[3] - v[4]) / self.tick, sum(own[:4]), time.perf_counter()

    def others(self, since):
        """How many cores other processes used since then."""
        now = self.busy()
        return max(0.0, (now[0] - since[0]) - (now[1] - since[1])) / max(now[2] - since[2], 1e-9)

    def wait_for_quiet(self):
        start = time.perf_counter()
        while True:
            since = self.busy()
            time.sleep(0.5)
            if self.others(since) < 0.4:
                break
            if time.perf_counter() - start > self.patience:
                print("warning: the machine is still busy; timing anyway", file=sys.stderr)
                break
        self.waited += time.perf_counter() - start - 0.5

    def once(self, command, path):
        """The seconds that a program took, as a list: of the whole process, given a standard input, else
        of each of its files, by its own clock. And whether it had its core to itself."""
        actions = [(os.POSIX_SPAWN_DUP2, self.null, 1)]
        source = os.open(path, os.O_RDONLY) if path else self.null
        actions.append((os.POSIX_SPAWN_DUP2, source, 0))
        if not path:
            self.note.seek(0)
            self.note.truncate()
            actions.append((os.POSIX_SPAWN_DUP2, self.note.fileno(), 2))
        t = time.perf_counter()
        pid = os.posix_spawn(command[0], command, ENVIRONMENT, file_actions=actions)
        _, status, used = os.wait4(pid, 0)
        t = time.perf_counter() - t
        self.runs += 1
        if path:
            os.close(source)
        if status != 0:
            raise RuntimeError(f"{command} ended with status {status}")
        alone = t - (used.ru_utime + used.ru_stime) < 0.03 * t + 0.0015
        if path:
            return [t], alone
        self.note.seek(0)
        return [int(line) / 1e9 for line in self.note.read().split()], alone

    def round(self, jobs, turn):
        """One run of each of the jobs, right after each other, starting with a different one each
        turn, and backwards in every other one; run again when disturbed."""
        for attempt in range(6):
            since = self.busy()
            out, fine = [[]] * len(jobs), True
            for k in range(len(jobs)):
                i = ((k if turn % 2 == 0 else -k) + turn) % len(jobs)
                out[i], alone = self.once(*jobs[i])
                fine = fine and alone
            # the machine's clock of work has ticks of 10 ms, which say nothing of a short round
            if fine and (time.perf_counter() - since[2] < 0.1 or self.others(since) < 0.7):
                return out
            self.thrown += 1
            if attempt:
                self.wait_for_quiet()
        return out


def measure(clock, programs, files, levels, rounds, say):
    """{(file, level): the least time of each program}"""
    # what is timed together: a large file, or all of the small ones
    groups = [[f] for f in files if f["size"] >= LARGE]
    small = [f for f in files if f["size"] < LARGE]
    if small:
        groups.append(sorted(small, key=lambda f: f["sha256"]))
    jobs = [(g, level) for g in groups for level in levels]
    rows = [[] for _ in jobs]  # for each round, each program's list of times

    def one(j):
        group, level = jobs[j]
        passes = 0 if group[0]["size"] >= LARGE else passes_at(level)
        paths = [f["path"] for f in group]
        rows[j].append(clock.round([p.command(paths, level, passes) for p in programs], len(rows[j])))

    def is_long(j):
        return min(sum(times) for row in rows[j] for times in row) > LONG

    def agree(j):
        """Whether the two best rounds are close, for nine in ten of the files"""
        within = 1.05 if is_long(j) else 1.02
        pairs = [sorted(row[i][k] for row in rows[j])[:2] for i in range(len(programs)) for k in range(len(jobs[j][0]))]
        return sum(b > within * a for a, b in pairs) <= len(pairs) / 10

    for turn in range(rounds):
        say(f"round {turn + 1} of {rounds}")
        for j, (group, _) in enumerate(jobs):
            if turn < 2 or len(group) > 1 or not is_long(j):
                one(j)
    say("again where rounds disagree")
    for j in range(len(jobs)):
        while not agree(j) and len(rows[j]) < (4 if is_long(j) else 2 * rounds + 2):
            one(j)
    return {(f["sha256"], level): [min(row[i][k] for row in rows[j]) for i in range(len(programs))]
            for j, (group, level) in enumerate(jobs) for k, f in enumerate(group)}


# ---- the reference curves

class Curve:
    """The lower convex hull of (time, size) points, in logs."""

    def __init__(self, points):
        points = sorted((math.log(t), math.log(s)) for t, s in points)
        hull = []
        for p in points:
            while len(hull) >= 2 and ((hull[-1][0] - hull[-2][0]) * (p[1] - hull[-2][1])
                                      <= (hull[-1][1] - hull[-2][1]) * (p[0] - hull[-2][0])):
                hull.pop()
            hull.append(p)
        last = min(range(len(hull)), key=lambda i: (hull[i][1], hull[i][0]))
        self.hull = hull = hull[:last + 1]
        (a, b), (c, d) = hull[0], hull[-1]
        self.slope = (d - b) / (c - a) if c > a else 0.0
        self.is_flat = b - d < math.log(FLAT)

    def is_before(self, t):
        return math.log(t) < self.hull[0][0]

    def size_at(self, t):
        x = math.log(t)
        hull = self.hull
        if x <= hull[0][0]:
            return math.exp(hull[0][1] + self.slope * (x - hull[0][0]))
        for (a, b), (c, d) in zip(hull, hull[1:]):
            if x <= c:
                return math.exp(b + (d - b) * (x - a) / (c - a))
        return math.exp(hull[-1][1])

    def between(self, t, values):
        """At this time, what lies between `values` of the hull's points, in logs; at the nearest end off the hull"""
        x = math.log(t)
        logs = [math.log(values[p]) for p in self.hull]
        if x <= self.hull[0][0]:
            return math.exp(logs[0])
        for (a, _), (c, _), u, v in zip(self.hull, self.hull[1:], logs, logs[1:]):
            if x <= c:
                return math.exp(u + (v - u) * (x - a) / (c - a))
        return math.exp(logs[-1])

    def time_at(self, s):
        y = math.log(s)
        hull = self.hull
        if y >= hull[0][1]:
            return math.exp(hull[0][0])
        for (a, b), (c, d) in zip(hull, hull[1:]):
            if y >= d:
                return math.exp(a + (c - a) * (y - b) / (d - b))
        return math.exp(hull[-1][0])


def curves(args, files, high, say):
    """{file: {version: {level: (time, size)}}} for both libzstds, timed together: levels 1 to 15 or, with `high`, to 22."""
    old, new = libzstd(OLD), libzstd(NEW)
    name = f"curves{'-high' if high else ''}-{old.key}-{new.key}.json"
    reference = LEVELS + HIGH if high else LEVELS
    table = load(name)
    missing = files if args.curves else [f for f in files if f["sha256"] not in table]
    if missing:
        say(f"the reference curves of {len(missing)} files")
        bytes_of = {p.name: sizes(p, missing, reference) for p in (old, new)}
        with Clock(args.core, args.patience) as clock:
            best = measure(clock, [old, new], missing, reference, args.rounds + (0 if high else 2), say)
        for f in missing:
            sha = f["sha256"]
            table[sha] = {p.name: {str(l): (best[sha, l][i], bytes_of[p.name][sha, l]) for l in reference}
                          for i, p in enumerate((old, new))}
        store(name, table)
        say(f"timed: {clock.thrown} rounds thrown away, {clock.waited:.0f} s of waiting")
    return {f["sha256"]: table[f["sha256"]] for f in files}


# ---- scores

def score(points, files, levels, table, against):
    """{level: {file: (score, time at equal size or None, whether before the curve, time over the same
    level's)}} for the (time, size) of a program, in the time of the cached curves."""
    out = {}
    for level in levels:
        out[level] = {}
        for f in files:
            sha = f["sha256"]
            reference = {int(l): p for l, p in table[sha]["libzstd " + against].items()}
            curve = Curve(reference.values())
            t, s = points[sha, level]
            out[level][sha] = (s / curve.size_at(t), None if curve.is_flat else t / curve.time_at(s), curve.is_before(t),
                               t / reference[level][0])
    return out


def print_halves(title, files, levels, values):
    """The mean over kinds for each half of development by itself. `values`: [(name, value(level, file))]"""
    print(f"\n{title}")
    print(f"{'level':>5} " + " ".join(f"{name[:14] + ' ' + str(h):>18}" for name, _ in values for h in (1, 2)))
    for level in [*levels, "all"]:
        line = f"{level:>5} "
        for _, value in values:
            for half in HALVES:
                part = [f for f in files if f["set"] == half]
                means = [mean_of_kinds(by_kind(part, lambda sha: value(l, sha))) for l in (levels if level == "all" else [level])]
                line += f"{geomean(means):18.4f} "
        print(line)


def by_kind(files, value):
    """{kind: geometric mean of its files' values}, leaving out None"""
    kinds = {}
    for f in files:
        v = value(f["sha256"])
        kinds.setdefault(f["kind"], [])
        if v is not None:
            kinds[f["kind"]].append(v)
    return {k: geomean(v) for k, v in kinds.items()}


def mean_of_kinds(kinds):
    return geomean(v for v in kinds.values() if not math.isnan(v))


def table_by_kind(title, files, levels, value, secret):
    """Prints a row for each level, and one for all, with a column for each kind. `value(level, file)`"""
    kinds = sorted({f["kind"] for f in files})
    print(f"\n{title}")
    print(f"{'level':>5} {'all':>6} " + " ".join(f"{k[:8]:>8}" for k in kinds) + ("" if secret else "   spread  worst file"))
    names = {f["sha256"]: f"{f['kind']}/{f['name']}" for f in files}
    rows = {}
    for level in levels:
        rows[level] = by_kind(files, lambda sha: value(level, sha))
    rows["all"] = {k: geomean(rows[l][k] for l in levels if not math.isnan(rows[l][k])) for k in kinds}
    for level, row in rows.items():
        line = f"{level:>5} {mean_of_kinds(row):6.3f} " + " ".join(f"{row[k]:8.3f}" for k in kinds)
        if not secret:
            cells = [(value(l, sha), sha, l) for l in (levels if level == "all" else [level]) for sha in names]
            cells = [c for c in cells if c[0] is not None]
            spread = math.exp(statistics.pstdev(math.log(c[0]) for c in cells))
            v, sha, l = max(cells)
            line += f"   x/{spread:.3f}  {v:.3f} {names[sha]}" + (f" at {l}" if level == "all" else "")
        print(line)
    return {str(l): dict(row, all=mean_of_kinds(row)) for l, row in rows.items()}


def report(name, points, files, levels, table, against, secret):
    s = score(points, files, levels, table, against)
    before = {l: sum(v[2] for v in s[l].values()) for l in levels}
    result = {
        "score": table_by_kind(f"{name}: SCORE against libzstd {against} (our size over its size at our time; below 1 is better)",
                               files, levels, lambda l, f: s[l][f][0], secret),
        "time": table_by_kind(f"{name}: TIME at equal size, over libzstd {against}'s", files, levels, lambda l, f: s[l][f][1], secret),
    }
    if name != "libzstd " + against:
        result["same_level"] = table_by_kind(f"{name}: time over libzstd {against}'s same level", files, levels,
                                             lambda l, f: s[l][f][3], secret)
    if any(before.values()):
        print("faster than the curve's start (<), files by level: " + ", ".join(f"{l}: {n}" for l, n in before.items() if n))
    return result


# ---- the joint score

def write_frames(tmp, jobs):
    """Writes the frames of (program, file, level) into `tmp`, on half of the cores. Returns their paths."""
    paths = [os.path.join(tmp, str(i)) for i in range(len(jobs))]

    def one(job, path):
        frame = frame_of(*job)
        with open(path, "wb") as g:
            g.write(frame)

    with concurrent.futures.ThreadPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        list(pool.map(one, jobs, paths))
    return paths


def decode_times(clock, columns, files, rounds):
    """The least time that libzstd 1.5.7 takes for each frame. Each column has the paths of one frame for each file; the columns
    are timed beside each other. Returns {file: [time for each column]}"""
    loop = libzstd(NEW).loop
    out = {}
    for large in (False, True):
        group = [k for k, f in enumerate(files) if (f["size"] >= LARGE) == large]
        if not group:
            continue
        jobs = [([loop, "d", "3" if large else "12", *(paths[k] for k in group)], None) for paths in columns]
        rows = []

        def agree():
            pairs = [sorted(row[i][k] for row in rows)[:2] for i in range(len(jobs)) for k in range(len(group))]
            return sum(b > 1.02 * a for a, b in pairs) <= len(pairs) / 10

        while len(rows) < rounds or len(rows) < 2 * rounds + 2 and not agree():
            rows.append(clock.round(jobs, len(rows)))
        for n, k in enumerate(group):
            out[files[k]["sha256"]] = [min(row[i][n] for row in rows) for i in range(len(jobs))]
    return out


def decode_curves(args, files, high, say):
    """{file: {level: the time to decode libzstd 1.5.7's own frame}}, all levels timed beside each other, cached"""
    new = libzstd(NEW)
    name = f"decode{'-high' if high else ''}-{new.key}.json"
    reference = LEVELS + HIGH if high else LEVELS
    table = load(name)
    missing = files if args.curves else [f for f in files if f["sha256"] not in table]
    if missing:
        say(f"the decoding curves of {len(missing)} files")
        tmp = tempfile.mkdtemp(prefix="zstd-tune-")
        try:
            paths = write_frames(tmp, [(new, f, l) for l in reference for f in missing])
            columns = [paths[i:i + len(missing)] for i in range(0, len(paths), len(missing))]
            with Clock(args.core, args.patience) as clock:
                times = decode_times(clock, columns, missing, args.rounds + 1)
        finally:
            shutil.rmtree(tmp)
        for sha, row in times.items():
            table[sha] = {str(l): t for l, t in zip(reference, row)}
        store(name, table)
    return {f["sha256"]: table[f["sha256"]] for f in files}


def decodings(args, programs, files, levels, bytes_of, say):
    """The decoding curves, and for each program {(file, level): the time to decode its frame, in the curves' time}"""
    table = decode_curves(args, files, max(levels) > max(LEVELS), say)
    new = libzstd(NEW)
    out = [{} for _ in programs]
    for level in levels:
        say(f"decoding level {level}")
        tmp = tempfile.mkdtemp(prefix="zstd-tune-")
        try:
            paths = write_frames(tmp, [(p, f, level) for p in [new, *programs] for f in files])
            columns = [paths[i:i + len(files)] for i in range(0, len(paths), len(files))]
            for i, p in enumerate(programs):
                for f, path in zip(files, columns[i + 1]):
                    if os.path.getsize(path) != bytes_of[i][f["sha256"], level]:
                        sys.exit(f"{p.name} at level {level}: a frame hasn't the size it had before")
            with Clock(args.core, args.patience) as clock:
                times = decode_times(clock, columns, files, args.rounds)
        finally:
            shutil.rmtree(tmp)
        for sha, row in times.items():
            for i in range(len(programs)):
                out[i][sha, level] = table[sha][str(level)] * row[i + 1] / row[0]
    return table, out


def price_of(level):
    return PRICES.get(level, PRICE)


def priced(cell, level):
    """A cell with the joint score at the level's price"""
    price, slow = price_of(level), cell["decode"] / cell["decode_ref"]
    return dict(cell, price=price, joint=cell["score"] * slow ** price, joint2=cell["score"] * slow ** (2 * price))


def reprice(paths):
    """Prints the joint score again from the JSON of a run, or of several with other levels of the same builds"""
    runs = []
    for path in paths.split(","):
        with open(path) as f:
            runs.append(json.load(f)["joint"])
    names = [n for n in runs[0] if n != "change"]
    cells = [{(int(l), f): c for run in runs for key, c in run[n]["files"].items() for f, l in [key.rsplit(" ", 1)]} for n in names]
    keys = {f for _, f in cells[0]}
    levels = sorted({l for l, _ in cells[0]})
    with open(os.path.join(CORPUS, "manifest.json")) as f:
        files = [f for f in json.load(f) if f["set"] in HALVES and f"{f['kind']}/{f['name']}" in keys]
    if len(files) != len(keys):
        sys.exit("the manifest hasn't the files of that run")
    tables = [{(l, f["sha256"]): priced(q[l, f"{f['kind']}/{f['name']}"], l) for f in files for l in levels} for q in cells]
    report_joint([types.SimpleNamespace(name=n) for n in names], tables, files, levels, False)


def joint(points, decoded, files, levels, table, decode_table):
    """{(level, file): the parts of the joint score}, for one program"""
    out = {}
    for f in files:
        sha = f["sha256"]
        reference = table[sha]["libzstd " + NEW]
        curve = Curve(reference.values())
        at = {(math.log(t), math.log(s)): decode_table[sha][l] for l, (t, s) in reference.items()}
        for level in levels:
            t, s = points[sha, level]
            d, ref = decoded[sha, level], curve.between(t, at)
            out[level, sha] = priced({"time": t, "size": s, "decode": d, "decode_ref": ref, "score": s / curve.size_at(t),
                                      "same_level": d / decode_table[sha][str(level)]}, level)
    return out


def joint_words(result, programs):
    """The overall joint scores for the log of looks"""
    words = [f" joint:{p.name}={r['joint']:.4f} ({r['joint2']:.4f} at 2p)" for p in programs for r in [result[p.name]["levels"]["all"]]]
    if "change" in result:
        r = result["change"]["levels"]["all"]
        words.append(f" joint:change={r['joint']:.4f} ({r['joint2']:.4f} at 2p)")
    return "".join(words)


def mean_log(files, value):
    """The mean over kinds of the mean over files, of a value that is a logarithm already"""
    kinds = {}
    for f in files:
        kinds.setdefault(f["kind"], []).append(value(f["sha256"]))
    return statistics.fmean(statistics.fmean(v) for v in kinds.values())


def turning(size, other):
    """Where size + x * other is 0, and on which side of it the change is better, as text; and x or None"""
    if abs(other) > 1e-12 and -size / other > 0:
        return f"{-size / other:.3f} ({'below' if other > 0 else 'above'})", -size / other
    return f"none ({'worse' if size + other > 0 else 'better' if size + other < 0 else 'same'})", None


def report_joint(programs, tables, files, levels, secret):
    result = {}
    ln = math.log
    for p, q in zip(programs, tables):
        r = result[p.name] = {
            "joint": table_by_kind(f"{p.name}: JOINT SCORE at p against libzstd {NEW} (below 1 is better)", files, levels,
                                   lambda l, f: q[l, f]["joint"], secret),
            "decode": table_by_kind(f"{p.name}: D / D_ref, the time libzstd {NEW} takes to decode our frame over its own frame's at our "
                                    "compression time", files, levels, lambda l, f: q[l, f]["decode"] / q[l, f]["decode_ref"], secret),
        }
        print(f"\n{p.name}: JOINT SCORE by level\n{'level':>5} {'score':>8} {'D/D_ref':>8} {'price p':>8} {'at p':>8} {'at 2p':>8} {'D/same level':>13}")
        r["levels"] = {}
        for level in [*levels, "all"]:
            some = levels if level == "all" else [level]
            mean = {n: statistics.fmean(mean_log(files, lambda f: v(q[l, f])) for l in some) for n, v in (
                ("score", lambda c: ln(c["score"])), ("decode", lambda c: ln(c["decode"] / c["decode_ref"])), ("price", lambda c: c["price"]),
                ("joint", lambda c: ln(c["joint"])), ("joint2", lambda c: ln(c["joint2"])), ("same_level", lambda c: ln(c["same_level"])))}
            row = r["levels"][str(level)] = {n: v if n == "price" else math.exp(v) for n, v in mean.items()}
            print(f"{level:>5} {row['score']:8.4f} {row['decode']:8.4f} {row['price']:8.3f} {row['joint']:8.4f} {row['joint2']:8.4f} {row['same_level']:13.4f}")
        if not secret:
            names = {f["sha256"]: f"{f['kind']}/{f['name']}" for f in files}
            r["files"] = {f"{names[sha]} {l}": c for (l, sha), c in q.items()}
    if {f["set"] for f in files} == set(HALVES):
        for key, at in (("joint", "p"), ("joint2", "2p")):
            print_halves(f"JOINT SCORE at {at} by halves of development", files, levels,
                         [(p.name, lambda l, f, q=q: q[l, f][key]) for p, q in zip(programs, tables)])
    if len(programs) == 2:
        a, b = tables
        first, second = (p.name for p in programs)
        r = result["change"] = {
            key: table_by_kind(f"CHANGE: the joint score at {at} of {second} over {first}'s (below 1: {second} is better)", files, levels,
                               lambda l, f: b[l, f][key] / a[l, f][key], secret) for key, at in (("joint", "p"), ("joint2", "2p"))}
        print(f"\nCHANGE in the joint score by level; the turning price is where the verdict flips ({second} is better below or above it)\n"
              f"{'level':>5} {'size':>8} {'time':>8} {'score':>8} {'D/D_ref':>8} {'D':>8} {'at p':>8} {'at 2p':>8} {'turning price':>18} {'times p':>18}")
        r["levels"] = {}
        for level in [*levels, "all"]:
            some = levels if level == "all" else [level]

            def change(value):
                return statistics.fmean(mean_log(files, lambda f: value(b[l, f]) - value(a[l, f])) for l in some)

            size, ref = change(lambda c: ln(c["score"])), change(lambda c: ln(c["decode"] / c["decode_ref"]))
            d, one, two = change(lambda c: ln(c["decode"])), change(lambda c: ln(c["joint"])), change(lambda c: ln(c["joint2"]))
            length, time = change(lambda c: ln(c["size"])), change(lambda c: ln(c["time"]))
            (text, price), (multiple, times) = turning(size, ref), turning(size, one - size)
            r["levels"][str(level)] = {"size": math.exp(length), "time": math.exp(time), "score": math.exp(size), "decode_ref": math.exp(ref), "decode": math.exp(d), "joint": math.exp(one),
                                       "joint2": math.exp(two), "turning_price": price, "turning_times_p": times}
            print(f"{level:>5} {math.exp(length):8.4f} {math.exp(time):8.4f} {math.exp(size):8.4f} {math.exp(ref):8.4f} {math.exp(d):8.4f} {math.exp(one):8.4f} {math.exp(two):8.4f} {text:>18} {multiple:>18}")
    return result


# ---- what to run

def corpus_files(group, kinds, half=None, validation="validation5"):
    """The files of a group. Since phase 9 development is what were the development and the validation files (halves
    1 and 2, in the manifest under their old names), and validation is `validation5` or an older one: `validation2` to `validation4`."""
    path = os.path.join(CORPUS, "manifest.test.json" if group == "test" else "manifest.json")
    if not os.path.exists(path):
        sys.exit(f"no {path}; run corpus.py")
    with open(path) as f:
        sets = {"development": HALVES if half is None else [HALVES[half - 1]], "validation": [validation], "test": ["test"]}[group]
        files = [f for f in json.load(f) if f["set"] in sets and (not kinds or f["kind"] in kinds)]
    for f in files:
        f["path"] = os.path.join(CORPUS, f["set"], f["kind"], f["name"])
        if file_sha(f["path"]) != f["sha256"]:
            sys.exit(f"a file of {group} isn't the manifest's; run corpus.py")
    if not files:
        sys.exit("no such files")
    return files


def scores(args, programs, files, levels, secret, say):
    table = curves(args, files, max(levels) > max(LEVELS), say)
    old, new = libzstd(OLD), libzstd(NEW)
    bytes_of = [sizes(p, files, levels) for p in programs]
    with Clock(args.core, args.patience) as clock:
        best = measure(clock, [old] + programs, files, levels, args.rounds, say)
    # our times on the cached curves: by the ratio to 1.4.8's, timed next to them
    results, points = {}, []
    for i, p in enumerate(programs):
        points.append({(sha, l): (table[sha][old.name][str(l)][0] * best[sha, l][i + 1] / best[sha, l][0], bytes_of[i][sha, l])
                       for sha, l in best})
        results[p.name] = {v: report(p.name, points[i], files, levels, table, v, secret) for v in (NEW, OLD)}
    if args.newest:
        for p, against in ((new, NEW), (old, NEW), (new, OLD), (old, OLD)):
            own = {(f["sha256"], l): table[f["sha256"]][p.name][str(l)] for f in files for l in levels}
            results.setdefault(p.name, {})[against] = report(p.name, own, files, levels, table, against, secret)
    if {f["set"] for f in files} == set(HALVES):
        own = [(p.name, score(points[i], files, levels, table, NEW)) for i, p in enumerate(programs)]
        print_halves(f"SCORE against {NEW} by halves of development", files, levels,
                     [(name, lambda l, f, q=q: q[l][f][0]) for name, q in own])
    if len(programs) == 2:
        a, b = (score(q, files, levels, table, NEW) for q in points)
        first, second = programs[0].name, programs[1].name
        results["change"] = {
            "score": table_by_kind(f"CHANGE: the score of {second} over {first}'s against {NEW} (below 1: {second} is better)", files, levels,
                                   lambda l, f: b[l][f][0] / a[l][f][0], secret),
            "time": table_by_kind(f"CHANGE in time, at the same level", files, levels,
                                  lambda l, f: points[1][f, l][0] / points[0][f, l][0], secret),
            "size": table_by_kind(f"CHANGE in size, at the same level", files, levels,
                                  lambda l, f: points[1][f, l][1] / points[0][f, l][1], secret),
        }
    if args.joint:
        decode_table, decoded = decodings(args, programs, files, levels, bytes_of, say)
        results["joint"] = report_joint(programs, [joint(points[i], decoded[i], files, levels, table, decode_table) for i in range(len(programs))],
                                        files, levels, secret)
    print(f"\ntiming: {clock.runs} runs, {clock.thrown} rounds thrown away, {clock.waited:.0f} s of waiting for a quiet machine")
    if not secret:
        names = {f["sha256"]: f"{f['kind']}/{f['name']}" for f in files}
        results["files"] = {p.name: {f"{names[sha]} {l}": v for (sha, l), v in points[i].items()} for i, p in enumerate(programs)}
    return results


def decompression(args, programs, files, levels, secret, say):
    """The time libzstd 1.5.7 takes to decompress each program's frames, in one process that goes over all of them."""
    loop = libzstd(NEW).loop
    tmp = tempfile.mkdtemp(prefix="zstd-tune-")
    try:
        times = [{}, {}]
        with Clock(args.core, args.patience) as clock:
            for level in levels:
                jobs = []
                for i, p in enumerate(programs):
                    paths = [os.path.join(tmp, f"{i}.{k}") for k in range(len(files))]
                    for f, path in zip(files, paths):
                        with open(path, "wb") as g:
                            g.write(frame_of(p, f, level))
                    jobs.append(([loop, "d", "4", *paths], None))
                clock.wait_for_quiet()
                rows = [clock.round(jobs, turn) for turn in range(args.rounds + 1)]
                for i in range(2):
                    for k, f in enumerate(files):
                        times[i][f["sha256"], level] = min(r[i][k] for r in rows)
        return {"decompress": table_by_kind(f"DECOMPRESSION: libzstd {NEW}'s time for {programs[1].name}'s frames over "
                                            f"{programs[0].name}'s", files, levels, lambda l, f: times[1][f, l] / times[0][f, l], secret)}
    finally:
        shutil.rmtree(tmp)


def profile(args, program, files):
    """Where our program and libzstd 1.4.8's spend their time on one file, by bench.py's sampler: the
    whole process for a large file, else `loop` with that file alone, 100 times."""
    sys.path.insert(0, HERE)
    import bench
    import bisect
    import collections
    f = next((f for f in files if f"{f['kind']}/{f['name']}" == args.profile), None)
    if f is None:
        sys.exit("no such file in development: " + args.profile)
    tmp = tempfile.mkdtemp(prefix="zstd-tune-")
    try:
        sampler = bench.build_sampler(tmp)
        for p in (program, libzstd(OLD)):
            passes = 0 if f["size"] >= LARGE else 100
            command, _ = p.command([f["path"]], args.level, passes)
            table = bench.symbols(command[0])
            starts = [a for a, _ in table]
            count = collections.Counter()
            took = 1e9
            for _ in range(args.profile_reps):
                with open(f["path"], "rb") as i:
                    t = time.perf_counter()
                    subprocess.run(command, stdin=i, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=ENVIRONMENT)
                    took = min(took, (time.perf_counter() - t) / max(passes, 1))
                run = subprocess.run([sampler, f["path"], *command], capture_output=True, text=True, env=ENVIRONMENT)
                for a in run.stdout.split():
                    i = bisect.bisect_right(starts, int(a, 16)) - 1
                    # beyond the program itself is the kernel's page of code for it (vdso)
                    count[table[i][1] if 0 <= i < len(table) - 1 else "?"] += 1
            n = sum(count.values())
            print(f"\n{p.name} at level {args.level} on {args.profile}: {1000 * took:.3f} ms, {n} samples")
            for name, k in count.most_common(args.top):
                print(f"{100 * k / n:5.1f}% {1000 * took * k / n:8.3f} ms  {name[:110]}")
    finally:
        shutil.rmtree(tmp)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("builds", nargs="*", help="one build, or two to compare")
    parser.add_argument("--save", metavar="NAME", help="copy the programs in bazel-bin to corpus/builds/NAME")
    parser.add_argument("--quick", action="store_true", help=f"only levels {', '.join(map(str, QUICK))}")
    parser.add_argument("--high", action="store_true", help="levels 16 to 22 instead")
    parser.add_argument("--under", type=float, metavar="MB", help="only the development files of less than so many MB")
    parser.add_argument("--levels", help="only these levels, as 1,3,5")
    parser.add_argument("--kinds", help="only these kinds of development files, as json,csv")
    parser.add_argument("--half", type=int, choices=(1, 2), help="only the old development files (1) or the old validation files (2)")
    parser.add_argument("--rounds", type=int, default=3, help="the least rounds of each timing, of which the best counts")
    parser.add_argument("--core", type=int, default=4, help="the core to time on")
    parser.add_argument("--patience", type=float, default=600, help="how many seconds to wait for a quiet machine at a time")
    parser.add_argument("--newest", action="store_true", help="score both libzstds too")
    parser.add_argument("--curves", action="store_true", help="time the reference curves again")
    parser.add_argument("--decompress", action="store_true", help="time libzstd 1.5.7 decompressing two builds' frames, not compressing")
    parser.add_argument("--joint", action="store_true", help="the joint score too: size, compression time and decompression time")
    parser.add_argument("--reprice", metavar="FILE,...", help="print the joint score from the --json of earlier runs, each with other levels, timing nothing")
    parser.add_argument("--profile", metavar="KIND/NAME", help="profile a development file at --level")
    parser.add_argument("--level", type=int, default=3)
    parser.add_argument("--top", type=int, default=12)
    parser.add_argument("--profile-reps", type=int, default=10)
    parser.add_argument("--json", metavar="FILE", help="also write a development run's numbers, with each file's")
    parser.add_argument("--validation", metavar="WHY", help="score on validation, and log the look with this reason")
    parser.add_argument("--set", choices=("validation2", "validation3", "validation4", "validation5"), default="validation5", help="the set that --validation takes")
    parser.add_argument("--final", action="store_true", help="score on the sealed test set, once the code is frozen")
    args = parser.parse_args()
    if args.save:
        save_build(args.save)
        return
    if args.reprice:
        reprice(args.reprice)
        return
    if args.validation is not None and not args.validation.strip():
        sys.exit("--validation needs a reason")
    if (args.validation or args.final) and (args.kinds or args.half or args.profile or args.json or args.under):
        sys.exit("validation and the test set are only scored whole: no --kinds, --half, --profile, --json or --under")
    if not 1 <= len(args.builds) <= 2 or args.decompress and len(args.builds) != 2:
        sys.exit("name one build, or two to compare (--decompress needs two)")
    if args.joint and args.decompress:
        sys.exit("--joint times decompression itself: leave --decompress out")
    programs = [build_named(b) for b in args.builds]
    if len(programs) == 2 and programs[0].name == programs[1].name:
        programs[1].name += " (again)"
    levels = [int(l) for l in args.levels.split(",")] if args.levels else QUICK if args.quick else HIGH if args.high else LEVELS
    if min(levels) <= max(LEVELS) < max(levels):
        sys.exit("levels up to 15 and those above are scored apart: name only one sort")
    group = "test" if args.final else "validation" if args.validation else "development"
    secret = group == "validation"
    files = corpus_files(group, args.kinds.split(",") if args.kinds else None, args.half, args.set)
    if args.under:
        files = [f for f in files if f["size"] < args.under * 1e6]
    if args.profile:
        profile(args, programs[0], files)
        return

    start = time.perf_counter()

    def say(text):
        if sys.stderr.isatty():
            print(f"\r\033[K[{time.perf_counter() - start:4.0f} s] {text}", end="", file=sys.stderr, flush=True)

    now = datetime.datetime.now().isoformat(timespec="seconds")
    named = args.set if group == "validation" else group
    if group != "development":
        with open(LOG, "a") as f:
            f.write(f"{now} START {named} builds={','.join(f'{p.name}:{p.key}' for p in programs)} levels={min(levels)}-{max(levels)}"
                    f"({len(levels)}) decompress={args.decompress}{' joint=True' if args.joint else ''} why={(args.validation or 'the final run')!r}\n")
    print(f"{named}: {len(files)} files, {sum(f['size'] for f in files) / 1e6:.0f} MB; levels {', '.join(map(str, levels))}; "
          + "; ".join(f"{p.name} is {p.key}" for p in programs))
    results = (decompression if args.decompress else scores)(args, programs, files, levels, secret, say)
    say("")
    print(f"{time.perf_counter() - start:.0f} s")
    if group != "development":
        with open(LOG, "a") as f:
            def overall(name):
                if args.decompress:
                    return f"decompress={results['decompress']['all']['all']:.4f}"
                return f"{name}={results[name][NEW]['score']['all']['all']:.4f} ({results[name][OLD]['score']['all']['all']:.4f} against {OLD})"
            f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} DONE  {' '.join(dict.fromkeys(overall(p.name) for p in programs))}"
                    + (f" change={results['change']['score']['all']['all']:.4f}" if "change" in results else "")
                    + (joint_words(results["joint"], programs) if args.joint else "") + "\n")
    if args.json:
        with open(args.json, "w") as f:
            json.dump(results, f, indent=1)


if __name__ == "__main__":
    main()
