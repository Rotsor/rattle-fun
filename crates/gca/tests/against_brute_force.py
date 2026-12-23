#!/usr/bin/env python3
"""Compares `gcas` with a brute-force GCA on random DAGs, then on large ones, and times it.

Run from crates/, after `../bin/bazel build //gca/batch`."""
import random, subprocess, time
from array import array

BINARY = "bazel-bin/gca/batch/batch"
NONE = 0xFFFFFFFF


def run(data):
    out = array("I")
    out.frombytes(subprocess.run([BINARY], input=data.tobytes(), stdout=subprocess.PIPE, check=True).stdout)
    return out


def encode(graph, x, ys):
    starts, parents = array("I", [0]), array("I")
    for ps in graph:
        parents.extend(ps)
        starts.append(len(parents))
    return array("I", [len(starts), len(parents), len(ys), x, 1]) + starts + parents + array("I", ys)


def brute(anc, x, y):
    """The common ancestors that are no proper ancestor of another, straight from the definition."""
    common = anc[x] & anc[y]
    return {c for c in common if not any(c in anc[d] for d in common if d != c)}


def correctness(rounds=4000):
    rng = random.Random(1)
    data, expected, several, none = array("I"), [], 0, 0
    for _ in range(rounds):
        n, window = rng.randint(1, 25), rng.choice([2, 4, 25])
        graph = [rng.sample(range(max(0, r - window), r), min(r, rng.choice([0, 1, 1, 1, 2, 2, 3]), window))
                 for r in range(n)]
        anc = []
        for r, ps in enumerate(graph):
            anc.append({r}.union(*(anc[p] for p in ps)))
        x, ys = rng.randrange(n), [rng.randrange(n) for _ in range(rng.randint(0, 30))]
        data += encode(graph, x, ys)
        for y in ys:
            heads = brute(anc, x, y)
            several += len(heads) > 1
            none += not heads
            expected.append(max(heads, default=NONE))
    assert list(run(data)) == expected
    print(f"{len(expected)} pairs in {rounds} graphs agree ({several} with several GCAs, {none} with none)")


def large(rounds=60):
    """Graphs of several windows, so that the window has to grow. Ancestors are bit masks here."""
    rng = random.Random(4)
    data, expected, fits = array("I"), [], 0
    for _ in range(rounds):
        n = rng.randint(2000, 12000)
        old, merges, roots = rng.choice([0, 0.001, 0.05]), rng.choice([0, 0.1, 0.5]), rng.choice([0, 0.001])
        width = rng.choice([2, 5, 60])
        graph, anc = [], []
        for r in range(n):
            def parent():
                return rng.randrange(r) if rng.random() < old else r - 1 - rng.randrange(min(r, width))
            ps = [] if r == 0 or rng.random() < roots else [parent()] + ([parent()] if rng.random() < merges else [])
            graph.append(ps)
            mask = 1 << r
            for p in ps:
                mask |= anc[p]
            anc.append(mask)
        near = rng.choice([10, 1500, n])
        x, ys = n - 1 - rng.randrange(near), [n - 1 - rng.randrange(near) for _ in range(rng.choice([1, 3, 100]))]
        data += encode(graph, x, ys)
        best = [(anc[x] & anc[y]).bit_length() - 1 for y in ys]
        fits += min(best) >= max([x] + ys) + 1 - 1024
        expected += [NONE if b < 0 else b for b in best]
    assert list(run(data)) == expected
    print(f"{len(expected)} pairs in {rounds} large graphs agree (the first window is enough for {fits} graphs)")


def speed(n=5_000_000):
    """A trunk where each revision has a parent among the 50 before it, and 1000 recent `ys`; then with one
    of them on the first revision only, so that the window has to grow to the whole history."""
    rng = random.Random(2)
    graph = [[]] + [[r - 1 - int(rng.random() * min(r, 50))] +
             ([r - 1 - int(rng.random() * min(r, 50))] if rng.random() < 0.3 else []) for r in range(1, n)]
    graph.append([0])
    recent = [n - 1 - rng.randrange(1000) for _ in range(1000)]
    for name, ys, rounds in (("recent", recent, 20001), ("one with GCA 0", recent + [n], 11)):
        case = encode(graph, n - 1, ys)
        times = []
        for k in (1, rounds):
            case[4] = k
            times.append(min(timed(case) for _ in range(3)))
        print(f"{n} revisions, {len(ys)} queries, {name}: {(times[1] - times[0]) / (rounds - 1) * 1e6:.0f} µs a call")


def timed(case):
    t = time.time()
    run(case)
    return time.time() - t


correctness()
large()
speed()
