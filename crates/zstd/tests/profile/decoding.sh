#!/bin/bash
# decoding.sh OUT FOLDER: remakes `../../decompress/profile.txt`, as `make.sh` does the compressor's, with the patched compiler that
# `make.sh` has left in FOLDER. It decompresses eight development files, each compressed at levels 1, 7 and 15 with `//zstd/compress`,
# which has to be built. Remake the profile when `format/src` has changed much: a stale one costs speed and nothing else.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); top=$(cd "$here/../../../.." && pwd); zstd=$top/crates/zstd
out=$(realpath "$1"); folder=$(realpath "$2"); work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
library=$top/rattle/rattle/library; compiler=$folder/rattle/out/rattle
d=$top/corpus/development
for file in "$d"/{x86/python3.11,database/sakila.sqlite,source/rattle-text.8m,json/gsoc-2018.json} \
    "$d"/{logs/nasa-http.log,csv/classic-rock.csv,numeric/heights.int16,markup/wikipedia.xml}; do
    for level in 1 7 15; do "$top/crates/bazel-bin/zstd/compress/compress" -$level < "$file" > "$work/${file##*/}.$level"; done
done
mkdir "$work/base"
cp "$folder/rattle/compiler/base/src/counts.rt" "$work/base/"
printf '#![targets("x86_64-linux")]\npub mod counts;\n' > "$work/base/lib.rt"

# program OUT [option..]: `decoding.rt` with the counting compiler
program() {
    "$compiler" build --unproved -O3 --whole-program --threads 5 \
        --library-crates core,os,access,global,alloc,heap,std "${@:2}" --crate-name count --output "$1" \
        core="$library/core/src/lib.rt" os="$library/os/src/lib.rt,core" access="$library/access/src/lib.rt,core,os" \
        global="$library/global/src/lib.rt,core" alloc="$library/alloc/src/lib.rt,core,global" \
        heap="$library/heap/src/lib.rt,core,access,os" \
        std="$library/std/src/lib.rt,core,access,alloc,global,heap,os" \
        format="$zstd/format/src/lib.rt,core,std" \
        base="$work/base/lib.rt,core,std" count="$here/decoding.rt,core,std,format,base" > "$work/notes" 2>&1 \
        || { cat "$work/notes"; exit 1; }
    chmod +x "$1"
}
program "$work/calling"
"$work/calling" calls "$work/calls" "$work"/*.{1,7,15} 2> "$work/sizes"
program "$work/running" --profile "$work/calls"
"$work/running" functions "$work/functions" "$work"/*.{1,7,15} 2> "$work/sizes"
cat "$work/calls" "$work/functions" | grep -v base::counts > "$out"
wc "$out"
