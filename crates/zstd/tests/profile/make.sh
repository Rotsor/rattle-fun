#!/bin/bash
# make.sh OUT [FOLDER]: remakes `../../compress/profile.txt`, the counts of what ran that guide O3's
# choice of registers and its order of blocks in `compress` and in `tests/loop`. Remake it when
# `encoder/src` has changed much: a function that has changed since finds only some of its counts again,
# which costs speed and nothing else.
#
# Rattle has no counting mode for one's own program, only a patch for the compiler
# (`rattle/tools/profile/README.md`). So this builds a patched copy of the compiler in FOLDER, which it
# keeps for the next time (2 GB, 2 minutes), and with it, unproved, `main.rt` on the encoder. That
# compresses eight development files (`corpus.py`), and three small ones in the exact mode: first the calls are counted, and then, with the hot
# ones inlined, the blocks. The hot blocks differ by level, and levels 1 to 4 share the code after the
# search with 5 to 22, so the blocks' counts are those of levels 1 to 4 for each function that they run; and the byte-exact
# mode's count only for the functions that no other level runs.
#
# `merge.py OLD NEW` then keeps the old counts of the functions that have not changed: always use it.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); top=$(cd "$here/../../../.." && pwd); zstd=$top/crates/zstd
out=$(realpath "$1"); work=$(mkdir -p "${2:-$(mktemp -d)}" && cd "${2:-$_}" && pwd)
tree=$top/rattle/rattle; library=$tree/library; compiler=$work/rattle/out/rattle
d=$top/corpus/development
files=("$d"/{x86/python3.11,database/sakila.sqlite,source/rattle-text.8m,json/gsoc-2018.json} \
    "$d"/{logs/nasa-http.log,csv/classic-rock.csv,numeric/heights.int16,markup/wikipedia.xml})
# The exact mode's searches have copies of their own for small tables (`FAR` in `lazy157.rt`).
small=("$d"/{x86/ls,prose/faust.de.txt,source/jquery.js})

if [ ! -x "$compiler" ]; then
    [ ! -e "$work/rattle" ] || { echo "$work/rattle has no compiler: delete it first"; exit 1; }
    mkdir "$work/rattle"
    tar -C "$tree" --exclude './bazel-*' --exclude './build/stage*' -c . | tar -C "$work/rattle" -x
    (cd "$work/rattle"; patch -s -p1 < tools/profile/counting.patch; mkdir -p out
        source bootstrap/steps.sh
        optimize "$tree/build/rattle" out -O3 --profile compiler/cli/rattle/profile.txt
        link "$tree/build/rattle" out rattle --image "$image") > "$work/notes" 2>&1
fi
mkdir -p "$work/base"
cp "$work/rattle/compiler/base/src/counts.rt" "$work/base/"
printf '#![targets("x86_64-linux")]\npub mod counts;\n' > "$work/base/lib.rt"

# program OUT [option..]: `main.rt` with the counting compiler
program() {
    "$compiler" build --unproved -O3 --whole-program --threads 8 \
        --library-crates core,os,access,global,alloc,heap,std "${@:2}" --crate-name loop --output "$1" \
        core="$library/core/src/lib.rt" os="$library/os/src/lib.rt,core" access="$library/access/src/lib.rt,core,os" \
        global="$library/global/src/lib.rt,core" alloc="$library/alloc/src/lib.rt,core,global" \
        heap="$library/heap/src/lib.rt,core,access,os" \
        std="$library/std/src/lib.rt,core,access,alloc,global,heap,os" \
        format="$zstd/format/src/lib.rt,core,std" encoder="$zstd/encoder/src/lib.rt,core,std,format" \
        base="$work/base/lib.rt,core,std" loop="$here/main.rt,core,std,encoder,base" > "$work/notes" 2>&1 \
        || { cat "$work/notes"; exit 1; }
    chmod +x "$1"
}
# count PROGRAM KIND NAME: the lines for the fast levels, and for the others
count() {
    "$1" "$2" 1,2,3,4 "$work/$3.fast" "${files[@]}" 2> "$work/sizes"
    "$1" "$2" 5,6,7,8,9,10,11,13,15,16,17,19,20,22 "$work/$3.slow" "${files[@]}" 2> "$work/sizes"
    "$1" "$2" 1x,3x,5x,7x,9x,1y,3y,5y,6y,9y,10y,11y,12y,13y,16y,18y,19y,22y,-3y "$work/$3.exact" "${files[@]}" "${small[@]}" 2> "$work/sizes"
}
program "$work/calling"
count "$work/calling" calls calls
awk '!seen[$0]++' "$work/calls.fast" "$work/calls.slow" "$work/calls.exact" > "$work/calls"
program "$work/running" --profile "$work/calls"
count "$work/running" functions functions
awk '!seen[$2]++' "$work/functions.fast" "$work/functions.slow" "$work/functions.exact" | cat "$work/calls" - | grep -v base::counts > "$out"
wc "$out"
