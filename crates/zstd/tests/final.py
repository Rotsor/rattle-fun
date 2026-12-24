#!/usr/bin/env python3
"""The final test: all settings of our `compress`, of its `--exact=1.5.7`, and of libzstd 1.5.7 and 1.6.0, over
whole corpora. Sizes, times of compression and decompression, checks of every frame, and the score of `../TUNING.md`.

Usage, from crates/, on an idle machine, after `python3 -I zstd/tests/corpus.py --final` (once, when the code is frozen):

    python3 zstd/tests/final.py                        # corpus/test; the build corpus/builds/frozen
    python3 zstd/tests/final.py --folder F --name N    # other files: F/CORPUS/FILE; results named N
    python3 zstd/tests/final.py --settings 1-9,fast    # some of the settings: numbers, ranges, `fast`
    python3 zstd/tests/final.py --tables corpus/results/final.json     # only the tables again, from a run's results

It writes `corpus/results/NAME.json` (each run's time, for every file) and `NAME.md` (the tables, which it also prints). It exits
with 1, and says so at the top of the tables, if a check of a frame failed.

THE SETTINGS. `ours`: levels 1 to 15, all it has. `exact` (`compress --exact=1.5.7`) and both libzstds: 1 to 22, and the negative
levels in FAST, which are `--fast=N` for ours. All single-threaded, one-shot: libzstd through `ZSTD_compress`
(`zprocess.c`), built from the releases with the same compiler and flags, by `tune.py`.

THE CHECKS, before anything is timed, side by side on several cores. Every frame must decode to its input with libzstd 1.5.7, and
ours with our own `decompress` too; and each frame of `exact` must be libzstd 1.5.7's, byte for byte.

THE TIMES are `tune.py`'s: pinned to one core, the programs of a setting run in turn, in an order that changes, each time the
least of several rounds (`rounds_for`: 7 below 0.1 s, down to 2 from 2 s), a round being thrown away if something else disturbed it.
- "Whole process": from standard input to /dev/null, with the program's start (about 0.25 ms) and the pages of its memory.
- "Warm": files under 1 MB are also compressed in one process that takes all of them in turn, several times
  (`loop`, `zloop.c`), since a start and fresh memory take longer there than the compression.
Decompression is timed as whole processes: libzstd 1.5.7 (`zdecode.c`) and our `decompress`, each on the frames of `ours`, of
libzstd 1.5.7 and of 1.6.0; for files under 1 MB also libzstd's warm. The frames of `exact` are libzstd 1.5.7's, so they aren't timed again.

THE SCORE is `../TUNING.md`'s: a program's size over the size that a libzstd's curve (its levels 1 to 15) has at the program's
time; below 1 is better than that libzstd. Files of 1 MB or more count with their whole process, smaller ones warm, as in
`tune.py`; other than there, the curve is timed in this same run, and only once. Means are over the files of a corpus, then over corpora.
"""

import argparse
import concurrent.futures
import datetime
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time

import tune

REFERENCE, NEWEST = "1.5.7", "1.6.0"
FAST = [1, 3, 5, 7, 10, 20]
PROGRAMS = ["ours", "exact", REFERENCE, NEWEST]
TITLES = {"ours": "Ours", "exact": "Ours, `--exact=1.5.7`", REFERENCE: "libzstd 1.5.7", NEWEST: "libzstd 1.6.0"}
SETTINGS = [-n for n in reversed(FAST)] + list(range(1, 23))
SCORED = range(1, 16)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def label(setting):
    return str(setting) if setting > 0 else f"--fast={-setting}"


def has(program, setting):
    return program != "ours" or 1 <= setting <= 15


class Programs:
    """The commands of all four, from copies of their own in a folder"""

    def __init__(self, build, folder):
        def copy(path, name):
            path = shutil.copy(path, os.path.join(folder, name))
            os.chmod(path, 0o555)
            return path
        for name in ("compress", "decompress", "loop"):
            if not os.path.exists(os.path.join(build, name)):
                sys.exit(f"no {name} in {build}")
        self.compress, self.decompress, self.loop = (copy(os.path.join(build, n), n) for n in ("compress", "decompress", "loop"))
        self.libzstd = {}
        for version in (REFERENCE, NEWEST):
            p = tune.libzstd(version)
            self.libzstd[version] = copy(p.whole, f"zprocess-{version}"), copy(p.loop, f"zloop-{version}")
        self.zdecode = copy(zdecode(), "zdecode")

    def whole(self, program, setting):
        if program in self.libzstd:
            return [self.libzstd[program][0], str(setting)]
        return [self.compress, label(setting) if setting < 0 else f"-{setting}"] + (["--exact=" + REFERENCE] if program == "exact" else [])

    def warm(self, program, setting, paths):
        if program in self.libzstd:
            command = [self.libzstd[program][1], str(setting)]
        else:
            command = [self.loop, f"{setting}y" if program == "exact" else str(setting)]
        return command + [str(tune.passes_at(setting)), *paths]


def zdecode():
    """libzstd's decoder as a process, built once as `tune.libzstd` builds the compressors"""
    folder = os.path.join(tune.CORPUS, "libzstd", REFERENCE)
    exe = os.path.join(folder, "zdecode")
    if not os.path.exists(exe):
        source = os.path.join(folder, "source")
        code = [os.path.join(source, d, n) for d in ("common", "decompress")
                for n in sorted(os.listdir(os.path.join(source, d))) if n.endswith((".c", ".S"))]
        subprocess.run(["cc", *tune.FLAGS, "-I", source, "-I", os.path.join(source, "common"), "-o", exe,
                        os.path.join(tune.HERE, "zdecode.c"), *code, "-lpthread"], check=True)
    return exe


def files_in(folder):
    """The files of FOLDER/CORPUS/, each corpus by size"""
    files = []
    for corpus in sorted(os.listdir(folder)):
        inside = os.path.join(folder, corpus)
        if os.path.isdir(inside):
            for name in sorted(os.listdir(inside)):
                path = os.path.join(inside, name)
                if os.path.isfile(path) and os.path.getsize(path):
                    with open(path, "rb") as f:
                        data = f.read()
                    files.append({"kind": corpus, "name": name, "path": path, "size": len(data), "sha256": sha(data), "key": f"{corpus}/{name}"})
    if not files:
        sys.exit(f"no files in {folder}/CORPUS/")
    return files


# ---- the checks

def frames(programs, f, setting, folder):
    """Writes the frames of a file at a setting to the folder, checks them, and returns their sizes and the failures"""
    with open(f["path"], "rb") as i:
        data = i.read()
    made, failures, out = {}, [], {}
    for p in PROGRAMS:
        if not has(p, setting):
            continue
        what = f"{TITLES[p]} at {label(setting)} on {f['key']}"
        run = subprocess.run(programs.whole(p, setting), input=data, capture_output=True)
        if run.returncode != 0:
            failures.append(f"{what}: ended with status {run.returncode}")
            continue
        made[p] = run.stdout
        out[p] = {"size": len(run.stdout), "sha256": sha(run.stdout)}
        if run.stderr:
            failures.append(f"{what}: said {run.stderr.decode(errors='replace').strip()!r}")
        path = os.path.join(folder, f"{p}.{f['sha256']}")
        with open(path, "wb") as o:
            o.write(run.stdout)
        for name, decoder in [("libzstd", programs.zdecode)] + ([("our decompress", programs.decompress)] if p in ("ours", "exact") else []):
            with open(path, "rb") as i:
                back = subprocess.run([decoder], stdin=i, capture_output=True)
            if back.returncode != 0 or back.stdout != data:
                failures.append(f"{what}: {name} doesn't decode the frame to the input")
    if made.get("exact") != made.get(REFERENCE):
        failures.append(f"{TITLES['exact']} at {label(setting)} on {f['key']}: NOT libzstd {REFERENCE}'s bytes")
    return out, failures


# ---- the times

def rounds_for(seconds):
    return 7 if seconds < 0.1 else 5 if seconds < 0.5 else 3 if seconds < 2 else 2


def alternate(clock, jobs, scale):
    """Each job's times, as lists of what `Clock.once` gives, over as many rounds as its length allows"""
    rows = [clock.round(jobs, 0)]
    wanted = max(2, round(scale * rounds_for(max(sum(times) for times in rows[0]))))
    while len(rows) < wanted:
        rows.append(clock.round(jobs, len(rows)))
    return [[row[i] for row in rows] for i in range(len(jobs))]


def run(args, results, save):
    say = lambda text: print(f"[{time.perf_counter() - start:5.0f} s] {text}", file=sys.stderr, flush=True)
    start = time.perf_counter()
    files, settings, cells = results["files"], results["settings"], results["cells"]
    small = [f for f in files if f["size"] < tune.LARGE]
    phases = results["seconds"] = {"checks": 0.0, "decompression": 0.0, "compression": 0.0}

    def cell(program, setting, f):
        return cells.setdefault(f"{program} {setting} {f['key']}", {})

    with tempfile.TemporaryDirectory(prefix="zstd-final-") as folder:
        programs = Programs(args.build, folder)
        # one setting at a time, so that the frames on the disk stay few: make and check them, then time decoding them
        for setting in settings:
            t = time.perf_counter()
            held = os.path.join(folder, "frames")
            os.makedirs(held)
            # the large files first, and fewer side by side at the highest levels, which take up to a GB each
            order = sorted(files, key=lambda f: -f["size"])
            with concurrent.futures.ThreadPoolExecutor(args.workers if setting < 20 else max(1, args.workers // 2)) as pool:
                for f, (out, failures) in zip(order, pool.map(lambda f: frames(programs, f, setting, held), order)):
                    for p, v in out.items():
                        cell(p, setting, f).update(v)
                    for text in failures:
                        print("FAILURE:", text, file=sys.stderr, flush=True)
                    results["failures"] += failures
            phases["checks"] += time.perf_counter() - t
            t = time.perf_counter()
            timed = [p for p in ("ours", REFERENCE, NEWEST) if has(p, setting)]
            with tune.Clock(args.core, args.patience) as clock:
                for f in files:
                    paths = [(p, os.path.join(held, f"{p}.{f['sha256']}")) for p in timed]
                    paths = [(p, path) for p, path in paths if os.path.exists(path)]
                    jobs = [([decoder], path) for _, path in paths for decoder in (programs.zdecode, programs.decompress)]
                    rows = alternate(clock, jobs, args.rounds)
                    for i, (p, _) in enumerate(paths):
                        cell(p, setting, f)["decode-libzstd"] = [r[0] for r in rows[2 * i]]
                        cell(p, setting, f)["decode-ours"] = [r[0] for r in rows[2 * i + 1]]
                if small and not results["failures"]:
                    jobs = [([programs.libzstd[REFERENCE][1], "d", "6", *(os.path.join(held, f"{p}.{f['sha256']}") for f in small)], None) for p in timed]
                    for p, times in zip(timed, alternate(clock, jobs, args.rounds)):
                        for k, f in enumerate(small):
                            cell(p, setting, f)["decode-libzstd-warm"] = [r[k] for r in times]
            shutil.rmtree(held)
            phases["decompression"] += time.perf_counter() - t
            say(f"{label(setting)}: checked, and decompression timed; {len(results['failures'])} failures")
        save()
        t = time.perf_counter()
        with tune.Clock(args.core, args.patience) as clock:
            for setting in settings:
                timed = [p for p in PROGRAMS if has(p, setting)]
                for f in files:
                    for p, times in zip(timed, alternate(clock, [(programs.whole(p, setting), f["path"]) for p in timed], args.rounds)):
                        cell(p, setting, f)["whole"] = [r[0] for r in times]
                if small:
                    paths = [f["path"] for f in small]
                    for p, times in zip(timed, alternate(clock, [(programs.warm(p, setting, paths), None) for p in timed], args.rounds)):
                        for k, f in enumerate(small):
                            cell(p, setting, f)["warm"] = [r[k] for r in times]
                say(f"{label(setting)}: compression timed")
                save()
            results["clock"] = {"runs": clock.runs, "rounds thrown away": clock.thrown, "seconds of waiting": clock.waited}
        phases["compression"] = time.perf_counter() - t
    results["seconds"]["all"] = time.perf_counter() - start
    save()


# ---- the tables

def tables(results):
    files, settings, cells = results["files"], results["settings"], results["cells"]
    corpora = sorted({f["kind"] for f in files})
    out = []
    say = out.append

    def get(program, setting, f, what):
        v = cells.get(f"{program} {setting} {f['key']}", {}).get(what)
        return min(v) if isinstance(v, list) else v

    def table(head, rows):
        # a cell may hold several, with a bar between them
        line = "| " + " | ".join(head) + " |"
        say(line)
        say("|" + "---|" * (line.count("|") - 1))
        for row in rows:
            say("| " + " | ".join(row) + " |")
        say("")

    def speed(program, setting, some, what):
        times = [get(program, setting, f, what) for f in some]
        return f"{sum(f['size'] for f in some) / sum(times) / 1e6:.4g}" if all(times) else "–"

    def over(program, setting, some, what):
        """The geometric mean over files of a program's time over libzstd 1.5.7's at the setting"""
        pairs = [(get(program, setting, f, what), get(REFERENCE, setting, f, what)) for f in some]
        return f"{tune.geomean(a / b for a, b in pairs):.3f}" if all(a and b for a, b in pairs) else "–"

    def ratio(program, setting, some):
        n = [get(program, setting, f, "size") for f in some]
        return f"{sum(f['size'] for f in some) / sum(n):.3f}" if all(n) else "–"

    if results["failures"]:
        say(f"**{len(results['failures'])} CHECKS FAILED**, so these numbers mean nothing yet:\n")
        out.extend(f"- {text}" for text in results["failures"][:50])
        say("")
    else:
        n = sum("size" in c for c in cells.values())
        say(f"All {n} frames decode to their inputs with libzstd {REFERENCE}, those of ours with our `decompress` too, and every frame of "
            f"`--exact={REFERENCE}` is libzstd {REFERENCE}'s byte for byte.\n")
    same = [(get(REFERENCE, s, f, "sha256"), get(NEWEST, s, f, "sha256")) for s in settings for f in files]
    say(f"libzstd {NEWEST} writes {REFERENCE}'s bytes for {sum(a == b for a, b in same)} of {len(same)} pairs of a file and a setting.\n")

    for corpus in corpora:
        some = [f for f in files if f["kind"] == corpus]
        small = [f for f in some if f["size"] < tune.LARGE]
        say(f"### {corpus}: {len(some)} files, {sum(f['size'] for f in some) / 1e6:.1f} MB\n")
        say("Ratio: all the corpus's bytes over all the compressed ones. MB/s: all its bytes over the sum of the files' times, each the least of several "
            "whole processes, one thread." + (" Starting the processes is a good part of the time here: the next table is without it." if small else "") + "\n")
        table(["Level"] + [f"{TITLES[p]}: ratio | MB/s" for p in PROGRAMS],
              [[label(s)] + [f"{ratio(p, s, some)} | {speed(p, s, some, 'whole')}" for p in PROGRAMS] for s in settings])
        if small:
            say(f"The {len(small)} files under 1 MB, {sum(f['size'] for f in small) / 1e6:.2f} MB, compressed one after the other in a warm process: MB/s as above, and time over "
                f"libzstd {REFERENCE}'s at the same level, the geometric mean over the files.\n")
            table(["Level"] + [f"{TITLES[p]}: MB/s | time" for p in PROGRAMS if p != REFERENCE] + [f"{TITLES[REFERENCE]}: MB/s"],
                  [[label(s)] + [f"{speed(p, s, small, 'warm')} | {over(p, s, small, 'warm')}" for p in PROGRAMS if p != REFERENCE]
                   + [speed(REFERENCE, s, small, "warm")] for s in settings])
        say(f"Geometric means over the files, each counting alike: ratio, and time over libzstd {REFERENCE}'s at the same level (whole processes).\n")

        def mean_ratio(p, s):
            n = [get(p, s, f, "size") for f in some]
            return f"{tune.geomean(f['size'] / k for f, k in zip(some, n)):.3f}" if all(n) else "–"
        table(["Level"] + [f"{TITLES[p]}: ratio | time" for p in PROGRAMS if p != REFERENCE] + [f"{TITLES[REFERENCE]}: ratio"],
              [[label(s)] + [f"{mean_ratio(p, s)} | {over(p, s, some, 'whole')}" for p in PROGRAMS if p != REFERENCE]
               + [mean_ratio(REFERENCE, s)] for s in settings])
        say(f"Decompression in MB/s of output, as the first table's, of the frames of ours, libzstd {REFERENCE} (`--exact`'s are the same) and {NEWEST}: by libzstd {REFERENCE} and by our "
            "`decompress`, whole processes" + (f"; and by libzstd warm, the {len(small)} files under 1 MB" if small else "") + ".\n")
        made = ["ours", REFERENCE, NEWEST]
        by = [("decode-libzstd", "by libzstd", some), ("decode-ours", "by ours", some)] + ([("decode-libzstd-warm", "by libzstd, warm", small)] if small else [])
        table(["Level"] + [f"{'Ours' if p == 'ours' else p} {how}" for _, how, _ in by for p in made],
              [[label(s)] + [speed(p, s, part, what) for what, _, part in by for p in made] for s in settings])

    levels = [s for s in settings if s in SCORED]
    if set(levels) == set(SCORED):
        def point(p, s, f):
            t = get(p, s, f, "whole" if f["size"] >= tune.LARGE else "warm")
            n = get(p, s, f, "size")
            return (t, n) if t and n else None
        for against in (REFERENCE, NEWEST):
            curve = {f["key"]: tune.Curve([point(against, l, f) for l in levels]) for f in files}
            say(f"### The score over libzstd {against}'s curve\n")
            say("The size over that of the curve at the same time (its levels 1 to 15), geometric means over a corpus's files; below 1 is better. The mean of corpora is over them alike. "
                f"Files of 1 MB or more as whole processes, smaller ones warm. A libzstd's levels aren't all on its own curve, so {against}'s own score is over 1.\n")

            def value(p, some_levels, corpus):
                v = []
                for f in files:
                    if f["kind"] == corpus:
                        for l in some_levels:
                            q = point(p, l, f)
                            if q is None:
                                return math.nan
                            v.append(q[1] / curve[f["key"]].size_at(q[0]))
                return tune.geomean(v)

            def row(name, some_levels):
                line = [name]
                for p in PROGRAMS:
                    each = [value(p, some_levels, c) for c in corpora]
                    line.append(" | ".join(f"{v:.3f}" for v in each + ([tune.geomean(each)] if len(corpora) > 1 else [])))
                return line
            table(["Level"] + [f"{TITLES[p]}: " + " | ".join(corpora + (["mean"] if len(corpora) > 1 else [])) for p in PROGRAMS],
                  [row(str(l), [l]) for l in levels] + [row("all 15", levels)])
    return "\n".join(out)


def settings_of(text):
    out = []
    for part in text.split(","):
        if part == "fast":
            out += [-n for n in reversed(FAST)]
        elif "-" in part[1:]:
            a, b = part.split("-")
            out += range(int(a), int(b) + 1)
        else:
            out.append(int(part))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--folder", default=os.path.join(tune.CORPUS, "test"), help="has a folder of files for each corpus")
    parser.add_argument("--build", default=os.path.join(tune.BUILDS, "frozen"), help="a folder with compress, decompress and loop")
    parser.add_argument("--name", default="final", help="of the results in corpus/results")
    parser.add_argument("--settings", type=settings_of, default=SETTINGS)
    parser.add_argument("--rounds", type=float, default=1, help="scales the number of rounds")
    parser.add_argument("--workers", type=int, default=6, help="checks side by side")
    parser.add_argument("--core", type=int, default=4)
    parser.add_argument("--patience", type=float, default=600)
    parser.add_argument("--tables", metavar="JSON", help="only print the tables of these results")
    args = parser.parse_args()
    if args.tables:
        with open(args.tables) as f:
            print(tables(json.load(f)))
        return
    if not os.path.isdir(args.folder):
        sys.exit(f"no {args.folder}; the sealed set comes with `corpus.py --final`, once the code is frozen (see TUNING.md)")
    sealed = os.path.realpath(args.folder) == os.path.realpath(os.path.join(tune.CORPUS, "test"))
    path = os.path.join(tune.CORPUS, "results", args.name + ".json")
    if os.path.exists(path):
        sys.exit(f"{path} is there already: another --name, or move it")
    results = {"started": datetime.datetime.now().isoformat(timespec="seconds"), "settings": args.settings, "files": files_in(args.folder),
               "build": {n: tune.file_sha(os.path.join(args.build, n)) for n in ("compress", "decompress", "loop")},
               "libzstd": {v: tune.LIBZSTD[v] for v in (REFERENCE, NEWEST)}, "failures": [], "cells": {}}

    def save():
        with open(path + ".part", "w") as f:
            json.dump(results, f, indent=0)
        os.replace(path + ".part", path)

    def log(text):
        if sealed:
            with open(tune.LOG, "a") as f:
                f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {text}\n")
    log(f"START test, final.py, compress={results['build']['compress'][:16]} settings={len(args.settings)}")
    run(args, results, save)
    text = tables(results)
    with open(path[:-5] + ".md", "w") as f:
        f.write(text + "\n")
    print(text)
    seconds = results["seconds"]
    print(f"{seconds['all']:.0f} s: checks {seconds['checks']:.0f}, decompression {seconds['decompression']:.0f}, compression {seconds['compression']:.0f}", file=sys.stderr)
    log(f"DONE  {len(results['failures'])} failures; {os.path.relpath(path, os.path.dirname(tune.CRATES))}")
    if results["failures"]:
        sys.exit(f"{len(results['failures'])} CHECKS FAILED")


if __name__ == "__main__":
    main()
