#!/usr/bin/env python3
"""Whole processes, by kind of data: the time and size of builds over the first one's, on development's files (both halves).

    python3 zstd/tests/whole.py 5,7,9 prefetch-end round3-end             # files of 256 KB to 4 MB
    python3 zstd/tests/whole.py 9 OLD NEW --copies 3 --kinds logs,source  # fresh copies of each program
    python3 zstd/tests/whole.py 5 OLD NEW --each --min 1000000 --max 100000000
    python3 zstd/tests/whole.py 5,6,7,8,9 prefetch-end round3-end round3-covered --retest "WHY"   # once

`tune.py` times files under 1 MB in a warm process, whose tables have their memory already, and shows means over kinds. This shows what a
process pays for its memory too: page faults, whose mean difference is `faults`. It is how the 0.7 ms were found that phase 9 had added at
level 9 (`../TUNING.md`, phase 10). A build is a name in `corpus/builds/` or a path of a `compress`. `--lib` adds libzstd 1.5.7.
Nothing else may run meanwhile.

`--retest` measures limits 2 and 3 of the retest (`../TUNING.md`, the end; that one was on `validation3`) on `validation4`, all its files over 256 KB, and logs the look
in `validation.log`. Each build is three fresh copies, run alternately, with `tune.py`'s clock, which throws disturbed rounds away; a build's
time on a file is the geometric mean of its copies' best times. Means are over files, and over levels. Of single files it prints
only how many are over the limit of 1.6, and times these again with new copies, which decides."""
import argparse
import datetime
import glob
import json
import math
import os
import shutil
import subprocess
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

CORPUS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../../corpus")
ENVIRONMENT = {"GLIBC_TUNABLES": "glibc.cpu.x86_rep_stosb_threshold=1000000000"}  # see `tune.py`


def geomean(values):
    values = list(values)
    return math.exp(sum(map(math.log, values)) / len(values))


def run(command, path):
    """The seconds and the page faults of a process"""
    actions = [(os.POSIX_SPAWN_OPEN, 0, path, os.O_RDONLY, 0), (os.POSIX_SPAWN_OPEN, 1, os.devnull, os.O_WRONLY, 0)]
    start = time.perf_counter()
    pid = os.posix_spawn(command[0], command, ENVIRONMENT, file_actions=actions)
    _, status, used = os.wait4(pid, 0)
    seconds = time.perf_counter() - start
    if status:
        raise RuntimeError(f"{command} ended with status {status}")
    return seconds, used.ru_minflt


def retest(args):
    """See the top. The builds are the oldest one, the one in the tree, and the candidate."""
    import tune
    oldest, now, candidate = args.builds
    levels = [int(l) for l in args.levels.split(",")]
    files = [f for f in tune.corpus_files("validation", None, validation="validation4") if f["size"] > 256 << 10]
    programs = {b: os.path.join(CORPUS, "builds", b, "compress") for b in args.builds}

    def log(text):
        with open(tune.LOG, "a") as f:
            f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {text}\n")

    def measured(jobs, rounds):
        """{(build, file, level): seconds} for pairs of a file and a level"""
        out = {}
        with tempfile.TemporaryDirectory() as folder:
            copies = [(b, shutil.copy(path, os.path.join(folder, f"{i}.{j}"))) for j in range(3) for i, (b, path) in enumerate(programs.items())]
            with tune.Clock(args.core, 600) as clock:
                for f, level in jobs:
                    commands = [([path, f"-{level}"], f["path"]) for _, path in copies]
                    rows = [clock.round(commands, turn) for turn in range(rounds)]
                    best = [min(r[k][0] for r in rows) for k in range(len(copies))]
                    for b in programs:
                        out[b, f["sha256"], level] = geomean(t for t, (c, _) in zip(best, copies) if c == b)
            print(f"timing: {clock.runs} runs, {clock.thrown} rounds thrown away")
        return out

    log(f"START validation4, whole processes over 256 KB, builds={','.join(f'{b}:{tune.file_sha(p)[:16]}' for b, p in programs.items())} "
        f"levels={args.levels} why={args.retest!r}")
    def size(job):
        with open(job[1]["path"], "rb") as i:
            return len(subprocess.run([programs[job[0]], f"-{job[2]}"], stdin=i, stdout=subprocess.PIPE, check=True).stdout)
    jobs = [(b, f, l) for b in programs for f in files for l in levels]
    with ThreadPoolExecutor(6) as pool:
        sizes = {(b, f["sha256"], l): n for (b, f, l), n in zip(jobs, pool.map(size, jobs))}
    times = measured([(f, l) for l in levels for f in files], args.rounds)
    print(f"{len(files)} files over 256 KB of validation4; time / size")
    for new, old in ((candidate, now), (candidate, oldest), (now, oldest)):
        print(f"{new} over {old}")
        def ratio(table, some_files, some_levels):
            return geomean(table[new, f["sha256"], l] / table[old, f["sha256"], l] for f in some_files for l in some_levels)
        for l in levels:
            print(f"  level {l}: {ratio(times, files, [l]):.4f} / {ratio(sizes, files, [l]):.4f}")
        print(f"  all: {ratio(times, files, levels):.4f} / {ratio(sizes, files, levels):.4f}")
        for kind in sorted({f["kind"] for f in files}):
            some = [f for f in files if f["kind"] == kind]
            print(f"    {kind:10} {len(some)} files: {ratio(times, some, levels):.3f} / {ratio(sizes, some, levels):.4f}")
    def slow(table):
        return {k[1:]: table[k] / table[oldest, k[1], k[2]] for k in table if k[0] == candidate and k[2] in (5, 7, 9)}
    first = slow(times)
    over = {k: r for k, r in first.items() if r > 1.6}
    print(f"limit 3, {candidate} over {oldest} at 5, 7, 9: the largest is {max(first.values()):.3f}, {len(over)} of {len(first)} over 1.6")
    again = {}
    if over:
        times_again = measured([(f, l) for f in files for l in levels if (f["sha256"], l) in over], 2 * args.rounds)
        again = slow(times_again)
        by_sha = {f["sha256"]: f for f in files}
        for (sha, l), r in sorted(again.items(), key=lambda i: -i[1]):
            f = by_sha[sha]
            print(f"  again with new copies: {f['kind']}/{f['name']} at {l}: {over[sha, l]:.3f}, now {r:.3f}")
    still = sum(r > 1.6 for r in again.values())
    print(f"over 1.6 for good: {still}")
    names = {f["sha256"]: f"{f['kind']}/{f['name']}" for f in files}
    with open(os.path.join(CORPUS, "results", "retest.whole.json"), "w") as f:
        json.dump({"times": {f"{b} {names[s]} {l}": t for (b, s, l), t in times.items()},
                   "sizes": {f"{b} {names[s]} {l}": n for (b, s, l), n in sizes.items()},
                   "over 1.6, again": {f"{names[s]} {l}": r for (s, l), r in again.items()}}, f, indent=1)
    def every(table):
        return geomean(table[candidate, f["sha256"], l] / table[now, f["sha256"], l] for f in files for l in levels)
    log(f"DONE  {candidate} over {now}: time={every(times):.4f} size={every(sizes):.4f}; over {oldest}: the slowest file {max(first.values()):.3f}, "
        f"{still} over 1.6")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("levels")
    p.add_argument("builds", nargs="+")
    p.add_argument("--rounds", type=int, default=5)
    p.add_argument("--min", type=int, default=(256 << 10) + 1)
    p.add_argument("--max", type=int, default=4_000_000)
    p.add_argument("--kinds")
    p.add_argument("--copies", type=int, default=0)
    p.add_argument("--worst", type=int, default=5)
    p.add_argument("--each", action="store_true")
    p.add_argument("--lib", action="store_true")
    p.add_argument("--core", type=int, default=4)
    p.add_argument("--retest", metavar="WHY")
    args = p.parse_args()
    if args.retest:
        retest(args)
        return
    programs = []
    for name in args.builds:
        inside = os.path.join(CORPUS, "builds", name, "compress")
        programs.append((name, inside if os.path.exists(inside) else name, "-"))
    if args.lib:
        programs.append(("libzstd 1.5.7", os.path.join(CORPUS, "libzstd/1.5.7/zprocess"), ""))
    files = [f for half in ("development", "validation") for f in sorted(glob.glob(f"{CORPUS}/{half}/*/*"))
             if args.min <= os.path.getsize(f) <= args.max and (not args.kinds or f.split("/")[-2] in args.kinds.split(","))]
    kinds = defaultdict(list)
    for f in files:
        kinds[f.split("/")[-2]].append(f)
    everywhere = os.sched_getaffinity(0)
    with tempfile.TemporaryDirectory() as folder:
        if args.copies:
            copied = []
            for i in range(args.copies):
                for j, (name, path, dash) in enumerate(programs):
                    copied.append((f"{name} #{i + 1}", shutil.copy(path, f"{folder}/{j}.{i}"), dash))
            programs = copied
        n = len(programs)
        for level in args.levels.split(","):
            def size(job):
                _, path, dash = programs[job[0]]
                with open(job[1], "rb") as f:
                    return len(subprocess.run([path, dash + level], stdin=f, stdout=subprocess.PIPE, check=True).stdout)
            jobs = [(k, f) for k in range(n) for f in files]
            with ThreadPoolExecutor(len(everywhere)) as pool:
                sizes = dict(zip(jobs, pool.map(size, jobs)))
            os.sched_setaffinity(0, {args.core})
            best, faults = {}, {}
            for f in files:
                for i in range(args.rounds):
                    for k in ((i + j) % n for j in range(n)):
                        seconds, faults[k, f] = run([programs[k][1], programs[k][2] + level], f)
                        best[k, f] = min(best.get((k, f), math.inf), seconds)
            os.sched_setaffinity(0, everywhere)
            for k in range(1, n):
                took = {f: best[k, f] / best[0, f] for f in files}
                wrote = {f: sizes[k, f] / sizes[0, f] for f in files}
                more = sum(faults[k, f] - faults[0, f] for f in files) / len(files)
                print(f"level {level}, {programs[k][0]} over {programs[0][0]}, {len(files)} files: time {geomean(took.values()):.3f}, "
                      f"size {geomean(wrote.values()):.4f}, faults {more:+.0f}")
                if args.copies:
                    continue
                print("    time/size by kind: " + ", ".join(
                    f"{kind} {geomean(took[f] for f in v):.2f}/{geomean(wrote[f] for f in v):.3f}" for kind, v in sorted(kinds.items())))
                order = sorted(files, key=took.get, reverse=True)
                print("    slowest: " + ", ".join(f"{os.path.basename(f)} {took[f]:.2f}/{wrote[f]:.3f}" for f in order[:args.worst]))
                if args.each:
                    for f in order:
                        print(f"    {os.path.getsize(f):9} {f.split('/')[-2]:10} {os.path.basename(f):28} {took[f]:.3f} {wrote[f]:.4f}  "
                              f"{1e3 * best[0, f]:.2f} -> {1e3 * best[k, f]:.2f} ms")


if __name__ == "__main__":
    main()
