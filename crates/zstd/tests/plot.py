#!/usr/bin/env python3
"""Draws the results of `final.py` as the README's SVGs.

    python3 zstd/tests/plot.py [--results corpus/results/final.json] [--out zstd]

`final-score.svg` has each program's score by level, as `final.md` does, and `final-exact-time.svg` the time of `--exact=1.5.7` over libzstd 1.5.7's
at the same level, the geometric mean over a corpus's files.

`final-silesia.svg` and `final-canterbury.svg` have size against time. A point is a program at a level from 1 to 22 (ours has 15):
the sum of the files' compressed sizes over the sum of their sizes, and the sum of their times, each the least of
its runs. A line joins a program's levels in order. Files of 1 MB or more are timed as whole processes, smaller
ones in a warm process, as for the score. libzstd 1.6.0 is left out: its bytes are 1.5.7's, and its points lie on
1.5.7's. The levels below 1 are in the tables: with them, the axis of sizes would be twice as long.
"""

import argparse
import json
import math
import os
from html import escape

import tune

SURFACE, INK, MUTED, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
# in the order in which they are drawn: program, name, colour, width, marker, radius
SERIES = [
    ("1.5.7", "libzstd 1.5.7", "#00b894", 3, "circle", 5),
    ("exact", "Ours, --exact=1.5.7", "#f47230", 2, "diamond", 5),
    ("ours", "Ours", "#257de0", 2, "square", 4),
]
LEGEND = ["ours", "exact", "1.5.7"]
OURS_LABELS = {1, 3, 5, 7, 9, 10, 11, 13, 15}
OTHER_LABELS = {1, 2, 4, 5, 7, 9, 12, 13, 15, 16, 17, 18, 19, 22}
WIDTH, HEIGHT = 920, 600
LEFT, RIGHT, TOP, BOTTOM = 70, 30, 112, 56


def marker(kind, x, y, r, colour):
    ring = f'stroke="{SURFACE}" stroke-width="1.5"'
    if kind == "circle":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{colour}"/>'
    if kind == "square":
        return f'<rect x="{x - r:.1f}" y="{y - r:.1f}" width="{2 * r}" height="{2 * r}" fill="{colour}" {ring}/>'
    return f'<path d="M{x:.1f} {y - r - 1:.1f}l{r + 1} {r + 1}l{-r - 1} {r + 1}l{-r - 1} {-r - 1}z" fill="{colour}" {ring}/>'


def text(x, y, s, size=12, colour=MUTED, anchor="start", weight="normal", extra=""):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{colour}" text-anchor="{anchor}" '
            f'font-weight="{weight}" {extra}>{escape(s)}</text>')


def points(results, corpus):
    """For each program, its levels with their time in seconds and their size over the input's"""
    files = [f for f in results["files"] if f["kind"] == corpus]
    small = sum(f["size"] < tune.LARGE for f in files)
    total = sum(f["size"] for f in files)
    made = {}
    for program, *_ in SERIES:
        for level in range(1, 23):
            cells = [results["cells"].get(f"{program} {level} {f['key']}") for f in files]
            if all(cells):
                time = sum(min(c["warm" if f["size"] < tune.LARGE else "whole"]) for c, f in zip(cells, files))
                made.setdefault(program, []).append((level, time, 100 * sum(c["size"] for c in cells) / total))
    return made, len(files), total, small


def draw(results, corpus):
    made, count, total, small = points(results, corpus)
    everything = [p for line in made.values() for p in line]
    low, high = min(p[1] for p in everything) / 1.15, max(p[1] for p in everything) * 1.15
    least, most = min(p[2] for p in everything), max(p[2] for p in everything)
    step = 1 if most - least < 14 else 2
    bottom, top = math.floor(least - 0.4), math.ceil(most + 0.3)

    def at(time, size):
        x = LEFT + (WIDTH - LEFT - RIGHT) * math.log(time / low) / math.log(high / low)
        return x, HEIGHT - BOTTOM - (HEIGHT - TOP - BOTTOM) * (size - bottom) / (top - bottom)

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" '
           f'font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" role="img">',
           f'<title>Compressed size against compression time, {corpus.capitalize()}</title>',
           f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{SURFACE}"/>']
    how = f"the {small} under 1 MB in a warm process" if small else "each as a whole process"
    out.append(text(LEFT, 30, f"{corpus.capitalize()}: size against compression time, by level", 18, INK, weight="600"))
    out.append(text(LEFT, 51, f"{count} files, {total / 1e6:.1f} MB, {how}, one thread. "
                              "Lower and further left is better. Numbers are levels."))
    x = LEFT
    for program in LEGEND:
        _, name, colour, width, kind, r = next(s for s in SERIES if s[0] == program)
        out.append(f'<line x1="{x}" y1="78" x2="{x + 34}" y2="78" stroke="{colour}" stroke-width="{width}"/>')
        out.append(marker(kind, x + 17, 78, r, colour))
        out.append(text(x + 42, 82, name, 13, INK))
        x += 42 + 7.4 * len(name) + 30
    for size in range(bottom, top + 1, step):
        y = at(low, size)[1]
        out.append(f'<line x1="{LEFT}" y1="{y:.1f}" x2="{WIDTH - RIGHT}" y2="{y:.1f}" stroke="{GRID}"/>')
        out.append(text(LEFT - 8, y + 4, f"{size}%", anchor="end"))
    for power in range(-4, 5):
        for digit in (1, 2, 5):
            time = digit * 10 ** power
            if low <= time <= high:
                x = at(time, bottom)[0]
                y = HEIGHT - BOTTOM
                out.append(f'<line x1="{x:.1f}" y1="{y}" x2="{x:.1f}" y2="{y + 5}" stroke="{MUTED}"/>')
                out.append(text(x, y + 20, f"{time * 1000:g} ms" if time < 1 else f"{time:g} s", anchor="middle"))
    out.append(text((LEFT + WIDTH - RIGHT) / 2, HEIGHT - 12, "Time to compress all files, log scale", anchor="middle"))
    out.append(text(0, 0, "Compressed size, share of the input", anchor="middle",
                    extra=f'transform="translate(18 {(TOP + HEIGHT - BOTTOM) / 2:.0f}) rotate(-90)"'))
    for program, _, colour, width, kind, r in SERIES:
        line = [at(t, s) for _, t, s in made[program]]
        path = " ".join(f"{x:.1f},{y:.1f}" for x, y in line)
        out.append(f'<polyline points="{path}" fill="none" stroke="{colour}" stroke-width="{width}" '
                   f'stroke-linejoin="round"/>')
        out.extend(marker(kind, x, y, r, colour) for x, y in line)
    halo = f'stroke="{SURFACE}" stroke-width="3" paint-order="stroke"'
    taken = [at(t, s) for line in made.values() for _, t, s in line]

    def label(level, x, y, places, *style):
        """The number at the first of the places that is free of points and of other numbers, else nowhere"""
        for dx, dy in places:
            if all(abs(x + dx - a) > 13 or abs(y + dy - 4 - b) > 11 for a, b in taken):
                taken.append((x + dx, y + dy - 4))
                out.append(text(x + dx, y + dy, str(level), 12, *style, halo))
                return

    for level, time, size in made["ours"]:
        if level in OURS_LABELS:
            label(level, *at(time, size), [(-7, 18), (-14, 16), (0, -10), (6, -12)], INK, "middle", "600")
    for level, time, size in made["1.5.7"]:
        if level in OTHER_LABELS:
            right = max(time, next(p[1] for p in made["exact"] if p[0] == level))
            label(level, *at(right, size), [(8, -10), (14, -10), (4, 20), (-6, 20)], MUTED, "middle", "normal")
    return "\n".join(out + ["</svg>"]) + "\n"


def best(results, program, level, f):
    """The time that counts for the score: as a whole process, or warm if the file is small"""
    c = results["cells"][f"{program} {level} {f['key']}"]
    return min(c["warm" if f["size"] < tune.LARGE else "whole"]), c["size"]


def scores(results, corpus):
    """For each program, (level, score) as in `final.md`"""
    files = [f for f in results["files"] if f["kind"] == corpus]
    curves = {f["key"]: tune.Curve([best(results, "1.5.7", level, f) for level in tune.LEVELS]) for f in files}
    made = {}
    for program, *_ in SERIES:
        for level in tune.LEVELS:
            cells = [(best(results, program, level, f), curves[f["key"]]) for f in files]
            made.setdefault(program, []).append((level, tune.geomean(s / c.size_at(t) for (t, s), c in cells)))
    return made


def exact_times(results, corpus):
    """(level, time over libzstd's) of `--exact=1.5.7`"""
    files = [f for f in results["files"] if f["kind"] == corpus]
    return {"exact": [(level, tune.geomean(best(results, "exact", level, f)[0] / best(results, "1.5.7", level, f)[0] for f in files))
                      for level in range(1, 23)]}


def panels(title, subtitle, made, ticks, form, ends, one):
    """Two charts side by side, Silesia and Canterbury, of values by level on the same axis. `made`: {corpus: {program: [(level, value)]}};
    `ends`: the levels whose values are written; `one`: what the line at 1 is"""
    height, bottom, gap = 420, 48, 56
    width = (WIDTH - LEFT - RIGHT - gap) / 2
    shown = [p for p in LEGEND if p in made["silesia"]]
    top = 136 if len(shown) > 1 else 104
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}" '
           f'font-family="system-ui, -apple-system, Segoe UI, Helvetica, Arial, sans-serif" role="img">',
           f"<title>{escape(title)}</title>", f'<rect width="{WIDTH}" height="{height}" fill="{SURFACE}"/>',
           text(LEFT, 30, title, 18, INK, weight="600"), text(LEFT, 51, subtitle)]
    x = LEFT
    for program in shown if len(shown) > 1 else []:
        _, name, colour, thick, kind, r = next(s for s in SERIES if s[0] == program)
        out.append(f'<line x1="{x}" y1="78" x2="{x + 34}" y2="78" stroke="{colour}" stroke-width="{thick}"/>')
        out.append(marker(kind, x + 17, 78, r, colour))
        out.append(text(x + 42, 82, name, 13, INK))
        x += 42 + 7.4 * len(name) + 30
    halo = f'stroke="{SURFACE}" stroke-width="3" paint-order="stroke"'
    for k, corpus in enumerate(("silesia", "canterbury")):
        left = LEFT + k * (width + gap)
        levels = [level for level, _ in next(iter(made[corpus].values()))]

        def at(level, value):
            return (left + 14 + (width - 28) * (level - levels[0]) / (levels[-1] - levels[0]),
                    height - bottom - (height - top - bottom) * (value - ticks[0]) / (ticks[-1] - ticks[0]))

        out.append(text(left, top - 18, corpus.capitalize(), 14, INK, weight="600"))
        for tick in ticks:
            y = at(levels[0], tick)[1]
            is_one = abs(tick - 1) < 1e-9
            out.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + width:.1f}" y2="{y:.1f}" stroke="{MUTED if is_one else GRID}"/>')
            out.append(text(left - 8, y + 4, form(tick), anchor="end"))
        for level in levels:
            if level % 2 == levels[-1] % 2 or len(levels) < 16:
                out.append(text(at(level, 1)[0], height - bottom + 20, str(level), anchor="middle"))
        out.append(text(left + width / 2, height - 10, "Level", anchor="middle"))
        for program, _, colour, thick, kind, r in SERIES:
            line = [(level, value, *at(level, value)) for level, value in made[corpus].get(program, [])]
            path = " ".join(f"{x:.1f},{y:.1f}" for *_, x, y in line)
            out.append(f'<polyline points="{path}" fill="none" stroke="{colour}" stroke-width="{thick}" stroke-linejoin="round"/>')
            for level, value, x, y in line:
                mark = marker(kind, x, y, r - 1, colour)
                out.append(f"<g>{mark}<title>Level {level}: {value:.3f}</title></g>")
                if level in ends:
                    out.append(text(x, y + (20 if value < 1 else -12), form(value), 12, INK, "middle", "600", halo))
        out.append(text(left + width, at(levels[0], 1)[1] - 6, one, 11, MUTED, "end", extra=halo) if one else "")
    return "\n".join(out + ["</svg>"]) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--results", default=os.path.join(tune.CORPUS, "results", "final.json"))
    parser.add_argument("--out", default=os.path.dirname(tune.HERE))
    args = parser.parse_args()
    with open(args.results) as f:
        results = json.load(f)
    for corpus in sorted({f["kind"] for f in results["files"]}):
        path = os.path.join(args.out, f"final-{corpus}.svg")
        with open(path, "w") as f:
            f.write(draw(results, corpus))
        print(path)
    corpora = ("silesia", "canterbury")
    charts = {
        "final-score.svg": panels(
            "Size at equal time, by level", "Size over the best that libzstd 1.5.7's levels 1 to 15 give in the same time. Below 1 is better.",
            {c: scores(results, c) for c in corpora}, [0.98, 0.99, 1.0, 1.01, 1.02], lambda v: f"{v:.2f}", (), None),
        "final-exact-time.svg": panels(
            "--exact=1.5.7: time for libzstd's own bytes, by level", "Our time over libzstd 1.5.7's at the same level, for the same output. Below 1 is faster.",
            {c: exact_times(results, c) for c in corpora}, [0.6, 0.8, 1.0, 1.2], lambda v: f"{v:.2f}",
            (1, 16, 19, 22), "libzstd 1.5.7"),
    }
    for name, chart in charts.items():
        path = os.path.join(args.out, name)
        with open(path, "w") as f:
            f.write(chart)
        print(path)


if __name__ == "__main__":
    main()
