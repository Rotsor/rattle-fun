#!/usr/bin/env python3
"""merge.py OLD NEW: NEW, a profile that `make.sh` made, but with OLD's counts for each function that hasn't changed.

A function's line is `f`, its name's hash, its body's hash and its counts. New counts of the same function, by runs of
other levels, order its blocks a little differently: 1 to 3% of time either way, for searches that nobody touched. So
merge the new profile with the last one before it replaces `compress/profile.txt`:

    make.sh new.txt && python3 merge.py ../../compress/profile.txt new.txt > merged.txt
"""
import sys


def main():
    lines = [open(path).read().splitlines() for path in sys.argv[1:3]]
    old = {tuple(line.split()[:3]): line for line in lines[0] if line.startswith("f ")}
    kept = 0
    for line in lines[1]:
        key = tuple(line.split()[:3])
        kept += key in old
        print(old.get(key, line))
    print(f"{kept} of {sum(line.startswith('f ') for line in lines[1])} functions with their old counts", file=sys.stderr)


main()
