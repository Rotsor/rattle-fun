# zstd in Rattle

A re-implementation of Zstandard (RFC 8878), modelled on `rattle/rattle/examples/zlib`: the format
is defined by a slow reference decoder, and later stages prove a decompressor and a compressor
against it.
Speed and size beside libzstd: [the final test](#results-the-final-test).

| Stage | State |
|---|---|
| 1. Reference decoder `format`, tested against libzstd | Done |
| 2. AnTT twins of `format` and the proof that it equals them; a verified `decompress` program | Done: `bazel build //zstd/format` proves every function, and `bazel build //zstd/decompress` proves the program's guarantee |
| 3. A verified compressor: `decode (compress data) ≡ some data` | Done: `bazel build //zstd/encoder` proves it of `encoder::compress`, with compressed blocks, and `bazel build //zstd/compress` proves the program's guarantee |
| 4. Faster decoder and compressor under the same contracts | Done: the proved `decompress` is about twice as fast, and `compress` writes 23% of text where it wrote 38%; no contract changed |
| 5. Huffman-coded literals in the compressor, under the same contract | Done: 2.7% less output on text and 6.9% less on a binary, which is now below libzstd's level 3; no contract changed |
| 6. Measure, and cut the compressor's cost outside the match search, with the same output | Done: outside the search, `compress` takes 34% less time on text and 38% less on a binary (the target was half), and writes the same bytes; 78 → 92 MB/s on text, 65 → 75 MB/s on the binary; `tests/bench.py` measures |
| 7. Repeat offsets in the proofs | Done: the specs follow the three recent offsets, from block to block; a match at one of them is written as Repeated_Offset1–3, and the search tries one first at each position; 2.1% less output on a binary and 0.2% on text, about as fast; `compress`'s contract is the same |
| 8. Levels: libzstd's fast and double-fast searches, proved | Done: levels 1–4 are libzstd 1.4.8's fast and double-fast searches, ported tie-break for tie-break and proved, and give libzstd's very sequences on the text and the binary; 5–9 our hash chains. Ratio within 0.04% of libzstd's at levels 1–4; as processes, 1.18–1.20× libzstd's time on the text and 1.22–1.23× on the binary at levels 1 and 3 (too favourable by 4–7%, see [the correction](#a-correction-to-the-speeds-of-stages-6-to-11)). Proved writers replace the read-backs; no contract changed |
| 9. Closing the gap at levels 1–4, with the same output | Done: as processes, 1.16–1.17× libzstd's time on the text at level 1 and 1.13–1.14× at level 3, 1.18–1.19× on the binary at level 1 and 1.19–1.21× at level 3 (the 1.09, 1.10–1.12 and 1.13–1.14× written here before were [too favourable](#a-correction-to-the-speeds-of-stages-6-to-11)); the same bytes at every level; no contract changed |
| 10. Levels 5 to 15: libzstd's lazy searches, proved | Done: greedy, lazy and lazy2 on hash chains and btlazy2 on binary trees, ported tie-break for tie-break and proved; libzstd's very sequences wherever its strategy is one of these; ratio within 0.07 points of libzstd's on the text and the binary; as processes, 1.05–1.11× libzstd's time on the text at levels 5–12 and 1.01–1.11× on the binary, and about the same time at 13–15 (figures corrected, they were up to 3% too favourable); levels 1–4 write the same bytes; no contract changed |
| 11. A byte-exact mode: libzstd 1.4.8's `ZSTD_compress` output, decoding proved, exactness tested | Done: `compress --exact` (now `--exact=1.4.8`) and `encoder::compress_exact`, at every level whose search is ported (to 15; to 12 for up to 256 KB, to 10 for up to 16 KB); no known mismatch; 1.6–2.0× libzstd's time at levels 1 and 3, less above (corrected from 1.5–1.8×), until phase 5; no contract changed |
| Phase 1 of [TUNING.md](TUNING.md): the same output in less time | Done: at the same level, over all kinds of development files, 1.33 → 1.10 times libzstd's time at level 1, 1.31 → 1.11 at level 3, 1.18 → 1.08 at level 5 and 1.12 → 1.06 at level 7; every output byte is the same, and `encoder`'s public contracts are word for word what they were |
| Phase 2 of [TUNING.md](TUNING.md): other output, for a better speed/size curve | Done: the score, our size over that of libzstd 1.4.8's curve at our time, fell from 1.012 to 1.004 on development files and from 1.017 to 1.003 on validation. Levels 11–15 are a search of our own, levels 5–7 have other parameters for inputs over 256 KB, 5–10 are faster, 1–4 are as before. `--exact` and all public contracts are unchanged |
| Phase 3 of [TUNING.md](TUNING.md): levels 1 to 4 in less time | Done: 1.09 → 1.04 times libzstd's time at level 1, 1.11 → 1.05 at level 3 and 1.05 → 1.00 at level 4 on development files, 1.11 → 1.06, 1.12 → 1.06 and 1.05 → 1.01 on validation; every output byte is the same, and so are the public contracts. TUNING.md accounts for what was left |
| Phase 4 of [TUNING.md](TUNING.md): levels 1 to 4, by proving run-time work away | Done: 1.04 → 0.90 times libzstd's time at level 1, 1.05 → 0.89 at level 3 on development files, 1.08 → 0.93 and 1.07 → 0.94 on validation. The first step leaves every output byte the same; the second makes the output of levels 1–4 0.04–0.07% larger. `--exact` and all public contracts are unchanged |
| Phase 5 of [TUNING.md](TUNING.md): `--exact` without decoding what it wrote | Done: 1.95 → 0.98 times libzstd's time at level 1, 1.62 → 0.98 at level 3, 0.98–1.02 at every level to 15 (development files of 1 MB and more, whole processes), with the same bytes. `exact`'s guarantee follows from proofs about its writers. No public contract changed |
| Phase 6 of [TUNING.md](TUNING.md): [libzstd 1.5.7](#phase-6-libzstd-157), levels 1 to 4 | Done: `--exact` names its version, `--exact=1.4.8` or `--exact=1.5.7` (then levels 0–4; now all, [below](#levels-16-to-22-and-below-0)). Without it, the score over 1.5.7's curve at levels 1 to 4 went from 1.006, 1.007, 1.011, 1.017 to 0.996, 0.996, 0.995, 0.998 on development files, and from 1.008, 1.014, 1.020, 1.028 to 1.004, 1.007, 1.008, 1.011 on validation. The description of `compress` changed for the option only |
| Phase 7 of [TUNING.md](TUNING.md): [levels 5 to 15 on rows](#phase-7-levels-5-to-15-on-rows) | Done: the score over libzstd 1.5.7's curve at levels 5 to 15 went from 0.998 to 0.992 on development files (at most 0.999 at each level) and on validation (at most 1.009), where 1.5.7's own levels have 1.007 and 1.013. Levels 1 to 4 and `--exact` write the same bytes |
| Phase 9 of [TUNING.md](TUNING.md): [the hash's key by what a literal costs](#phase-9-the-key-by-the-price-of-a-literal), levels 1 to 9 | Done: the score over libzstd 1.5.7's curve went from 0.996 to 0.993 on all development files and from 0.995 to 0.992 on a new validation set, mostly on machine code and pictures. `--exact` unchanged, no contract of the crate changed |
| Phase 10 of [TUNING.md](TUNING.md): [fewer page faults](#phase-10-fewer-page-faults), levels 1 to 15 and `--exact` | Done: the same bytes; undoes the 11 to 12% of time that phase 9 had added at level 9 on data that gained nothing. A search that is quicker on pictures and machine code was tried, and dropped after its look at validation |
| [Levels 16 to 22 and below 0](#levels-16-to-22-and-below-0) of `--exact=1.5.7` | Done: the optimal parsers, blocks split after the search, long-distance matching, and `--fast=N`: every level of libzstd 1.5.7 for inputs of less than 3500 MiB (128 KiB less from level 19 on). That the frame decodes is proved as before; no known mismatch. No contract of `encoder` changed, `compress`'s guarantee knows the new option |
| [Inputs of any size](#inputs-of-any-size) in `--exact=1.5.7` | Done: the lowering of the tables' indexes that libzstd does from 3500 MiB on, for every strategy, the table for 3 bytes and the long-distance table. `is_covered_1_5_7` is `level ≤ 22` alone, and the negative levels are always covered. That the frame decodes and `stored_size` bounds it is proved for these inputs as for the others |
| Phase 11 of [TUNING.md](TUNING.md): [levels 16 to 22](#phase-11-levels-16-to-22) without `--exact` | Done: the normal mode goes on beyond level 15, on or under libzstd 1.5.7's curve on development files, and with a mean score of 0.995 in one look at a new validation set; levels 1 to 15 and `--exact` keep their bytes. Not run on the test files |
| Phase 12 of [TUNING.md](TUNING.md): [smaller files at levels 9 to 15](#phase-12-smaller-files-at-levels-9-to-15) | Done, on development files: 0.4% smaller at 9 and 0.8 to 1.2% at 10 to 15, for 1% more time at 9, 5 to 7% at 10 to 12, 15% at 13 and 1% or less at 14 and 15. 16 changes with 15; `--exact` and the other levels keep their bytes. In the tree since phase 15, whose look at a new validation set has it too |
| Phase 13 of [TUNING.md](TUNING.md): [huge pages](#phase-13-huge-pages) in the compressor | Done: the same bytes; over 2 MB, 0.84 to 0.97 of the time at levels 1 to 15 and 0.57 to 0.89 with `--exact=1.5.7`, on development files. libzstd can have most of that gain too |
| Phase 14 of [TUNING.md](TUNING.md): [the decoder's time](#phase-14-the-decoders-time) | Done, under the same contracts and twins: `decompress` went from 1.67 to 0.70 times libzstd 1.5.7's time as a process, on development files. A good part of that is huge pages; without the pages' share, in one warm process, the decoder still takes 1.25 to 1.33 times libzstd's |
| Phase 15 of [TUNING.md](TUNING.md): [frames that decode faster](#phase-15-frames-that-decode-faster) | Done: a score that counts decompression time too, and phase 12 in the tree by it; over libzstd 1.5.7 it went from 0.995 to 0.984 at levels 1 to 15 and to 0.992 at 16 to 22, in one look at a new validation set. `--exact` unchanged |

## Results: the final test

Once the code was frozen, all four of these ran once over two corpora that no tuning had used, Silesia (12 files, 212 MB) and Canterbury (11 files, 2.8 MB): our normal mode, our
`--exact=1.5.7`, and libzstd 1.5.7 and 1.6.0, at every level. This is the build of 2026-12-24 (`corpus/builds/frozen`): the later changes, those of phase 11 and after, aren't in these figures. Every frame decodes to its input, every frame of `--exact=1.5.7` is libzstd 1.5.7's byte for byte, and so is every frame of 1.6.0.

![Size against time on Silesia](final-silesia.svg)

![Size against time on Canterbury](final-canterbury.svg)

libzstd 1.6.0 isn't drawn, since it would lie on 1.5.7: it writes the same bytes, in the same time to within 2% at every level (the mean over a corpus's files). The tables below have it.

**The score** is our size over the best that libzstd 1.5.7's levels 1 to 15 give in the same time, a geometric mean over files; below 1 is better. libzstd's own is above 1 because some of its levels aren't worth their time.

| Levels 1 to 15 | Silesia | Canterbury | Mean |
|---|---|---|---|
| Ours | 0.994 | 1.004 | 0.999 |
| Ours, `--exact=1.5.7` | 1.007 | 1.010 | 1.009 |
| libzstd 1.5.7 | 1.005 | 1.007 | 1.006 |
| libzstd 1.6.0 | 1.004 | 1.007 | 1.006 |

- **Our normal mode is ahead on Silesia and behind the curve on Canterbury**, and **the tuning carried over only in part**: the score was 0.992 on the files that the tuning was last checked on, and is 0.999 here.
- It is best at levels 13 to 15 on Silesia: about 0.4 times the time of libzstd's same level (geometric mean over files), for about 1% less output.
- **Level 10 is a bad choice**: it scores 1.012 on Silesia and 1.013 on Canterbury. Level 5 takes 1.28 times the time of libzstd's level 5 on Silesia, for 3% less output.
- On Canterbury, levels 10 to 15 lose mostly on `kennedy.xls`, a spreadsheet and over a third of the corpus, which they write 17 to 21% larger than libzstd's same levels do. `ptt5`, a fax image, is 12% smaller; most of the files under 160 KB are 1 to 2% larger at 13 to 15.
- `--exact=1.5.7` takes 0.99 to 1.15 times libzstd's time at levels 1 to 12 on Silesia (most at 4 and 10), 0.75 at 16, 0.71 at 19 and 0.66 at 22.

**Compiler settings.** Our programs are built for x86-64-v3 (AVX2, BMI2), libzstd with `-O3` for any x86-64, where it picks some BMI2 code at run time. Built for x86-64-v3 too, libzstd 1.5.7 took 0.98 to 1.04
times its time at levels 1 to 13, and 0.97, 0.93 and 0.89 at 16, 19 and 22. Against that build, `--exact=1.5.7` takes 0.75, 0.74 and 0.68 times the time at those three. This was a quick check on four files of Silesia, with one run each
at 16 and above. The tables and plots have the usual build.

**How it was measured.** One thread; each time is the least of several runs, and a corpus's is the sum over its files. Files of 1 MB or more are timed as whole processes, smaller ones in a warm process. Ratio is all bytes over all compressed
bytes. The build from before the tuning was meant to run here too, and didn't. Canterbury's own site was down, so its archive came from the Internet Archive; the files have the published sizes. All tables, also of decompression and by level,
are in [final.md](final.md); `tests/final.py` made them and `tests/plot.py` the plots.

### Silesia

| Level | Ours: ratio | MB/s | libzstd and `--exact=1.5.7`: ratio | `--exact=1.5.7`: MB/s | libzstd 1.5.7: MB/s | libzstd 1.6.0: MB/s |
|---|---|---|---|---|---|---|
| --fast=20 | – | – | 1.591 | 592 | 604 | 608 |
| --fast=10 | – | – | 1.799 | 533 | 546 | 548 |
| --fast=7 | – | – | 1.937 | 504 | 514 | 515 |
| --fast=5 | – | – | 2.057 | 480 | 489 | 492 |
| --fast=3 | – | – | 2.240 | 452 | 463 | 462 |
| --fast=1 | – | – | 2.438 | 418 | 426 | 427 |
| 1 | 2.986 | 378 | 2.894 | 380 | 400 | 402 |
| 2 | 2.992 | 373 | 3.057 | 315 | 328 | 330 |
| 3 | 3.155 | 278 | 3.205 | 227 | 244 | 246 |
| 4 | 3.195 | 258 | 3.263 | 196 | 229 | 230 |
| 5 | 3.454 | 98.1 | 3.377 | 126 | 129 | 131 |
| 6 | 3.482 | 84.3 | 3.461 | 98.4 | 102 | 101 |
| 7 | 3.539 | 78.4 | 3.517 | 75.1 | 77.6 | 77.9 |
| 8 | 3.576 | 66.4 | 3.550 | 62.4 | 64.6 | 64.3 |
| 9 | 3.603 | 54.7 | 3.587 | 49.2 | 52.9 | 52.3 |
| 10 | 3.599 | 38.0 | 3.630 | 34.4 | 39.4 | 39.2 |
| 11 | 3.660 | 32.1 | 3.656 | 27.2 | 27.9 | 27.8 |
| 12 | 3.676 | 29.0 | 3.659 | 24.7 | 24.9 | 24.9 |
| 13 | 3.705 | 26.5 | 3.673 | 11.0 | 10.4 | 10.4 |
| 14 | 3.735 | 18.6 | 3.700 | 8.60 | 8.21 | 8.32 |
| 15 | 3.766 | 16.8 | 3.726 | 6.39 | 6.21 | 6.23 |
| 16 | – | – | 3.836 | 6.45 | 4.99 | 4.99 |
| 17 | – | – | 3.910 | 4.55 | 3.84 | 3.86 |
| 18 | – | – | 3.974 | 3.99 | 3.10 | 3.12 |
| 19 | – | – | 4.007 | 3.37 | 2.46 | 2.46 |
| 20 | – | – | 4.038 | 3.10 | 2.31 | 2.29 |
| 21 | – | – | 4.047 | 2.97 | 2.09 | 2.09 |
| 22 | – | – | 4.047 | 2.75 | 1.85 | 1.86 |

### Canterbury

| Level | Ours: ratio | MB/s | libzstd and `--exact=1.5.7`: ratio | `--exact=1.5.7`: MB/s | libzstd 1.5.7: MB/s | libzstd 1.6.0: MB/s |
|---|---|---|---|---|---|---|
| --fast=20 | – | – | 1.415 | 855 | 838 | 860 |
| --fast=10 | – | – | 1.999 | 589 | 598 | 607 |
| --fast=7 | – | – | 1.837 | 566 | 577 | 579 |
| --fast=5 | – | – | 2.160 | 517 | 524 | 529 |
| --fast=3 | – | – | 2.542 | 472 | 483 | 488 |
| --fast=1 | – | – | 3.182 | 453 | 455 | 460 |
| 1 | 4.185 | 427 | 4.093 | 423 | 433 | 436 |
| 2 | 4.190 | 412 | 4.324 | 361 | 365 | 358 |
| 3 | 4.372 | 332 | 4.430 | 287 | 291 | 292 |
| 4 | 4.397 | 319 | 4.471 | 248 | 253 | 253 |
| 5 | 4.678 | 118 | 4.551 | 150 | 161 | 160 |
| 6 | 4.686 | 95.3 | 4.665 | 105 | 112 | 113 |
| 7 | 4.702 | 89.6 | 4.701 | 86.8 | 93.5 | 93.2 |
| 8 | 4.714 | 80.1 | 4.704 | 72.2 | 74.2 | 73.4 |
| 9 | 4.727 | 63.4 | 4.710 | 60.1 | 63.1 | 61.6 |
| 10 | 4.643 | 38.6 | 4.730 | 52.1 | 52.9 | 53.0 |
| 11 | 4.673 | 34.7 | 4.744 | 38.6 | 37.9 | 37.8 |
| 12 | 4.655 | 31.2 | 4.745 | 38.5 | 37.5 | 37.6 |
| 13 | 4.672 | 28.5 | 4.788 | 22.8 | 22.7 | 22.6 |
| 14 | 4.717 | 22.7 | 4.802 | 19.5 | 19.6 | 19.7 |
| 15 | 4.717 | 22.2 | 4.802 | 17.8 | 17.8 | 18.0 |
| 16 | – | – | 4.875 | 12.6 | 10.3 | 10.3 |
| 17 | – | – | 4.891 | 11.3 | 9.54 | 9.62 |
| 18 | – | – | 5.389 | 7.84 | 6.66 | 6.63 |
| 19 | – | – | 5.443 | 4.89 | 4.07 | 4.07 |
| 20 | – | – | 5.444 | 4.97 | 4.06 | 4.05 |
| 21 | – | – | 5.444 | 4.88 | 3.96 | 3.95 |
| 22 | – | – | 5.445 | 2.90 | 2.76 | 2.73 |

## Layout

- `format/` — the reference decoder, `format::decode : &[u8] → Option<Vec<u8>>`. One file per
  part of the RFC: `frame.rt` (3.1), `block.rt` (3.1.1.3), `literals.rt` (3.1.1.3.1),
  `sequences.rt` (3.1.1.3.2 to 3.1.1.5), `fse.rt` (4.1), `huffman.rt` (4.2), `back.rt`
  (backward bitstreams), `bits.rt` (forward bits of an FSE table description), `tables.rt` (the
  RFC's tables, copied verbatim), `xxhash.rt` (XXH64 for Content_Checksum), `out.rt` (the output, with room past its end for
  copies of 16 bytes; and `roomy`, a vector in huge pages, which `encoder` uses too), `packed.rt` (FSE states as words, for `sequences.rt`'s fast loop).
  - `format/specs/` — the AnTT twins, one file per source file (`Frame.antt`, `Block.antt`, ...),
    on the parsers of `Parser.antt`. `Tables.antt` names the statics of `tables.rt`.
  - `format/proofs/` — the answers to the goals, one file per source file, the loop invariants
    in `Invariants/`, and shared lemmas: `Parsing.antt` (what parsers give and leave, `Takes`,
    `Looping`), `Takes.antt`, `Lists.antt`, `Appends.antt`, `Distributions.antt`, `OnBits.antt`, `Copies.antt`,
    `Fused.antt` (sequences executed as they are read give what `sequences` and then `execute` give), `Steps.antt`.
- `decompress/` — the program `decompress`, from standard input to standard output, by
  `format::decode`. `proofs/Guarantee.antt` pins what its verdict claims. `tests/profile/decoding.sh` remakes its `profile.txt`.
- `encoder/` — the compressor, `encoder::compress : &[u8] → Vec<u8>` and `compress_level`, one
  frame with the data's size (and, since stage 8, no checksum, as libzstd's `ZSTD_compress`).
  `lib.rt` (the frame and its blocks: compressed if that is shorter, else raw), `levels.rt` (each
  level's search and its parameters, libzstd's and ours), `fast.rt` (libzstd's fast and double-fast
  searches, levels 1–4), `lazy.rt` (its lazy searches, on hash chains, levels
  5–10 up to 256 KB, and with binary trees for the exact mode), `rows.rt` (rows of positions with a tag, and the lazy searches
  on them, levels 5–9 over 256 KB), `cheapest.rt` (our own search for the cheapest way to write the
  next bytes, on rows, levels 11–16, and 10 over 256 KB), `cuts.rt` (where a block of levels 9–15 is cut into several after its search), `deep.rt` (our own optimal parser, levels 17 and 20–22), `fresh.rt` (new tables, large ones in huge pages), `matches.rt` (the Offset_Value of each match, a repeat offset where it can be; and our own
  search, with a recent offset tried first, then hash chains and lazy matching, now only for levels
  1–4 of inputs of 4 GiB or more), `codes.rt` (the codes of literals lengths, match lengths and offsets),
  `states.rt` (the FSE tables of the encoder, made from the distribution alone, with the proof that
  they lead from each state to the right one), `sequences.rt` (the Sequences_Section: each sequence's codes found once
  (`codings`), then its bitstream written a word at a time from the last sequence back
  (`encode`)), `custom.rt` (the FSE table descriptions of the block's
  own, unproved, which `sequences.rt` reads once with format's proved `description`), `literals.rt` (the Literals_Section,
  Huffman-coded or raw, with the codes from the tree's weights (`codebook`)), `huffman.rt` (the
  choice of the Huffman tree, unproved), `writer.rt` (the proved word writer). `exact.rt`, `exact_huf.rt` and `exact_fse.rt` are the
  byte-exact mode (stage 11), with `fast157.rt`, `lazy157.rt`, `opt157.rt`, `ldm157.rt` and `replay.rt` for libzstd 1.5.7's searches, `presplit.rt` and `postsplit.rt` for its shorter blocks (the latter from level 16 on without `--exact` too), and `renumber.rt` for what it does from 3500 MiB on.
  - `encoder/specs/` — what the functions promise, in terms of format's twins: `Step` (a block),
    `Blocks`, `Executes` and `Ran` (sequences and literals), `Rep` and `recent` (the three recent
    offsets), `Repeats` (a match), `Leads` (an FSE state), `Info` and `Infos` (a state and its
    entry in a word), `Placed` (from every state, the tables find the one that leads to it), `Counted`
    and `Covered` (every code of a block has states), `Decodes` and `Encodes` (the bitstream), `Prefix`, `Codebook` and `Coded`
    (Huffman codes and streams), `Coding` and `Codings` (a sequence's codes in two words), and
    `Bitstream.antt` (`lsb`, `pack`, `bits`, `written`).
  - `encoder/proofs/` — the answers, by source file (`Frame`, `Matches`, `Sequences`, `Literals`,
    `Codes`, `States`), and lemmas about format's twins: `Reading` (the decoder reads what
    `put_bits` and `pack` write), `Decoding` (a step of the backward pass), `Section` (also
    `free`: a section that describes its three tables reads none of the blocks before),
    `Compressed` (also `literals-free`: a Compressed_Literals_Block reads no tree of the blocks
    before), `Blocks`, `Stream` (the frame), `Loops`, `Takes`, `Bytes`, `Bits`, `Fast`, `Earlier` (tables hold only earlier positions) and
    `Levels` (stage 8's searches), `Lazy`, `Rows`, `Cheapest`, `Writer` (the word writer's laws), `Encode` (stage 9's
    sequences pass), `Slots` (lists written into the first of many slots), `Out` (sections that are written straight into the output), `Placing` (where the FSE states of a symbol lie), `Stable` (a parse reads the same whatever follows: the literals' tree and the
    FSE descriptions).
- `compress/` — the program `compress`, from standard input to standard output, by
  `encoder::compress_level` and, with `--exact=VERSION`, `encoder::exact`. `specs/` says what the arguments
  mean and what may be warned of (stage 11). `proofs/Guarantee.antt` pins what its verdict claims.
  `profile.txt` guides the optimizer (phase 3) and changes no result; `tests/profile/make.sh` remakes it.
- `reference/` — decodes many length-prefixed streams in one process, for the tests. It reads and
  writes through the zlib example's proved `cli` crate, and builds with proofs, like the rest.
- `tests/against_libzstd.py` — the tests, through libzstd 1.4.8 (`libzstd.so.1`) and `ctypes`.
- `tests/bench.py` — speed and ratio at each level beside libzstd's, both as processes pinned to
  one core (libzstd through `tests/zprocess.c`), a profile of `compress` by function (with the
  sampler `tests/sample.c`), and a byte-for-byte check of its output against a saved folder
  (stage 6).
- `tests/exact.py` — the byte-exact mode's tests (stage 11), which `against_libzstd.py` also runs; `tests/large.py` is its `--large`.
- `tests/whole.py` — the time and size of builds by kind of data, as whole processes, with their page faults and slowest files; `tune.py` hides these in its means and its warm loop.
- `tests/renumber.py` — `renumber.rt` against a copy of libzstd 1.5.7 whose limit is lowered, so that small inputs get there.

## Running

From `crates/`:

    ../bin/bazel build //zstd/format                 # the verified build: exit 0 = all proved
    ../bin/bazel run //zstd/format:format.dev -- --only frame   # fast check, lists open goals
    ../bin/bazel build //zstd/...                    # everything, with proofs
    ./bazel-bin/zstd/decompress/decompress < file.zst > file
    ./bazel-bin/zstd/compress/compress < file > file.zst     # or -1 to -22; -0 and none mean 3; and --exact=1.4.8 or =1.5.7
    python3 zstd/tests/against_libzstd.py            # --quick, --seed N, --corruptions N, --save DIR
    python3 zstd/tests/exact.py                      # --fuzz N --seed S, --big, --huge, --large, --levels 1,3
    python3 zstd/tests/renumber.py                   # --inputs N --seed S, --often, --wide
    python3 zstd/tests/bench.py                      # --decompress, --profile, --hot FUNCTION, --check DIR
    python3 zstd/tests/final.py                      # the final test; tests/plot.py draws its results

The test compresses ~20 inputs (empty to 3 MB; text, binary, random, runs, skewed bytes) with ~20
settings each (levels −5 to 22, checksums, no content size, windows of 2^10 and 2^12, long-distance
matching, streaming with flushes), plus concatenated and skippable frames. Every stream must decode
to its input. It then corrupts each stream 20 times (bit flips, replaced bytes, truncation) and
compares with libzstd: they may not both accept a stream and give different bytes. Last, it runs
`decompress` on each valid stream, on 400 of the corrupted ones and on no input, one process each:
it must exit with 0 and write what the reference gives, or with 2 and write nothing where the
reference refuses; and with 1 when its output is `/dev/full`. Then it runs `compress` on each
distinct input and a few more (empty, one byte, 128 KiB of zeros and one more byte, random bytes,
3 MB of a program): it must exit with 0 and write no more than its bound, and both libzstd and the
reference must decode what it writes to the input; it must exit with 1 into `/dev/full`. The test
prints the size beside libzstd's level 3: 34.9% of the input against 34.9% today (34.3% after
stage 7, 34.8% after stage 6, 36.8% after stage 4, 44.0% after stage 3), and then runs `compress`
at each level, `-0` to `-22`, on the same inputs, with the same checks, beside libzstd's levels.

## How the decoder reads

Each function takes what it reads from the front of its input (`&mut &[u8]`, or a bit reader)
and gives `None` for input that is wrong or ends early, so that each can get a parser in AnTT as
its twin, as in the zlib example.

A backward bitstream (`back.rt`) is read as the list of the bytes' bits from the last byte's highest
to the first byte's lowest, with the zero padding and the 1 that ends it dropped; numbers in it come
highest bit first. A Huffman symbol peeks Max_Number_of_Bits bits, reading 0s past the stream's
start, and then needs its code's bits to be there.

FSE distributions are lists of *values*, each probability plus 1, so that "less than 1" (−1) is 0
and every value is a natural number. `tables.rt` keeps the RFC's probabilities, −1 included.

The twins read a block's sequences into a list and then execute them. Since 2026-12-25 `sequences::decode` does both in one
loop, and four Huffman streams are read together; the contracts are the same ones ([phase 14](#phase-14-the-decoders-time)).

## Where it differs from libzstd 1.4.8

The reference follows the RFC's text. On every stream that libzstd writes, the two agree. On
corrupted streams, libzstd accepts some that the reference refuses, all of them for these reasons,
which the test's corruption pass finds:

- **No frames.** libzstd decodes empty input to nothing. RFC 3.1: "one or more frames".
- **Huffman streams that aren't read exactly to their start.** libzstd's double-symbol decoder
  (`HUF_decodeLastSymbolX2`, "ugly hack") lets the last symbol read past the start, or leave a few
  bits. RFC 4.2.2: "If a bitstream is not entirely and exactly consumed ... the decoding process is
  considered faulty."
- **Sequence bitstreams that aren't read exactly.** libzstd updates the three FSE states after the
  last sequence too, which RFC 3.1.1.3.2.1.2 says not to do ("If it is not the last sequence in the
  block"), so it accepts streams that it reads past, or that have bits left that those updates take.
  RFC: "At the end, the bitstream shall be entirely consumed."
- **Reserved bits of Symbol_Compression_Modes.** libzstd ignores them. RFC: "must be all zeroes."
- **Block_Maximum_Size.** libzstd only limits compressed blocks to less than 128 KiB. RFC 3.1.1.2.4:
  the smaller of Window_Size and 128 KiB, "applicable to both the decompressed size and the
  compressed size of any block".

The reference accepts one kind of stream that libzstd refuses:

- **Windows over 2^31 bytes.** libzstd refuses them ("Frame requires too much memory"). The RFC
  allows Window_Size up to 2^41 + 7·2^38 and lets a decoder refuse large ones; the reference doesn't
  need a window at all.

By reading libzstd's source, rather than from the tests, it also differs in these, which corrupted
streams are unlikely to reach:

- A repeat offset of 0 (Repeated_Offset1 − 1 when Repeated_Offset1 is 1): libzstd uses 1, the
  reference refuses.
- Max_Number_of_Bits of 12: libzstd accepts it, the reference keeps to the RFC's 11.

The predefined FSE tables that `fse.rt` builds agree with the RFC's Appendix A. The RFC's own
examples have two errors, so the code follows the RFC's prose: in Table 18 (repeat offsets) and in
Table 26, which swaps the codes of symbols 4 and 5.

## What is proved (stage 2)

Every function of `format` has a contract that ties it to its twin in `format/specs/`, and
`bazel build //zstd/format` proves them all, with no `unproved` and no axioms. The two public
functions:

- `decode(stream) ≡ twin.decode stream.now`, where `Frame.antt`'s `decode` loops over frames and
  skippable frames until the input ends. No `requires`.
- `xxh64(input) ≡ twin.xxh64 input.now`, `Xxhash.antt`'s XXH64 with seed 0, steps 1 to 6 of its
  spec, with wrapping arithmetic written as `% 2 ^ 64` and the library's `rotate_left`. No `requires`.

The other contracts have the same form: a parser's result and what it leaves of the input
(`result leaving input.new.now ≡ twin.f input.old.now`), or what a function adds to `out`. Inner
`requires` are proved at every call: no stream is longer than 2^32 bytes (each comes from a block,
at most 128 KiB), a code is in its table, a state is below 2^Accuracy_Log, and so on.

The twins follow the code's structure, so a proof can go a step at a time. They say what the code
computes; that this is what the RFC says is checked by reading them beside the RFC, as with the
code, and by the tests against libzstd. Most twins cite their section of the RFC.

### The program `decompress`

`decompress/src/main.rt` is zlib's `decompress`, calling `format::decode` where zlib's calls
`zip::decompress` with more and more room:

```rattle
fn main() -> u8
    always io { Own (OnCourse λ stream output. twin.decode stream ≡ Some output) io.log }
    ensures io {
        Exits
          (λ stream output. elim (twin.decode stream) [
            | Some decoded ↦ (result ≡ 0) × (output ≡ decoded)
            | None ↦ (result ≡ 2) × (output ≡ [])
          ])
          (all_calls io.log)
          result
    }
```

`OnCourse` and `Exits` come from zlib's `cli` crate (`cli/specs/Filter.antt`). In words: at every
moment, each system call so far reads standard input or writes standard output, and it has written
nothing yet, or it has read all of the input and written the start of what `decode` gives for it.
It never panics (`#![never_panics]`). If it ends and no call failed, it has read all of the input,
and exits with 0 having written exactly what `decode` gives, or with 2 having written nothing if
`decode` refuses the input. If a call failed, it exits with 1. It may abort when memory runs out,
and nothing is claimed of its time. `decompress/proofs/Guarantee.antt` states this claim and checks
it against the verdict by `refl`, so the build fails if `main` loses a mark or a clause.

### Loop shapes

Loops become one of three shapes in the twins: recursion on a count (`times`, `decoding`,
`stripes`), a fold over a list, or the `loop` of `Parser.antt`, which steps until a step says it
is done and is bounded by the input's length; every step takes at least one byte (`Takes 1`), and
`Looping` in `proofs/Parsing.antt` is its invariant.

### Changes to the code for the proofs

None changes what `decode` gives.

- `fse.rt`: `Table::new` starts the numbers of a probability-0 symbol at 1, as for a "less than
  1" symbol. Such a symbol has no states, so its number is never used, but now every number is at
  least 1, so `(number << bits) - size` never wraps, and no proof needs that the spread fills
  every position. A position the spread doesn't fill keeps symbol 0, and the twin `spread` says
  so too; that a valid distribution fills every position is not proved.
- `fse.rt`: `spread` is split into `lows` and `cells`; the turn of `distribution` after a value
  is its own function, `after_value`, with early returns.
- `huffman.rt`: `fse_weights` keeps its two states in two variables that swap each turn;
  `of_weight` is split out of `code`.
- `back.rt`: `back_bits` requires a stream shorter than 2^32 bytes, so that bit counts fit.
- `literals.rt`: the size table is typed (`(1usize, 3usize, 10usize)`), and the mask is
  `(1usize << width) - 1`.
- `sequences.rt`: `offset` subtracts 1 with `saturating_sub`, where the value is at least 1 anyway;
  `execute` checks the room in two steps, `match_length <= room` and then the rest, so that no
  subtraction wraps; `copy_back`'s parameter `length` is now `count`, which hid the spec's `length`.
- `frame.rt`: `window` requires a byte (`descriptor < 256`).
- Loops that need an invariant have labels (`'blocks:`, `'sequences:`, `'stripes:` ...).
- `reference/` reads and writes through zlib's `cli` crate instead of `std::io` directly, so that
  it builds with proofs.

## What is proved (stage 3)

`encoder/src/lib.rt`:

```rattle
pub fn compress(data: &[u8]) -> Vec<u8>
    ensures decodes { twin.decode result ≡ Some data.now }
    ensures short { length result ≤ specs.stored_size (length data.now) }
```

`twin.decode` is `format/specs/Frame.antt`'s, which `format::decode` equals by stage 2, and
`stored_size n` is `18 + 3 * (n / 131072 + 1) + n`: a header of at most 14 bytes, 3 bytes for each
block, the bytes, and the checksum (which stage 8 no longer writes). There is no `requires`. `bazel build //zstd/encoder` proves
both, with no `unproved` and no axioms.

The frame has Frame_Content_Size (4 bytes, or 8 from 2^32; since phase 9 of the tuning 2 for 256 to 65791 bytes of data), a window of 2^23 bytes and, until
stage 8, the checksum. Each block of up to 128 KiB is proved a `Step`: whatever the state that the blocks
before it leave (Huffman tree, FSE tables, recent offsets), it takes the frame's output from the
data's first `start` bytes to its first `end`. `blocks` chains the steps through the twin's `loop`.
(Since stage 7, a `Step` starts from the recent offsets that the blocks before leave, and says
which it leaves.)

A block is compressed if that is shorter than raw, which keeps the bound. This is how stage 3 made
it; stage 4 changed the matches and added FSE tables of the block's own (below):

- **Literals**: a Raw_Literals_Block, with a header of 3 bytes.
- **Matches** (`matches.rt`): greedy, one hash table of the last position of each 4 bytes, for the
  whole input, so a match may reach into earlier blocks, up to 2^23 bytes back. Each match is
  checked byte by byte (`Repeats`), so nothing is proved of the hash table. `matches` ensures
  `Executes`: the twin's `execute` of its literals and sequences gives the block's bytes, whatever
  the recent offsets. Each Offset_Value is the offset plus 3, so no repeat offsets (until stage 7).
- **Sequences** (`sequences.rt`): the twin's `sequences` reads them back, in Predefined_Mode. The
  bitstream is written from the last sequence back, and `Decodes` is that loop's invariant: what
  is written so far gives the sequences from the i-th, from the current states. The codes are found
  by searching format's tables, and each FSE state by a table that `encoding` builds from
  format's own predefined `Table`s. Each is checked where it is used (`Leads`), so neither the
  search nor that table needs a proof; a failed check would give a raw block (none does in the
  tests).
- **Bits**: `stream (pack w) ≡ some (reverse w)` and `number k (reverse (lsb k v) ++ rest) ≡ some (v, rest)`
  (`proofs/Reading.antt`): the decoder's backward reading undoes the forward writing.

### The program `compress`

```rattle
fn main() -> u8
    always io { Own (OnCourse specs.Compresses) io.log }
    ensures io { Exits (λ input stream. (result ≡ 0) × specs.Compresses input stream) (all_calls io.log) result }
```

with `Compresses input stream = (decode stream ≡ some input) × (length stream ≤ stored_size (length input))`.
In words, as for `decompress`: it reads all of its input, and if no call failed it exits with 0
having written one stream that the reference decodes to the input, no longer than the bound; if a
call failed, it exits with 1. It never panics. `compress/proofs/Guarantee.antt` checks this claim
against the verdict.

### Changes to `format` for stage 3

- `proofs/Parsing.antt` moved to `specs/Parsing.antt`, so that the encoder's proofs can use its
  lemmas: another crate can import a crate's specs, not its proofs.
- `predefined()` builds the three tables of Predefined_Mode for an encoder, with `Table::log` and
  `Table::baseline`; `lib.rt` exports them and the code tables.

## Stage 4: faster, under the same contracts

No contract changed: format's functions still equal their twins, and the guarantees of
`decompress` and `compress` (`proofs/Guarantee.antt`) are the same text. The AnTT twins are the
spec, so the speed came from changing format's own code where the time went, and proving it again
against the same twins, rather than from a second, faster decoder with proofs of its own.

### The decoder

Three changes to `format`, found with a sampling profiler (all proved; `bazel build //zstd/format`):

- **Bits by the word** (`back.rt`): `number` and `peek` read the bits they need from one
  little-endian 8-byte load (`bits_at`, `word`), where they read a bit at a time. The lemmas are in
  `proofs/Words.antt`: `byte-bit` (a bit of a word is a bit of its bytes), `msb-window` (the
  twin's bits, read most significant first, are the word's shifted and masked) and `number-below`.
- **Copies** (`sequences.rt`): a match no longer than its offset is one `extend_from_within`
  instead of a byte at a time (`copy_back-apart` in `proofs/Lists.antt`).
- **Frames** (`frame.rt`): `joined` moves the first frame's output instead of copying it.

Output per second, through the proved `decompress` as a process (best of 3, standard input to a
file), against libzstd 1.4.8 in C on the same streams:

| Stream | Stage 3 | Stage 4 | libzstd |
|---|---|---|---|
| 8 MB of text (Rattle's sources), libzstd level 3 | 207 MB/s | 444 MB/s | 784 MB/s |
| 3 MB of a binary (`bin/antt`), level 3 | 157 MB/s | 290 MB/s | 649 MB/s |
| 32 MB of random bytes, level 3 | 758 MB/s | 1014 MB/s | 851 MB/s |
| the text, by our `compress` | | 467 MB/s | 801 MB/s |
| the binary, by our `compress` | | 455 MB/s | 710 MB/s |

An unproved prototype measured what more there is: a window with slack so that a match copies 16
bytes at a time (+10%), decoding the four Huffman streams interleaved (+5–10% on binaries), and one
table for an FSE state's symbol, bits and baseline (+5%).

### The compressor

- **Matches** (`matches.rt`): hash chains, 2^17 heads and 2^17 links in one table, up to 4 earlier
  positions of the same 4 bytes, the longest match winning; one step of lazy matching (`lazy`: a
  longer match at the next byte wins); the positions inside a match go in the table too
  (`insert_all`); and where no match is found the scan moves on faster the longer that lasts. As in
  stage 3, every match is checked byte by byte, so the new loops only needed invariants of bounds,
  and the scan loop a new answer for `lazy`'s match.
- **Codes** (`codes.rt`): the search for a code starts at a guess, from tables of the codes of
  short lengths and the highest bit of long ones. The check of what it finds is stage 3's.
- **FSE tables of the block's own** (`custom.rt`, `sequences.rt`): the codes are counted,
  normalized to an Accuracy_Log chosen as libzstd's `FSE_optimalTableLog` does, and described
  (4.1.1); the tables are made from the descriptions by format's own `description` and
  `Table::new`, and the bitstream is written a word at a time. Nothing of this is proved.
  Instead, `custom_section` reads the section back with format's `sequences`, from no tables,
  and keeps it only if it gives the very sequences (`reads`). `free` (`proofs/Section.antt`)
  shows that a section whose Symbol_Compression_Modes byte is 168 (FSE_Compressed_Mode three
  times) reads the same from any tables, so the block is still a `Step` from any state. The
  section's contract now gives some new tables, where it gave the predefined ones. Blocks of up
  to 64 sequences also get stage 3's section with the predefined tables, and the shorter wins. A
  block whose own section fails the check gets the predefined one (none fails in the tests).

| Input | Stage 3 | Stage 4 | libzstd level 1 | libzstd level 3 |
|---|---|---|---|---|
| 8 MB of text | 38.4%, 107 MB/s | 23.3%, 89 MB/s | 26.0%, 296 MB/s | 23.8%, 221 MB/s |
| 3 MB of a binary | 50.1%, 119 MB/s | 39.9%, 74 MB/s | 39.5%, 302 MB/s | 37.5%, 195 MB/s |
| 2 MB of random bytes | 100%, 170 MB/s | 100%, 377 MB/s | 100%, 375 MB/s | 100%, 350 MB/s |

The compressor is slower than stage 3's on text and binaries: the chains wait on memory. `DEPTH`
in `matches.rt` trades ratio for speed.

### Changes to `format` for stage 4

Besides the three above, `lib.rt` exports what the encoder reads back with: `description`,
`sequences`, `no_tables`, `Sequence` (with `Sequence::values`) and `Tables`.

## Stage 5: Huffman-coded literals

No contract changed: `encoder::compress` still promises `twin.decode result ≡ Some data.now` and
the size bound, with no `requires`, and the guarantee of `compress` is the same text.
`bazel build //zstd/encoder` proves it with no `unproved` and no axioms. As with the FSE tables of
stage 4, the section is made by unproved code and checked by reading it back:

- **The section** (`huffman.rt`, unproved): the literals' bytes are counted, and the code lengths
  are Huffman's (two queues over the symbols sorted by count); lengths over 11 are cut to 11 and
  shorter ones lengthened until the code is complete again, as miniz does
  (`tdefl_huffman_enforce_max_code_size`). A symbol's Weight is Max_Number_of_Bits + 1 − its
  length, and the decoder deduces the last symbol's. The weights are written 4 bits each (at most
  128 of them) or with FSE (4.2.1.2), whichever is shorter: `custom.rt`'s `describe` makes the
  table, and the two states that take turns are chosen from the last weight back with
  `states.rt`, the state of the weight before the last one reading at least 1 bit, so that the
  decoder stops there. The codes are those that format's `code` and `of_weight` assign: from the
  lowest weight up, and within a weight from the lowest symbol up. Fewer than 1024 literals got
  1 stream (Size_Format 0), others 4 with the Jump_Table (Size_Format 2 or 3); since
  [phase 15](#phase-15-frames-that-decode-faster) 256 literals are enough for 4.
- **The check** (`literals.rt`, proved): `reads` runs format's own `literals` on the section
  followed by the Sequences_Section, from no tree, and keeps the section only if that gives
  exactly the literals and leaves exactly the Sequences_Section. `literals-free`
  (`proofs/Compressed.antt`) shows that a Compressed_Literals_Block (Literals_Block_Type 2)
  reads the same from any tree of the blocks before, so the block is still a `Step` from any
  state. `compressed-content` and `compressed-step` now take any literals section that reads so
  (`ReadsLiterals`), of which stage 3's raw one is a case (`literals-raw`).
- **The choice**: the coded section if it is shorter than the raw one, else raw, as for bytes at
  random. None fails the check on the inputs below or in the tests.

| Input | Stage 4 | Stage 5 | libzstd level 3 |
|---|---|---|---|
| 8 MB of text | 24.24%, 82 MB/s | 23.57%, 79 MB/s | 24.52% |
| 3 MB of a binary (`bin/antt`) | 39.89%, 70 MB/s | 37.14%, 61 MB/s | 37.47% |

The text is stage 4's recipe (from `crates/`, `find ../rattle -name '*.antt' -o -name '*.rs' |
head -2000 | xargs cat | head -c 8000000`), but `find` now lists the files in another order, so
stage 4 writes 24.2% of it here and 23.3% in its own table. The output is 2.7% shorter on the
text and 6.9% on the binary. The proved `decompress` reads the new streams more slowly, since
Huffman symbols take more work than raw bytes: 316 → 300 MB/s on the text, 296 → 221 MB/s
on the binary. Speeds are of output (input for `compress`), best of 5, each a process fed through
a pipe from Python, which costs more than stage 4's timing did, so they are below its tables.

### Changes to `format` for stage 5

`lib.rt` exports `literals` and `Huffman`, for the encoder to read its literals back. No contract
changed.

## Stage 6: the cost outside the match search

Part 1 of [PLAN.md](PLAN.md). The compressor writes the same bytes as before: `tests/bench.py
--save` kept its output for 148 inputs before the first change (the two inputs below, those of
`against_libzstd.py`, from empty to 3 MB, and slices of 2 bytes to 1 MB of text, a binary and
random bytes), and `--check` compared it after each step. No contract changed in meaning:
`encoder::compress`, format's functions and the guarantees of the two programs say what they
said. Two private contracts follow their code: `blocks` (`lib.rt`) now writes its blocks after the
frame header that it is given, so its contract says that the result is that header and then
blocks of the data; and `format::Huffman` keeps one more table, so its invariant `fits` has one
more part.

### Measuring

`tests/bench.py` makes its inputs the same way on every run, from the workspace: 8 MB of text
(the `.rs`, `.antt` and `.rt` files of `rattle/`, as `git ls-files` lists them, concatenated) and
the first 3 MB of `bin/antt`, which changes when AnTT is rebuilt, so it prints their hashes. It
times our `compress` as a process and libzstd's levels through `ctypes`, and with `--decompress`
our `decompress`. `--profile` samples `compress` every 100 µs with `tests/sample.c` (ptrace, built
with `cc`) and gives each function's share; `--hot FUNCTION` gives one function's samples by
instruction, beside `objdump`'s listing.

The time outside the search is that of `compress` less that of a build which stops each block
after `matches` (all that is left is the input, the search, the checksum and the output). Each is
the best of 30 runs, pinned to one core:

| | Before | After |
|---|---|---|
| Text: all of `compress` | 98.6 ms | 86.7 ms |
| Text: outside the search | 35.2 ms (4.4 ms per MB) | 23.3 ms (2.9 ms per MB), −34% |
| Binary: all of `compress` | 46.4 ms | 39.9 ms |
| Binary: outside the search | 17.3 ms (5.8 ms per MB) | 10.8 ms (3.6 ms per MB), −38% |

From `bench.py --reps 9` (a process fed by a pipe, so slower than above):

| Input | Before | After | libzstd level 1 | Level 3 | Level 5 | Level 7 |
|---|---|---|---|---|---|---|
| 8 MB of text | 25.58%, 78 MB/s | 25.58%, 92 MB/s | 29.12%, 435 MB/s | 25.97%, 282 MB/s | 24.80%, 175 MB/s | 23.01%, 94 MB/s |
| 3 MB of a binary | 37.14%, 65 MB/s | 37.14%, 75 MB/s | 39.54%, 533 MB/s | 37.47%, 292 MB/s | 36.73%, 127 MB/s | 35.80%, 83 MB/s |

Where the time outside the search goes, from the profile's shares of the times above (about):

| Part | Text before | Text after | Binary before | Binary after |
|---|---|---|---|---|
| Sequences section (`custom::body`) | 18.0 ms | 9.4 ms | 5.4 ms | 3.2 ms |
| Reading the sections back (format's `sequences` and `literals::stream`) | 8.2 ms | 7.6 ms | 5.7 ms | 4.5 ms |
| Huffman coding (`huffman::section` and `huffman::stream`) | 1.1 ms | 0.7 ms | 2.4 ms | 1.0 ms |

### What changed

One change at a time, each checked against the saved output; the gains are those of the pinned
timing, on the text and on the binary:

- **FSE encoding as libzstd does it** (`states.rt`, `custom.rt`, unproved): a `Coder` keeps each
  symbol's states in order and two numbers, so that the bits of the next update come from one
  addition and a shift, and the state from one lookup (as libzstd's `FSE_buildCTable` and
  `FSE_encodeSymbol` do), where `state` searched for it. `Coder::new` checks that the table has
  the form this needs (each state's bits and baseline are those of its number among its symbol's
  states), else `body` writes the bitstream the old way. The codes and their extra bits are found
  once, in the pass that counts them, by fast paths that fall back to `codes.rt`; the bitstream
  is written from the last sequence back, a sequence's updates and extra bits as two values and
  8 bytes stored at a time (`Writer`). Together with the next change: −8.7 and −3.7 ms.
- **The Huffman coder** (`huffman.rt`, unproved): one table of each symbol's code and width, four
  symbols written as one value, the four streams written in place after a Jump_Table that is
  filled in last, and the symbols sorted by count with one `sort_unstable` of count × 256 +
  symbol, where an insertion sort ran. The FSE-coded weights use `Writer` too.
- **Room ahead** (`matches.rt`, and format's `sequences.rt` and `literals.rt`, proved):
  `Vec::with_capacity` for a block's literals and sequences, and for the sequences and literals
  that format decodes. −1.5 and −0.4 ms.
- **Huffman decoding** (format's `huffman.rt`, proved): `Huffman` keeps `widths`, the width of
  the code that begins each number of Max_Number_of_Bits bits, so that a symbol takes one lookup
  in `table` and one in `widths`, where it took a lookup of its weight and a subtraction.
  `fits` adds `widths ≡ map (λ s. max_bits + 1 - get_or weights s 0) table`, and `symbol-width`
  and `width-at` (`proofs/Huffman.antt`) prove `symbol` from it. Nothing on the text, −1.2 ms on
  the binary, which has more literals.
- **The bitstream's inputs** (`custom.rt`): one vector with each sequence's codes and its two
  groups of extra bits side by side, filled by `push` rather than zeroed first, and the coder's
  tables in fixed-size arrays. −1.0 and −0.9 ms.
- **The frame** (`lib.rt`, proved): `blocks` appends to the header, where `compress` copied the
  blocks after it. −1.0 and −0.5 ms.

`decompress` gains from the two changes to `format` (best of 25, pinned): 382 → 392 MB/s on our
stream of the text, 405 → 415 MB/s on libzstd's level 3 of it, 286 → 312 MB/s on our stream of
the binary and 280 → 308 MB/s on level 3's.

### What is left

The target was half the time outside the search; this is a third. What did not help, and was
undone: giving the frame's output its room in advance; in format's sequence decoder, a local count
of the bits left, and stores by index instead of `push`. An unproved prototype of the sequence
decoder that reads the three extra-bit fields with one word saved 1.2 ms on the text and nothing
on the binary; it needs lemmas that split `number (a + b)` into `number a` then `number b`, beside
those of `proofs/Words.antt`. Of the 23 ms left on the text:

- the sequences section, 9 ms: about 5 in the backward pass, where the three states and the
  writer's position live on the stack (the register allocator spills them), and about 4 in the
  pass that finds and counts the codes;
- reading the sequences back, 7 ms: a decoder that reads the three updates, or the three extra-bit
  fields, with one word, as libzstd's does;
- the rest, about 1 ms each or less: the literals, making the tables (`Table::new` for the coder
  and again for the read-back, `Coder::new`), allocation and the copies of the blocks into the
  frame.

## Stage 7: repeat offsets

Part 2 of [PLAN.md](PLAN.md). `encoder::compress` still promises `twin.decode result ≡ Some
data.now` and the size bound, with no `requires`; the guarantees of `compress` and `decompress` are
the same text, and `bazel build //zstd/...` proves them with no `unproved` and no axioms.

### The specs

The decoder keeps three recent offsets, from block to block (3.1.1.5): 1, 4 and 8 at the start of a
frame (`first_state`), and an Offset_Value of 1 to 3 names one of them. Stages 3 to 6 proved each
block from any state, so the encoder knew no recent offset, and wrote each offset as itself plus 3.
Now the encoder follows them exactly, from the frame's start to its end, and the private specs say
so (`specs/Lib.antt`):

```antt
abbrev pub Rep : Type 0
Rep = ℕ × ℕ × ℕ

abbrev pub recent : Rep → List ℕ
recent r = r.0 ∷ r.1 ∷ r.2 ∷ []

abbrev pub Step : (source : List ℕ) (start end : ℕ) (last : Bool) (before after : Rep) (bytes : List ℕ) → Type 0
Step source start end last before after bytes =
    (code : Option Code) (tables : Tables) → (code' : Option Code) × (tables' : Tables) × ((rest : List ℕ) →
        block room ((code, tables, recent before), take start source) (bytes ++ rest)
          ≡ some (turn last ((code', tables', recent after), take end source), rest))

abbrev pub Ran : (source : List ℕ) (start anchor : ℕ) (before after : Rep) (sequences : List Sequence)
    (literals : List ℕ) → Type 0
Ran source start anchor before after sequences literals =
    (rest : List ℕ) →
        runs room start sequences (literals ++ rest, recent before, take start source)
          ≡ some (rest, recent after, take anchor source)

abbrev pub Executes : (source : List ℕ) (start end : ℕ) (before after : Rep) (literals : List ℕ)
    (sequences : List Sequence) → Type 0
Executes source start end before after literals sequences =
    execute literals sequences (recent before) room (take start source) ≡ some (take end source, recent after)
```

`Step` and `Ran` held for every state and every list of recent offsets, with some state after; now
they hold from the recent offsets `before` and give `after`, still for any Huffman tree and FSE
tables of the blocks before. `Blocks` is the same text: `blocks` (`lib.rt`) carries `rep` from
`(1, 4, 8)`, its loop invariant says that the blocks so far leave the decoder with `recent rep`, and
`block` returns the recent offsets after it: those of the matcher if the block is compressed, and
those before it if it is raw, which changes none.

### The proofs

- `offset_value` (`matches.rt`) gives the Offset_Value of a match `d` back after `ll` literals, and
  the recent offsets after it: after some literals 1, 2 or 3 if `d` is Repeated_Offset1, 2 or 3;
  after none, 1 or 2 if it is Repeated_Offset2 or 3, and 3 if it is Repeated_Offset1 − 1; else
  `d + 3`. Its contract is the twin's own function, `twin.offset result.0 ll (recent rep) ≡ Some (d,
  recent result.1)`, and each case is a lemma of `proofs/Matches.antt` (`offset-new`,
  `offset-one` to `offset-three`, and `offset-one-0` to `offset-three-0` for no literals), by
  unfolding the twin.
- `run-match` and `ran-match` take a match with any Offset_Value that the twin reads as its offset,
  where they took `d + 3`. The scan loop's invariant is `Ran … rep reps …`, with `reps` the
  offsets after the sequences so far.
- `compressed-content` and `compressed-step` (`proofs/Compressed.antt`) and the answers of
  `lib.rt` (`proofs/Frame.antt`) give the state's three parts apart, the recent offsets fixed and
  the tree and tables still any.
- `find` and `lazy` now also promise that an offset is at most the window, 2^23, so that `d + 3`
  fits.

### The search

`next_match` (`matches.rt`) first tries one recent offset at each position, as libzstd's fast
searches do: Repeated_Offset1 after some literals, and Repeated_Offset2 right after a match, where
an Offset_Value of 1 names it (libzstd's "immediate repcode", which swaps the two). The first 4
bytes are compared as one word, a match is checked byte by byte as before (`length_at`), and if it
is 4 bytes or more it is taken without looking in the table. Otherwise the hash chains and the lazy
step are as before, and `offset_value` writes a match from the table as a repeat offset if it is
one.

Each variant was measured on all 148 inputs of `bench.py --save`, and timed against stage 6 pinned
to one core, best of 40 to 60 runs. Differences under 1 or 2 ms are noise of code placement: in the
first variant, `find` is the same code as before at another address, and takes 7% more samples.

| Variant | Text | Binary | All 148 inputs | Time, text / binary |
|---|---|---|---|---|
| Stage 6 | 25.58% | 37.14% | 8,803,918 bytes | 87 / 40.4 ms |
| Matches from the table written as repeats when they are, no other change | 25.56% | 36.50% | 8,762,124 | +2.4 / +0.6 ms |
| Also a repeat tried first at each position, taken at once (kept) | 25.54% | 36.35% | 8,749,184 | +1.3 to 2.1 / +0.1 ms |
| The same, but the table tried too, a repeat winning unless the table's match is 2 or more bytes longer | 25.53% | 36.33% | 8,746,668 | +3.8 / +1.1 ms |
| All three recent offsets tried at each position, taken at once | 25.55% | 36.27% | 8,745,154 | +4.0 / +3.5 ms |
| A repeat tried only right after a match, taken at once | 25.55% | 36.42% | 8,755,089 | +1.9 / +0.8 ms |
| Repeated_Offset1 also tried at p + 1 by the lazy step | no gain | | | +2.6 / +1.4 ms more |

A repeat costs a word's comparison at each position, and saves the chains' time where it is found.
From `bench.py --reps 15`, pinned:

| Input | Before | After | libzstd level 1 | Level 3 | Level 5 | Level 7 |
|---|---|---|---|---|---|---|
| 8 MB of text | 25.58%, 91 MB/s | 25.54%, 89 MB/s | 29.12%, 440 MB/s | 25.97%, 283 MB/s | 24.80%, 176 MB/s | 23.01%, 95 MB/s |
| 3 MB of a binary | 37.14%, 74 MB/s | 36.35%, 74 MB/s | 39.54%, 536 MB/s | 37.47%, 296 MB/s | 36.73%, 129 MB/s | 35.80%, 87 MB/s |

Pinned, best of 60: 86.8 → 88.1 ms on the text and 40.4 → 40.4 ms on the binary. The output is
2.1% shorter on the binary, now below libzstd's level 5, and 0.2% on the text; 0.6% on all 148
inputs. `decompress` reads the new streams as fast as the old ones.

The output is longer on 11 of the 148 inputs, all of them small or made at random:

| Input | Before | After |
|---|---|---|
| 1,000 bytes of the binary (at 1,920,998) | 496 | 534 |
| two letters at random, 50,000 bytes | 8,990 | 9,171 |
| 129 bytes of the binary | 83 | 84 |
| 1,023 and 1,024 bytes of text, 1,024 of the binary | 521, 582, 581 | 523, 583, 583 |
| 4,096, 5,000 and 10,000 bytes of text | 1,745, 1,451, 3,923 | 1,746, 1,452, 3,927 |
| skewed letters, 100,000 bytes; random with repeats, 241,635 bytes | 61,874, 35,835 | 61,883, 35,838 |

Two causes. A repeat taken at once can keep a longer match from the table out: comparing the two
gives 473 bytes for the first input. And where offsets are small and many, as with two letters at
random, a rare repeat code in a block's own FSE table costs more bits than the offset code that it
replaces; writing the matches from the table as repeats, with no other change, already gives 9,033
there.

### For parts 3 and 4

- The recent offsets carry across blocks, as libzstd's do. libzstd's fast searches keep only two
  (`offset_1`, `offset_2`), which are the decoder's first two, and set one to 0 when it reaches
  before the window; the encoder here keeps the decoder's three.
- `offset_value` writes a repeat offset whenever it can. libzstd's fast searches write a match from
  the table as `d + 3` even when `d` is a recent offset; `offset-new` proves any `d + 3`, so a
  byte-exact mode can choose as they do.
- `Step` now fixes the recent offsets and still takes any tree and tables. A Treeless_Literals_Block
  or Repeat_Mode would fix those the same way.

## Stage 8: levels

Part 3 of [PLAN.md](PLAN.md). `encoder::compress_level(data, level)` has `compress`'s contract
(`twin.decode result ≡ Some data.now` and the size bound, no `requires`), and `compress` is
`compress_level(data, 3)`. The program reads its level from its first argument, `-0` to `-9`
(`-0` and none mean 3); its guarantee is the same text. `bazel build //zstd/...` proves all of it,
with no `unproved` and no axioms.

| Level | Search |
|---|---|
| 1, 2 | `fast::fast`, libzstd's `ZSTD_compressBlock_fast_generic` (level 2 of an input of 128 to 256 KB is double fast, as libzstd's table says) |
| 3 (default), 4 | `fast::double_fast`, libzstd's `ZSTD_compressBlock_doubleFast_generic` (where libzstd's level 4 is its greedy search, for inputs up to 256 KB, this is double fast with the same parameters) |
| 5 to 9 | our hash chains and lazy matching (`matches.rt`), also for inputs of 4 GiB or more |

Stage 10 replaced the last row, but for inputs of 4 GiB or more at levels 1–4.

### The searches

`fast.rt` follows libzstd's two loops as one call of `ZSTD_compress` runs them (no dictionary, the
whole input in one window): the same hashes (libzstd's primes, as 64-bit keys), the same tables of
`u32` positions and the positions put into them, the same order of tries, the same step, which
grows with the literals since the last match, the same catch-up and the same immediate repcode
after a match, and libzstd's two repeat offsets, kept as it keeps them from block to block.
Every candidate is compared byte by byte before it is taken (`same4`, `same8`, `count`), as
libzstd's `ZSTD_count` does, so `Repeats` holds whatever the tables hold, by short local proofs
(`proofs/Fast.antt`). Two differences are allowed and kept: the encoder follows the decoder's three
recent offsets, where libzstd keeps two, and a match from a table at a recent offset is written as
that repeat offset, where libzstd writes it as its offset plus 3. (Phase 4 ended both differences, and
bounded what the tables hold.) `levels.rt` holds
`ZSTD_defaultCParameters` for levels 1 to 4 and adjusts them to the input's size as
`ZSTD_adjustCParams_internal` does.

On the 8 MB text and the 3 MB binary, the sequences are libzstd's, block for block, at all four
levels (compared with `ZSTD_generateSequences`): 519,751 of 519,751 at level 1 on the text, 687,978
at level 3, 142,784 and 178,299 on the binary.

### Proved writers in place of the read-backs

Until stage 7, the sequences section and the Huffman-coded literals were made by unproved code and
read back with format's proved decoders. Now they are written by proved code:

- `writer.rt`: `add` appends bits to a word, `flush` stores the word's whole bytes with one 8-byte
  store. Their contracts are in terms of `written buffer at word count`, the bits of the buffer's
  first `at` bytes and then the word's `count` bits, as the zlib example's `blocks` crate states
  its `Cursor` (its `lemmas` crate's `BitLaws`, `Base` and `LittleEndian` lemmas, adapted, are in
  `proofs/Writer.antt`). `closed` turns the last word into `pack w`.
- `sequences::coded` (since stage 9 `codings` and `encode`, below): the bitstream of the
  sequences, from the last back, a word at a time. Each
  state comes from `Coder` (unproved, libzstd's `FSE_encodeSymbol` arithmetic), as an index into
  `infos`, 512 words per table, each a state with its symbol, bits and baseline taken from format's
  table (`Info`, proved when `infos` builds them); the state is used only if the word says that it
  leads to the next state (`Leads`). The FSE table descriptions are still made by unproved code
  (`custom::descriptions`); `custom_section` reads them back with format's `description`, checks
  that they give the tables used, and compares the bitstream after them byte by byte.
- `literals.rt`: `huffman::plan` (unproved) chooses the tree and each byte's code. format's own
  `tree` reads the tree's description, and `checked` keeps a byte's code only where the
  decoder's table agrees: each number of Max_Number_of_Bits bits that begins with the code gives
  the byte (`Prefix`; `Codebook` is the table of 256). `stream` writes the codes, 4 bytes at a time,
  each checked for a code. `Coded` says the decoder's `symbol` reads them back; `tree-append`
  proves the tree's description is read the same whatever follows it.
- The frame has no checksum, as `ZSTD_compress` writes none.

The output is the same bytes as before these changes, but for the 4 bytes of the checksum.

### Speed and ratio

`bench.py` ran both as processes, pinned to one core: ours, and `tests/zfilter.c`, which calls
libzstd 1.4.8's `ZSTD_compress` at the level. That filter reads its input more slowly than our
program, so libzstd's speeds here are too low and the ratios of time [too
favourable](#a-correction-to-the-speeds-of-stages-6-to-11), by about 6% at level 1 and 4% at level 3. Best of 15:

| Input | Level | Ours | libzstd | Time, ours / libzstd |
|---|---|---|---|---|
| 8 MB of text | 1 | 29.13%, 246 MB/s | 29.12%, 295 MB/s | 1.18–1.20 |
| | 2 | 27.65%, 210 MB/s | 27.64%, 255 MB/s | 1.20–1.22 |
| | 3 | 25.98%, 181 MB/s | 25.97%, 213 MB/s | 1.18 |
| | 4 | 25.80%, 171 MB/s | 25.79%, 200 MB/s | 1.16–1.17 |
| | 5 | 25.54%, 99 MB/s | 24.80%, 146 MB/s | 1.47 |
| 3 MB of a binary | 1 | 39.53%, 247 MB/s | 39.54%, 304 MB/s | 1.23–1.24 |
| | 2 | 38.17%, 220 MB/s | 38.19%, 266 MB/s | 1.21–1.22 |
| | 3 | 37.45%, 166 MB/s | 37.47%, 202 MB/s | 1.22–1.23 |
| | 4 | 37.33%, 143 MB/s | 37.35%, 173 MB/s | 1.20–1.21 |
| | 5 | 36.35%, 85 MB/s | 36.73%, 104 MB/s | 1.22–1.23 |

(Ranges are two runs of 15; code placement moves the search by up to 5% from build to build.) The
compression alone, measured as the difference between 9 and 1 compressions in one process, is
1.35× libzstd's at level 1 and 1.28× at level 3 on the text (24.6 against 18.3 ms; 36.1 against
28.2), and 1.36× and 1.31× on the binary; the processes' fixed costs, the same for both, bring the
ratio down to the table's.

On the text at level 1 (pinned, best of 7 to 11), the steps took the time from 43.9 ms with both
read-backs, to 41.1 with the proved sequences writer, 32.9 with the proved Huffman streams, and
33.2 without the checksum and with `infos` (34.9 without `infos`; both builds placed the search
worse); libzstd takes 28 ms.

### Where the time goes

Shares of the samples (`bench.py --profile`):

| Level 1, text | Ours | libzstd |
|---|---|---|
| Search | 50.7% (`fast`) | 63.3% (`ZSTD_compressBlock_fast`) |
| Sequences section | 29.7% (`custom_section`) | 19.3% (`ZSTD_encodeSequences`, `ZSTD_seqToCodes`) |
| Literals | 5.9% | 10.9% (`HUF_compress1X`, `HIST_count`, `HUF_buildCTable`) |
| Copies, allocation, input | 8.5% | 4.7% (`memcpy`) |

| Level 3, text | Ours | libzstd |
|---|---|---|
| Search | 61.9% (`double_fast`) | 73.1% (`ZSTD_compressBlock_doubleFast`) |
| Sequences section | 26.0% | 17.1% |

In time per compression of the text at level 1: the search 8.7 ms against libzstd's 8.2; the
sequences section 5.0 ms against 2.6 (about 10 ns a sequence against 5); the literals 1.2 against
1.1; the rest (format's `Table::new`, `Coder::new`, `infos`, reading the descriptions back, copies
of the sections) 1.1 ms against 0.1.

### What is left

- **The sequences section** is the gap: 2.4 ms of the 6.3 that separate the compressions on the
  text at level 1. Per sequence it computes and checks three codes, finds three states and checks
  each against its word, and writes six fields and two words. The three FSE states and the writer's
  word live on the stack in the code that the Rattle compiler makes, so each state's chain from
  one sequence to the next goes through memory. Three variants changed nothing: one array of words
  for the three tables, the checks written out flat in the loop, and a `Coder` of 16- and 32-bit
  entries. libzstd's split into `ZSTD_seqToCodes` and `ZSTD_encodeSequences` may help the compiler
  more.
- **The per-block work**, 1 ms on the text: three of format's decoding tables, three coders and
  their `infos`, the descriptions read back, the bitstream compared byte by byte, and the section
  copied twice. Reserving the vectors' room ahead, and smaller zeroed buffers, gave nothing
  measurable.
- **Level 5 and up** are our hash chains, slower than libzstd's lazy searches, and on the text
  25.54% where libzstd's level 5 gives 24.80%.
- **Byte-exact output** is part 4.

## Stage 9: closing the gap at levels 1–4

The target was at most 1.10× libzstd's time at levels 1 and 3, on both inputs, as processes,
with the same output at every level and no contract changed. **It was not met**: this section said that the
text and the binary's level 1 were there, but the filter that ran libzstd read its input too slowly. Read
alike, this stage's levels take 1.13–1.21× libzstd's time (the table's last column). Every contract is as it was, the output of all 148
check inputs is the same at levels 1–9, and `bazel build //zstd/...` proves it all.

### Before and after

Like for like: our `compress` and the scratchpad's `zcat` filter (libzstd 1.4.8's
`ZSTD_compress`), run in turn, pinned to one core, best of 20; the ranges are two runs.

| Input | Level | libzstd | Before | After | After, read alike |
|---|---|---|---|---|---|
| 8 MB of text | 1 | 25.6–26.0 ms | 30.5–31.1 ms, 1.19–1.20× | 27.8–28.3 ms, 1.09× | **1.16–1.17×** |
| | 2 | 29.2–29.5 ms | 35.5–35.9 ms, 1.21–1.23× | 32.5–33.1 ms, 1.11–1.12× | 1.15× |
| | 3 | 35.0–36.4 ms | 42.3–43.0 ms, 1.18–1.21× | 38.7–39.6 ms, 1.09–1.11× | **1.13–1.14×** |
| | 4 | 37.4–39.5 ms | 44.6–46.1 ms, 1.17–1.19× | 40.5–42.9 ms, 1.09× | 1.12× |
| 3 MB of a binary | 1 | 10.0–10.7 ms | 12.3–12.9 ms, 1.21–1.23× | 11.0–11.9 ms, 1.10–1.12× | **1.18–1.19×** |
| | 2 | 11.3–12.2 ms | 13.5–14.3 ms, 1.17–1.19× | 12.4–13.1 ms, 1.07–1.10× | 1.17–1.19× |
| | 3 | 15.1–15.9 ms | 18.5–19.1 ms, 1.20–1.22× | 17.1–18.0 ms, 1.13× | **1.19–1.21×** |
| | 4 | 17.8–18.7 ms | 21.0–22.0 ms, 1.18× | 19.7–20.6 ms, 1.11× | 1.15× |

The last column is from 2026-12-23: the same levels in the build `phase1-start` (whose encoder is stage
11's), by the corrected `bench.py`, two runs of best of 21. The other columns' ratios are too favourable.

`bench.py --reps 15` after, with the slow filter: text 266 against 289 MB/s at level 1 (1.09×) and 194 against 209 at
level 3 (1.08×); the binary 260 against 285 (1.09×) and 176 against 204 (1.16×). The ratios are
stage 8's. The compression alone, timed in one process (best of 25): text level 1 22.5 → 20.1–20.5
ms against libzstd's 16.4; level 3 32.9 → 29.9 against 25.4; the binary 7.4 → 6.8 against 5.5,
and 13.0 → 12.1 against 9.9.

### What changed

1. **The sequences section without its read-back** (text level 1: 1.19× → 1.09×; level 3:
   1.19× → 1.11×; the binary: 1.22× → 1.15× and 1.23× → 1.17×).
   - `codings` finds each sequence's three codes once, before the backward pass, and packs them
     with the extra bits into two words (`specs.Coding`); it counts the codes on the way.
     `ll_code` and `ml_code` take the small table's guess, checked against format's tables, else
     `code`'s search.
   - `infos` gives each table 512 words, a state's `y`, bits, and baseline + 2^log + 4096 symbol
     (`specs.Info`), then the coders' two numbers per symbol. `lead` finds the state with them and
     checks it with one subtraction: `y + 4096 symbol − key` is below 2^bits only if the state is
     the symbol's and leads to `y` (`check-leads` in `proofs/Encode.antt`).
   - `encode` is the backward pass. Its invariant bounds what it writes (83 bits a sequence), so
     the buffer needs no check at run time.
   - `custom_section` reads the three descriptions once, with format's proved `description`, to
     make the tables, and puts the bitstream after them. `description-append`
     (`proofs/Stable.antt`, with the literals' `Stable` lemmas moved there) proves that a
     description reads the same whatever follows. Stage 8 read the whole section back and
     compared the values and the bytes.
2. **Per-block buffers of one size** (the binary at level 1: 1.14× → 1.10×, level 3: 1.18× →
   1.14×, level 4: 1.15× → 1.11×; the text within noise). A minor page fault costs about 1.2 µs
   here, and our process took 1,936 of them on the binary at level 1, where libzstd's took 1,253.
   Sampled by address (a perf software event), they came from the heap giving each new size of a
   block's vectors fresh pages in the first call: the bitstream's buffer was `n · 12 + 16` bytes,
   the codes' `n` words, each Huffman stream's `2 · len + 16` bytes, and the sections grew by
   doubling. A second call in the same process faulted only on its output. Now each has the same
   capacity every block (`with_capacity`, and `resize` for the zeroed ones), so a block reuses the
   last one's memory: 1,936 → 1,606 faults on the binary at level 1, 2,108 → 1,826 at level 3,
   3,167 → 2,955 on the text at level 1.

Tried and reverted, with no gain:
- the double-fast loop's no-match path in a function of its own, carrying only what it needs:
  35.2 ms against 29.7 on the text at level 3, since the text returns from it every few positions
  and `double_match` then loads again what it had;
- four tables of counts in `codings`, by turns, as libzstd's `HIST_countFast` does against a
  count waiting on the last store of the same code: 20.35 against 20.10 ms;
- four tables for the literals' histogram: the same time, as it was already about a cycle a byte,
  as libzstd's `HIST_count`;
- the frame's output reserved once: the same faults and time.

### Where the time goes now

Compression alone, sampled in one process:

| | Ours | libzstd |
|---|---|---|
| Text, level 1: search | 59.3%, 12.0 ms (`fast`) | 69.7%, 11.5 ms |
| sequences section | 24.0%, 4.85 ms (`encode` 3.1, `codings` 1.7) | 18.1%, 3.0 ms (`ZSTD_encodeSequences`, `ZSTD_seqToCodes`) |
| literals | 6.9%, 1.4 ms | 9.6%, 1.6 ms (`HIST_count`, `HUF_compress1X`, `HUF_buildCTable`) |
| the rest of each block | about 8%, 1.6 ms | about 2.5%, 0.4 ms |
| Binary, level 3: search | 70.6%, 8.6 ms (`double_fast`) | 74.9%, 7.4 ms |
| sequences section | 14.8%, 1.8 ms | 12.1%, 1.2 ms |

As processes, the binary at level 1 still takes 790 faults in user mode against libzstd's 438.
128 of them are `cli::read_input` copying the input through a buffer of its own (zlib's `cli`
crate, under `rattle/`); each output takes about 300 pages in both. (Since phase 4 `compress` has a
`read_input` of its own, whose buffer is large from the start.)

### What is left, and what only the compiler can fix

(Phase 1 tested this list. What it says of the register allocator is wrong: gcc makes our loop no faster
than the Rattle compiler does, [TUNING.md](TUNING.md). The checks of `Coder` are now proved away, and since
phase 4 so are the three checks of the search.)

- **The double-fast search on the binary**, 8.6 ms against 7.4, is the gap at level 3. Per
  position, its no-match path is about 45 instructions, 8 of them reloads from the stack (both
  tables' pointers, both shifts, the small table's key, `off1`, `lowest`) and one a store. libzstd's
  (gcc, the `mls = 5` copy in `libzstd.so.1`) is about 40, with 5 reloads: gcc spills too, but it
  has 15 registers where Rattle has 13, since r14 and r15 are reserved, and its allocator spills the
  values that the match path uses instead of those the no-match loop reads. Three checks that
  safety needs and libzstd omits add a few more (`off1 ≤ ip + 1`, `il < ip`, `is < ip`). Only the
  register allocator can fix this; moving the loop into a function of its own lost more (above).
- **The sequences section**, 1.85 ms more than libzstd on the text: `encode` takes about 95
  instructions a sequence, 10 of them reloads of spilled values (the codes' pointer four times, the
  writer's position and count, the counter) and 18 the three checks of the unproved `Coder`; the
  states' chains are as short as libzstd's. Without the checks, `Coder::new` would have to be
  proved. `codings` takes about 70 instructions a sequence against about 15 in `ZSTD_seqToCodes`: the
  checks of each code against format's tables, the packing, and spills.
- **The per-block work**, about 25 µs a block (1.6 ms over the text's 62): format's proved
  `Table::new` and `huffman::code`, whose tables the writers' proofs stand on, `Coder::new` (1,024
  words set and copied for each table), `table_infos`, and the descriptions read once.
- **Loop alignment**: Rattle doesn't align loop heads (in the proved `compress`,
  `double_fast`'s no-match loop starts at `0xb9c9` and `encode`'s at `0x102e7`); stage 8 saw code
  placement move the search by up to 5% from build to build, which is within these tables'
  ranges.

## Stage 10: libzstd's lazy searches

`lazy.rt` ports `ZSTD_compressBlock_lazy_generic` of libzstd 1.4.8 (`lib/compress/zstd_lazy.c`),
without dictionaries, at its depths of 0 (greedy), 1 (lazy) and 2 (lazy2), with both of its ways to
find the longest match: hash chains (`find`, `ZSTD_HcFindBestMatch_generic`) and binary trees
(`find_in_tree`, `ZSTD_BtFindBestMatch`, for btlazy2). `levels.rt` has libzstd's parameters for
levels 1 to 15. The program takes `-0` to `-15` (any higher number of two digits is 15). No contract
changed, and levels 1–4 write the same bytes as before on all 148 check inputs.

| Input | Greedy | Lazy | Lazy2 | Btlazy2 | Btlazy2 in place of libzstd's btopt or btultra |
|---|---|---|---|---|---|
| Over 256 KB | 5, 6 | 7 | 8–12 | 13–15 | |
| Up to 256 KB | 5 | 6, 7 | 8–10 | 11, 12 | 13–15 (12's parameters) |
| Up to 128 KB | 5 | 6 | 7–10 | 11, 12 | 13–15 (12's) |
| Up to 16 KB | | 5 | 6–8 | 9, 10 | 11–15 (10's) |

(Phase 2 changed levels 5 to 15 of `compress_level`; this stage's searches and parameters are now those of the
exact mode, and of levels 8 to 10.)

Three things aren't libzstd's: the last column; level 4 of inputs of up to 16 KB, and of 128 to 256
KB, which stays double fast, not greedy, since levels 1–4 were to keep their output; and inputs of
4 GiB or more, where levels 1–4 use our own hash chains, as before, and 13–15 use lazy2, since the
trees' indexes start again from 0 there.

### The same sequences

Compared block for block at levels 5 to 15, with what `ZSTD_compress` writes and with
`ZSTD_generateSequences`, on the 8 MB text and another, the 3 MB binary, a 20 MB mix (five to ten times the
window) and 36 slices in the three smaller size classes: wherever the strategy is one of those
ported, every block has the same sequences, 30,561,380 in all. In the last column's rows they
differ, and there the output is up to 5.3% longer than libzstd's (13–15 on inputs up to 256 KB).

### Ratio and speed

Ratio in % of the input, on `bench.py`'s two inputs. Time as processes, pinned to one core,
interleaved, libzstd's through the same kind of filter, which read its input about 1.6 to 2 ms too slowly on
the text and 0.6 to 0.8 ms on the binary (3–4% at level 5, under 1% from level 9 on the text); best of 21 for the text up to level 11 and the
binary up to level 10, else of 15. Repeats differ by a few percent, and by more at level 11: 1.02,
1.09, 1.11 and 1.20× on the text, and 1.03 to 1.17× on the binary.

| Level | Text: ratio, ours / libzstd | Text: time | Binary: ratio, ours / libzstd | Binary: time |
|---|---|---|---|---|
| 5 | 24.80 / 24.80 | 56.3 / 53.0 ms, 1.06× | 36.70 / 36.73 | 31.5 / 30.1 ms, 1.05× |
| 6 | 24.02 / 24.01 | 73.4 / 69.0 ms, 1.06× | 36.44 / 36.48 | 38.5 / 35.6 ms, 1.08× |
| 7 | 23.01 / 23.01 | 100.2 / 91.5 ms, 1.10× | 35.73 / 35.80 | 45.8 / 42.3 ms, 1.08× |
| 8 | 22.72 / 22.72 | 124.1 / 118.1 ms, 1.05× | 35.63 / 35.70 | 48.5 / 47.7 ms, 1.02× |
| 9 | 22.40 / 22.40 | 184.2 / 178.9 ms, 1.03× | 35.51 / 35.58 | 57.1 / 56.6 ms, 1.01× |
| 10 | 22.16 / 22.16 | 283.1 / 259.3 ms, 1.09× | 35.51 / 35.57 | 68.3 / 67.9 ms, 1.01× |
| 11 | 22.05 / 22.04 | 377.7 / 314.4 ms, 1.20× | 35.51 / 35.57 | 94.2 / 91.4 ms, 1.03× |
| 12 | 21.79 / 21.79 | 534.1 / 526.8 ms, 1.01× | 35.43 / 35.49 | 113.1 / 108.5 ms, 1.04× |
| 13 | 21.17 / 21.17 | 714.4 / 710.5 ms, 1.01× | 35.26 / 35.32 | 156.1 / 157.7 ms, 0.99× |
| 14 | 20.93 / 20.93 | 1006.4 / 1041.7 ms, 0.97× | 35.26 / 35.32 | 195.9 / 195.9 ms, 1.00× |
| 15 | 20.74 / 20.73 | 1268.2 / 1257.1 ms, 1.01× | 35.25 / 35.31 | 206.9 / 211.5 ms, 0.98× |

Our own hash chains, levels 5 to 9 until now, gave 25.54% in 79.3 ms on the text, where
level 5 is now better at both. On the binary they gave 36.35% in 33.1 to 34.2 ms, better at both than
level 6 is now; no level uses them for that, since the levels are to be libzstd's.

### The proofs

As in `fast.rt` until phase 4, nothing is proved of what the tables hold: a candidate from a table is checked at
run time to be before the position, and a match's length comes from counting its bytes, so `Repeats`
follows (`proofs/Lazy.antt`). The table lengths are a ghost invariant of `Tables`. In a tree,
libzstd doesn't compare the bytes that the tree's order says are the same, and that order isn't
proved, so `find_in_tree` counts the match that it found once more from its first byte. If that came
out shorter, there would be no match.

### What made it fast

Measured as cycles and as process times (the text here and below is another one of 8 MB of
sources), in this order:

- Passing the tables as one `&mut` struct, not as about 11 arguments on the stack: level 5 on the
  binary from 1.18–1.20× to 1.12×.
- Comparing the 4 bytes that end where a longer match would, not only the last one as libzstd does:
  the same candidates pass in the end, with as few mispredicted branches as libzstd.
- Counting a candidate's first 8 bytes in place, and the rest in a function of its own (`more`):
  level 8 from 1.09–1.11× libzstd's cycles to 1.03–1.05×.
- `TREE` as a const parameter, so that each search has its own copy of the loop, as libzstd's
  templates do: 1–3%.
- `find` inlined in the main loop but not in `better`: about 1%.

What gained nothing: simpler index arithmetic, putting the usual single position in the tables
outside the loop (slower), and touching the tables' pages in order first.

### What is left

- **The search** is most of the gap at level 7 on the binary, the slowest with level 6: 25.6 ms by
  the profile, against 22.3 for libzstd's. At level 5 on the text it took 24.7 ms against 22.8,
  before the last three steps above.
- **The sequences section** is the rest: at level 5 on the text 4.6 ms against 3.2.
- **Page faults**: ours takes about 900 more minor faults at levels 5–8 (on the binary at level 7,
  3,088 against 2,202) and 4,400 more at level 13. Their cost wasn't measured apart.
- **libzstd's optimal parsers** (btopt and up, `zstd_opt.c`) aren't ported: levels 13–15 of inputs
  up to 256 KB, and 11–15 up to 16 KB.

## Stage 11: a byte-exact mode

`encoder::exact(data, level, version)` gives the frame that this version of libzstd's one-shot `ZSTD_compress(dst, cap,
src, n, level)` writes, for a `cap` of at least `ZSTD_compressBound(n)`, or says why there is none.
That the frame decodes to the data, and how long it is at most, is proved. That it is libzstd's is
only tested. `compress_exact` gives the same frame, or `compress_level`'s where there is none, with
`compress_level`'s contract; `compress --exact=1.4.8` or `=1.5.7` writes that, and warns if it isn't libzstd's.

### Where it is exact

For 1.5.7 this was so until it got [the other levels](#levels-16-to-22-and-below-0), whose table is there. For 1.4.8 it still is:

| Input | Levels |
|---|---|
| Over 256 KB, below 3.5 GiB (3,758,096,384 bytes) | 0–15 |
| Over 16 KB, up to 256 KB | 0–12 |
| Up to 16 KB | 0–10 |

What follows was written for 1.4.8; [phase 6](#phase-6-libzstd-157) has what differs for 1.5.7.

Above these levels libzstd 1.4.8 uses its optimal parsers (btopt and up), which are only ported from 1.5.7. From 3.5 GiB
on it renumbers its tables (`ZSTD_window_correctOverflow`), which is only ported from 1.5.7 too. Exact means that
version and that call: other versions, the streaming API and the `zstd` command write other bytes.

### When it isn't reached

- **In the library**, `exact` returns `Err(NotPorted)` for the levels and sizes above, and
  `Err(Failed)` if a check of a section fails (since phase 5; before, of the whole frame), which would be a bug. `covers(level, size, version)` answers the
  first question beforehand.
- **From the program**, a warning on standard error. The output is still `compress_level`'s frame, and
  the exit status 0. For a level and size that aren't covered, it is

      compress: warning: --exact=1.4.8 doesn't cover level 14 for an input of 3 bytes. The output is a valid frame, but not libzstd's.

  if a check failed, it says that this is a bug in `compress`, and for `--exact` without a version or with another one, it names the two that are
  supported. If two arguments ask for a version, the second counts. The warning is written
  once all of the output is, and only if that went well. If it can't be written, as when standard error
  is closed or full, the output and the status stay the same. As for any program, if standard error is
  a pipe that is full and that nobody reads, the program waits.
- **From the frame**: `compress_level`'s frames always have a Window_Descriptor of 2^23
  (fifth byte with bit 5 clear, sixth byte 0x68). libzstd's have at most 2^22 at the levels covered, or
  none. `encoder::is_fallback` checks this. But since levels 16 to 22 were added it is no proof for 1.5.7, whose levels 17 to 19 write that Window_Descriptor too for inputs over 8 MiB; the tests go by the warning.

### What the program guarantees

Without `--exact`, what it did before: `compress/proofs/Guarantee.antt` has the claim, and
`without_exact` there shows that the exception below can't occur. With `--exact` or `--exact=...`, the last system call
may be a single write to standard error, and then all of the old claim (what it reads and writes, that
it never panics, its status) is of the calls before that one. The claim reads the program's arguments
(`asks_for_exact` in `compress/specs/`), of which only the two after its path count.

It is proved that a warning which begins with `compress: warning: --exact=1.4.8 doesn't cover level ` appears
only if the arguments ask for `1.4.8`, and for a level and size outside of the table above (`is_covered_at_1_4_8`); and so for `1.5.7`. The level is as the arguments name it, by `-LEVEL` or `--fast=N`, the last of them (`level_in`, `fast_in`). The table is written out again in
`compress`, since `encoder::covers` and `covers_fast` have no contract; if `exact` refused a level or size that the table
covers, the warning would be the one about a bug. The rest isn't proved: that there is a warning
whenever the frame isn't libzstd's, or what else it says.

`compress` has its own `write_output`, with the code of the one in zlib's `cli` crate and most of its
proof. The contract of `cli`'s doesn't say, once it has returned, that its calls were only reads and
writes, which the claim about the calls before the warning needs. Since phase 4 it also has its own
`read_input`, with the contract of `cli`'s and nearly its proof, and a larger first buffer.

### How it is made

Until phase 5 `exact.rt` built the frame with unproved code, decoded it with format's proved `decode` and compared.
Now the contract follows from what each writer promises (phase 5, below). The frame comes from:

- **the searches** of stages 8 and 10, still proved, with one difference. `compress_level` writes a
  match from the table as a repeat when its offset is a recent one; libzstd writes it as a new
  offset. The searches take this as a constant parameter, `EXACT`;
- **`exact.rt`**: the frame header, and each block as compressed, raw or RLE, from `zstd_compress.c`.
  A block that isn't kept as a compressed one leaves the offsets, tables and tree as they were, but
  the search's tables keep what they learnt;
- **`exact_huf.rt`**: the Literals_Section, from `zstd_compress_literals.c` and `huf_compress.c`;
- **`exact_fse.rt`**: the Sequences_Section, from `zstd_compress_sequences.c` and `fse_compress.c`.

The proofs were small then: `value_of`'s contract, the loops' measures and the bounds of the unproved code.

### Tests

`tests/exact.py` compares the program's bytes with libzstd's and names the first block that differs.
Its fixed inputs cover the size classes and the block size at their edges, tiny inputs, runs, random
and nearly random bytes, and blocks of all kinds in turn. `rare` adds inputs for branches that gcov, on
a build of libzstd, showed the others not to reach: 32,512 sequences or more in a block, RLE literals,
and all of `FSE_normalizeM2`.

It also checks the warning: the whole line for each input whose level isn't covered; none for a frame
that is libzstd's, or without `--exact`; and the same output and status with standard error closed,
full (`/dev/full`) or a broken pipe. No input is known that makes `exact` fail its check, so the
warning about a bug was seen only in a changed copy of the program.

All of these gave libzstd's bytes, without a fallback:

| Inputs | Frames |
|---|---|
| Fixed, at every level covered | 4,267 |
| Made up, 9 seeds | 60,687 |
| 20 MB, larger than the window, levels 1–15 | 30 |
| 3,758,096,383 bytes at level 1 and 2,500,000,000 at level 5 (by hand, not in the scripts) | 2 |

### Speed

Best process times against libzstd's, measured again on 2026-12-23 with the build `phase1-start` and
`tests/zprocess.c`; phase 5 (below) has since removed the difference. (The figures here before, 1.77× and 1.84× at level 1 and 1.57× and 1.61× at level 3,
used a filter that read libzstd's input too slowly.) Most of the difference is the decoding pass, about
17 ms for the text and 8 for the binary.

| Level | Text: `--exact` / libzstd | Binary: `--exact` / libzstd |
|---|---|---|
| 1 | 47.7 / 25.7 ms, 1.86× | 18.2 / 9.3 ms, 1.96× |
| 3 | 55.9 / 35.8 ms, 1.56× | 23.7 / 14.2 ms, 1.67× |
| 5 | 72.3 / 53.4 ms, 1.35× | 36.6 / 27.9 ms, 1.31× |
| 7 | 115.9 / 92.5 ms, 1.25× | 49.0 / 40.1 ms, 1.22× |
| 9 | 207.1 / 186.1 ms, 1.11× | 65.5 / 58.1 ms, 1.13× |
| 12 | 549.9 / 509.2 ms, 1.08× | 119.5 / 106.7 ms, 1.12× |
| 14 | 908.9 / 898.7 ms, 1.01× | 205.4 / 188.0 ms, 1.09× |

`compress_level` writes the same bytes as before at every level, and its times are within noise.

### What is left

- The optimal parsers (`zstd_opt.c`), and inputs of 3.5 GiB or more.
- Proving the frame's sections instead of decoding it: done in phase 5.

## A correction to the speeds of stages 6 to 11

`bench.py`, and the filters used beside it, ran libzstd through a small program that read its input into a
buffer that it doubled. That took it 1.6 ms more on the text and 0.6 ms more on the binary than
reading as our `compress` does, which has nothing to do with compressing. So the comparisons with libzstd
were too favourable to us, by 6% (text) and 7% (binary) at level 1, 4–5% at level 3, 3–4% at level 5, and little
above. Since 2026-12-23 `bench.py` uses `tests/zprocess.c`, which reads and writes as `compress` does.
Stages 9 to 11 were timed again and corrected in place. The builds of stages 6 to 8 are gone, so
their ratios stand as they were measured, and are too low by about that much. Our own times
were right all along.

## Phase 1: the same output in less time

[TUNING.md](TUNING.md) has the rules, every idea tried with its figures, and what is left. In short, at the
same level and over the ten kinds of development files:

| Level | Time over libzstd 1.4.8's, before | After |
|---|---|---|
| 1 | 1.33 | 1.10 |
| 3 | 1.31 | 1.11 |
| 5 | 1.18 | 1.08 |
| 7 | 1.12 | 1.06 |
| 9 | 1.07 | 1.03 |

For files up to 20 KB, level 1 went from 1.87 to 1.13.

On `bench.py`'s inputs (two runs, best of 21): the text went from 1.16–1.17× to 1.09× at level 1 and
from 1.13–1.14× to 1.08× at level 3, the binary from 1.18–1.19× to 1.12–1.14× and from 1.19–1.21× to 1.15×.

- **No decoder's tables in the encoder.** format's `spread` and `tree_weights` are enough: `states.rt`
  makes the FSE words from the distribution, and `codebook` the Huffman codes from the weights, both
  proved against the twins. The predefined tables are made only for the first block that uses them.
- **No check of an FSE state.** `Placed` (`proofs/Placing.antt`) proves that from each next state the tables
  find a state of the symbol that leads to it. What is left to check is made once a block: that each code
  that the block uses has states (`covered`).
- **The unproved builders** (`custom.rt`, `huffman.rt`) work on fixed arrays, and their results are still
  read back by proved code.
- **Small things:** literals copied 16 bytes at a time, tables of codes for short lengths, one branch
  less in `offset_value`.

## Phase 2: another output at levels 5 to 15

The rules, every idea tried with its figures, and the looks at validation are in [TUNING.md](TUNING.md). The levels of
`compress_level` after it ([phase 6](#phase-6-libzstd-157) changed levels 1 to 4 since, and [phase 7](#phase-7-levels-5-to-15-on-rows) 5 to 15):

| Level | Search | Parameters |
|---|---|---|
| 1, 2 | libzstd's fast | libzstd's |
| 3 (default), 4 | libzstd's double fast | libzstd's |
| 5, 6, 7, inputs over 256 KB | libzstd's lazy, lazy2, lazy2 | ours: tables of 2^18 entries, and 4, 4 and 8 tries |
| 5 to 7, smaller inputs, and 8 to 10 | libzstd's greedy, lazy or lazy2 | libzstd's |
| 11 to 15 | ours, `cheapest.rt` | ours: tables of 2^20 entries at most, and 4, 8, 16, 32 and 128 tries |

The window is never larger than libzstd's at the level. Inputs of 4 GiB or more have the levels that they had.

- **The cheapest way** (`cheapest.rt`). Going forward, it keeps the cheapest way to reach each of the next bytes (up
  to 4,096), by the estimated bits of literals, lengths and offsets from what was written before, plus 4 bits a
  sequence for the decoder's time. At a byte it tries the three recent offsets, the last position with the same
  4 bytes, and a chain of those with the same 7. The idea is libzstd's optimal parsers', but it isn't a port. Only
  bounds and termination are proved of all that; `cheapest` counts each match again before it writes it, which
  is all that the proof of `Executes` needs (`proofs/Cheapest.antt`).
- **Positions ahead** (`lazy.rt`). Unless `EXACT` (with it too since phase 5), `find` puts up to 128 positions in the tables at once, so that the
  processor loads their entries side by side. Levels 5–10 write the same bytes for that but for a few links that
  are overwritten sooner (0.03% at most in a kind), in 6–9% less time.

Time over libzstd 1.4.8's same level, and size over phase 1's (development files, by kind and then overall):

| Level | Time before | Time after | Size over before |
|---|---|---|---|
| 5 | 1.080 | 1.081 | 0.982 |
| 6 | 1.071 | 1.032 | 0.984 |
| 7 | 1.058 | 0.985 | 0.995 |
| 8 | 1.033 | 0.941 | 1.000 |
| 9 | 1.033 | 0.951 | 1.000 |
| 10 | 1.046 | 0.968 | 1.000 |
| 11 | 0.966 | 1.048 | 0.989 |
| 12 | 0.928 | 0.898 | 0.984 |
| 13 | 0.771 | 0.665 | 0.988 |
| 14 | 0.663 | 0.595 | 0.986 |
| 15 | 0.593 | 0.626 | 0.982 |

These are averages: logs take 1.5 to 2.2 times as long as before at levels 11 to 15 (one file 3.3 times at level 11), for 2.5–4% less output, and one 64 KB
piece of a SQLite file is 8–10% larger. Decompression is 1–3% slower at levels 11–15 on
average, and 6–9% on databases, numbers and x86 code, and faster at levels 5 to 7.

## Phase 3: levels 1 to 4 in less time

The output is the same byte for byte. [TUNING.md](TUNING.md) has the figures, a table that accounts for the gap, and
every idea tried.

- **The searches write into `Slots`** (`fast.rt`): room for a whole block, not initialized, so that no write tests for room or
  moves a length in memory. `proofs/Slots.antt` and `Kept` (`proofs/Invariants.antt`) say that the first slots hold what was written.
- **Nothing is copied on the way out** (`lib.rt`): a block appends itself to the output, and its bitstreams are made in one buffer,
  `room`, that is cleared once for the whole input.
- **A profile** (`compress/profile.txt`): how often each block of code ran, which decides what the compiler
  keeps in registers. It needs `whole_program = True`, since the functions have other shapes without it. Neither
  touches the theorem. When `encoder/src` changes much, remake it:
  `zstd/tests/profile/make.sh NEW`, and then `zstd/tests/profile/merge.py zstd/compress/profile.txt NEW`, which keeps the old counts of what hasn't changed. A stale one costs only speed.

## Phase 4: levels 1 to 4, with less work at run time

[TUNING.md](TUNING.md) has the figures, every idea tried and what is left.

- **What the tables hold is proved** (`specs.Below`, `proofs/Earlier.antt`): every entry of `fast`'s and `double_fast`'s tables is 0 or
  below the position searched. Until then the test `m < ip` was itself the proof that a candidate can be read, and one that failed it would
  have been passed over. Now no candidate is tested for that, and its bytes are compared before anything is known of it, which leaves one branch where there were two or three. Most
  of the gain comes from this order. The test `m > lowest` stays: it says which matches libzstd takes, and has nothing to do with safety.
- **Two recent offsets in place of three** (`fast.rt`, `specs.Known`): the searches of levels 1 to 4 write a match from a table as a new offset, even
  if it is at a recent one, as libzstd does. Then their two offsets are the decoder's first two, and the third only appears in the proof: whatever it is before, there
  is one after. `levels::search`, `compressed` and `block` say so for every triple `real` of which `rep` is what is known. This changes the output of levels 1 to 4.
- **Sections go straight into the output** (`literals.rt`, `sequences.rt`, `lib.rt`), after 3 bytes for the Block_Header, which is filled in last. If the block turns out to be too long the output is cut back.
- **Short lengths' codes** are a word each in a table (`codes.rt`), with their extra bits.
- **The program** (`compress/src/main.rt`) reads into a buffer of 256 MB of address space, of which only what is used is ever touched, and leaves the input to the system at its end.

## Phase 5: `--exact`, without decoding what it wrote

[TUNING.md](TUNING.md) has the figures. `exact` decoded each frame that it made, with format's proved `decode`, and compared; that was nearly
all of its extra time. Now each writer promises what the decoder makes of its bytes, and `proofs/Exact.antt` puts that together.
What is chosen (the table modes, Huffman lengths, costs) is still unproved, and so is that it is libzstd's choice.

- **What the decoder holds goes from block to block.** A block may use the tree or a table of an earlier one (Treeless_Literals_Block,
  Repeat_Mode). `Entropy` in `exact.rt` has what the encoder knows of them, `none` for nothing (`specs.Held`, `HeldTables`), and
  `specs.ExactStep` says what a block makes of a decoder's state of which that is true. Raw and RLE blocks, and a block that is
  given up, leave it as it is.
- **`exact_fse.rt` and `exact_huf.rt`** write their bitstreams with the proved `sequences::encode` and `literals::stream`. A description of a table
  or tree is still read back once, by format's `description` or `tree_weights`; that is the only check at run time of what was written.
- **The smaller frames of libzstd** (`proofs/Room.antt`, `Open.antt`): a frame that is one segment of less than 128 KiB has a smaller
  Block_Maximum_Size, so what runs with 128 KiB of room is shown to run with less if it fits. Each kind of header has a lemma.
- **Positions ahead for `EXACT` too** (`lazy.rt`). `find` keeps the links that the positions ahead took the place of (`lost`, 128 of them),
  follows them where libzstd's chain still has them, and `skip` takes the positions back that libzstd never puts in.
  So the candidates are the same ones. That is tested, not proved, as for the rest of the search.

`Inexact::Failed` is still there, for the checks above (and for sizes that libzstd would refuse). No input is known that reaches it, but that none
does isn't proved.

## Phase 6: libzstd 1.5.7

1.5.7 writes other bytes than 1.4.8 (only 3 to 23 of our 62 development files come out the same, by level), so `--exact` takes the version. [TUNING.md](TUNING.md) has the
measurements of the other half of the phase, `compress_level` against 1.5.7.

### `--exact=1.5.7`

What differs from 1.4.8, and where it is ported to (the searches of [levels 5 to 15](#levels-5-to-15) came later):

- **The searches** (`fast157.rt`): `ZSTD_compressBlock_fast_noDict_generic` and `ZSTD_compressBlock_doubleFast_noDict_generic`. Their contracts are those of `fast.rt`'s
  searches, and proved: the sequences give the bytes back, whatever the tables hold.
- **Blocks shorter than 128 KiB** (`presplit.rt`, from `zstd_preSplit.c`). A full block may end early if at least 3 bytes were saved so far. `fast` compares
  the bytes' counts at the borders and in the middle (32, 64 or 96 KiB); the others compare each 8 KiB with those before, by a sample: double fast of each
  43rd byte, greedy and lazy of each 11th pair of bytes, lazy2 and btlazy2 of each 5th.
  Of the place it is proved only that it is within the block. The frame's bound (`specs.stored_size`, 3 bytes for each 128 KiB) still holds, since the header of the block
  that is added is paid for by the savings: that is the frame's invariant in `proofs/Exact.antt`.
- **Literals** (`exact_huf.rt`): a look at the first and last 4 KiB before 40,960 or more of them are counted, where there are 20 for each sequence;
  and `HUF_sort` puts bytes that are as frequent as each other in another order, which quicksort leaves where a bucket has more than 8.
- **Sequences** (`exact_fse.rt`): the rule against sections that decoders up to 1.3.4 misread counts fewer bytes.
- **Parameters** (`LIBZSTD_157` in `levels.rt`): level 4 is greedy up to 16 KB and for 128 to 256 KB.

As before, what is written is proved to decode, and that it is libzstd's is only tested. `tests/exact.py` has inputs for the new branches (`splits`), found with gcov on
a build of 1.5.7. The raw block that the last rule makes of a section under 4 bytes is reached by lazy searches only (`last_repeats` in `tests/exact.py`): when all sequences
are repeats and the literal lengths are 1, 1, …, 1, 0. In 1.4.8, which counts more bytes, it would take a match of 3 bytes, which none of its ported searches finds.

### Levels 5 to 15

`lazy157.rt` is `ZSTD_compressBlock_lazy_generic` with the three ways to find a match, one `Finder` for all; `lazy::<N>` is compiled for each of its widths:

- **Rows** (`in_rows`, widths 16, 32, 64 by the search log; greedy, lazy and lazy2 over 16 KB). The hash gives a row and a tag of 8 bits. A row is a circle that is filled
  downwards; its place 0 holds no position, and that place's tag is where the circle's newest entry is. `hits` compares all tags at once, and the mask, turned to start at the newest, is followed
  up to `tries` entries. The hash has 1.5.7's salt of a context's first frame.
- **Hash chains** (`in_chains`, width 1): the same up to 16 KB.
- **Trees** (width 2, btlazy2): 1.4.8's, in `lazy.rt`. One difference: its mark for "unsorted" is also the index of position 0 in 1.4.8, but of none in 1.5.7 (`Tables::unsorted`).

Lazy skipping: a search that found nothing for so long that it steps by more than 8 stops putting the positions between in the tables (`skipping`). And after a
match of more than 384 bytes only its first 96 and last 32 positions go in the rows; at the start of a block, at most the last 192 of those far behind (`start`).
libzstd's cache of hashes changes no output and isn't ported. In place of its prefetch, `fetch` writes a 0 to the unused place of the row 8 positions ahead. (Phase 8, below, has a real one for large tables.)

**What the proofs rest on.** The `Finder`'s invariant is that its tables have the sizes that its logs say, and that each entry is a position plus 1 that is at most `next`
(`specs.Below`), with `next` at most the position searched. So a candidate lies before it, and its bytes are read without a test. Nothing is claimed of tags and hashes: they are hints, and `count_first` counts
each match in the data. That `next` isn't past the block's start is tested once for each block (`search` in `levels.rt`). Of the split it is proved only that it is a block's size. The rest
(skipping, tie-breaks, parameters, salt) could be wrong and the frame would still decode: only the tests say that it is libzstd's.

An `as` that narrows is an obligation, and the build without proofs assumes that it holds: `h as u8` for `h % 256` gave wrong frames there until the proofs were run.

### Levels 16 to 22 and below 0

btopt, btultra and btultra2 start at level 16 over 256 KB, at 13 from 16 KB on, and at 11 up to 16 KB. The search gives Offset_Values and lengths, and nothing of it is trusted:

- **The parser** (`opt157.rt`): `ZSTD_compressBlock_opt_generic` with its statistics (`Stats`, kept from block to block) and prices in 1/256 bit. `plan` is one
  turn of its loop, over at most 4,096 bytes, and `way_back` reads its sequences off. btultra2 looks at its first block twice, the first time for the statistics only.
  In libzstd's code, `if (lastStretch.litlen > 0) {…} {…}` has no `else` between the blocks, and so does the port. Prices are looked up in tables for short lengths, which changes no choice.
- **The trees** (`update`, `all_matches`): each position's matches, each longer than the one before; and for a minimum of 3 bytes, a table with the last position of each hash of 3 bytes.
- **Long-distance matches** (`ldm157.rt`), for a window log of 27, which is level 22 for inputs of more than 2^26 bytes, and nothing else: `ZSTD_ldm_generateSequences` makes them for each block before its search,
  and the parser gets the one that covers a position among its candidates. `ZSTD_ldm_gear_reset` computes a hash and doesn't keep it, so 1.5.7 starts each jump with the old one; and the splits that were
  found in the batch before a jump, but lie in it, are dropped. The port does both.
- **Blocks split after the search** (`postsplit.rt`), for a window of 2^17 bytes or more, so inputs of more than 64 KiB: 300 sequences or more are halved, and the halves again, as long as the estimated sizes
  (`guess` in `exact_huf.rt` and `exact_fse.rt`) say that it is worth it. A part may be written raw, though it had sequences. Then the decoder's recent offsets aren't the search's any more, and a repeat in a later part may have to be written as a new offset.
  `replay` follows both.
- **Parameters**: `LIBZSTD_157`, all 22 rows for the 4 size classes, adjusted to the size: the window log is at most that of the size (rounded up), the hash log at most 1 more, the tree's log too.
- **Negative levels** (`exact_fast`, `--fast=N`): the fast search with row 0 of the size's class and a first step of N + 1, and literals always raw. Below -131072 they are that one. `fast157::fast::<LEAPS>` is compiled apart for them, since a step that isn't a
  constant cost levels 1 and 2 of `--exact=1.5.7` 2 to 3% of their time.

**What the proofs rest on.** `replay` (`replay.rt`, `proofs/Replay.antt`) goes over the sequences: it finds each offset, counts the match in the data, and gives the sequences and literals with the proof that they give the bytes back from the decoder's
recent offsets (`Executes`). If one weren't a match it would return none, and `exact` fails (`Inexact::Failed`). So of `opt157.rt`, `ldm157.rt` and `postsplit.rt` it is proved only that they end and stay in bounds: their tables keep their sizes, and no index leaves them. The rest is as at the other levels: the writers' promises, block by block (`exact-part-run-requires`, `exact-parsed-blocks-*` in `proofs/Exact.antt`).

**The size.** libzstd's rule for early ends of blocks (3 bytes saved before) covers `presplit.rt`'s blocks, but `postsplit.rt`'s are split by estimate alone, so nothing there says that their headers are paid for. `parsed` in `exact.rt` compares the frame's size with
`stored_size` at the end, once, and fails if it is larger. No input is known that is.

**`sequences.rt`** is shared with `compress_level`. A window of 2^25 bytes and more has Offset_Codes 25 to 27, so `of_code` goes to 2^28, and `specs.Coding`, an internal contract, says at most 27 where it said 24.
Where the extra bits don't fit in the word, `encode` now empties it twice, in a function of its own (`spill`), without which blocks took 1% longer at the old levels.

**Coverage** of `--exact=1.5.7` (`is_covered_at_1_5_7` in `compress/specs`):

| Levels | Inputs |
|---|---|
| below 0 (`--fast=N`), 0 to 22 | all |
| 23 to 99 | none, though libzstd takes them for 22 |

### `compress_level`

Levels 1 to 4 keep our form of 1.4.8's searches, which was faster than 1.5.7's, but have parameters of our own (`FASTER` in `levels.rt`), put two more positions in
double fast's long table (`EXACT` turns that off for 1.4.8), and leave literals raw that promise little (`quick` in `literals.rt`). Levels 5 to 15 write the bytes they did.

### Tests

| `tests/exact.py`, all with libzstd's bytes, after levels 5 to 15 | 1.4.8 | 1.5.7 |
|---|---|---|
| Fixed inputs | 5,796 frames | 5,796 |
| Made up, 2 seeds of 3,000 inputs | 14,335 | 14,335 |
| Larger than the window | 30 | 30 |

After all levels of 1.5.7 (`exact157-full`), again with no difference: `--exact=1.5.7` at -131072, -300, -20, -3 to 22 for 19,520 frames of the fixed inputs, 29,032 made up ones of seed 90210,
56 larger than the window, and 15 of 64 to 150 MB (`--huge`), of which 7 are at level 22, on both sides of 2^26 bytes; and the 62 development files at 29 levels.
By hand, the largest inputs covered (zeros, then 30 MB of text and programs), at levels 19 and 22, and 18 and -1, are the same too.
gcov on a build of 1.5.7, with these inputs, says what of the code ported here they don't reach. All of it looks unreachable from `ZSTD_compress`, by reading:

- `zstd_opt.c`: the literals or the match of a long-distance sequence that go past the block's end (969–972, 983–984), as each block has sequences of its own; a last stretch without a match (1423–1424); a full list of matches (the last test in 1011).
- `zstd_ldm.c`: a candidate whose hash and 32 more bits agree but that is shorter than 32 bytes (449), which would take a collision in XXH64; a full list of sequences (479).
- `zstd_compress.c`: errors, dictionaries (`FSE_repeat_valid`), and the index reduction, which [`tests/renumber.py`](#inputs-of-any-size) reaches. If `HUF_writeCTable` failed in an estimate of a part's size, libzstd would fail; `guess` says "don't split". That is a difference, though no input is known that gets there.

The repeats that are written out after a raw part (4087–4088) were not reached by any input until `raw_parts` in `tests/exact.py` was made for them.

## Inputs of any size

libzstd's tables hold indexes of 32 bits. So before a block whose end has an index over 3500 MiB (`ZSTD_CURRENT_MAX`), libzstd 1.5.7 lowers them all. `--exact=1.5.7` does the same since the build `exact157-large`.

**What libzstd does.** `ZSTD_overflowCorrectIfNeeded` runs once for each block, after its size is chosen.

- An index is the position plus 2, and at btultra2's levels plus the length of the first block too, as that is gone over twice.
- The new index of the block's start is `(index mod 2^cycleLog) + (max(2^cycleLog, 2) if that is below 2) + max(2^windowLog, 2^cycleLog)`, where cycleLog is the chain log, less 1 from btlazy2 on. All indexes fall by the difference.
- `ZSTD_reduceIndex` takes it from the hash table, the chain table or trees (not for `fast`, nor with rows, which have none) and the table for 3 bytes: an entry below the difference plus 2 becomes 0. btlazy2 keeps its mark for "unsorted". `nextToUpdate` falls too, to 0 at least.
- The long-distance table has a window of its own, which `ZSTD_ldm_generateSequences` corrects by chunks of 1 MiB, of which each block is one, with a cycleLog of 0; there an entry below the difference becomes 0.
- Hash chains of greedy to lazy2, which libzstd uses for windows up to 2^14 bytes only, never get there, since such a window means an input that small. `Finder::lower` lowers them all the same, and no test can compare that.
- Nothing else depends on such a size: `ZSTD_compress` gives the whole input to one call. The header has 8 bytes for the size from 2^32 - 1 on, as it had here. `ZSTD_MAX_INPUT_SIZE` is over 2^63, more than a slice can have.

**Here** (`renumber.rt`, `Matcher::renumber`, `Far::find`) the tables' positions are counted from `Matcher::from`, which moves up as libzstd's `base` does. The searches get the input from that byte on, up to the block's end. So they are
the same code with the same contracts as before, they never see a position of 2^32, and the only cost below the limit is a comparison for each block. Our entries are 1 or 2 less than libzstd's indexes, so an ordinary subtraction that stops at 0 clears those that libzstd
clears, or one that is out of the window anyway. The limit, the largest window and the one that turns long-distance matching on are parameters (`Limits`) of `exact_limited`, for the tests; `exact` and `exact_fast` give libzstd's own (`LIMITS`), and what is proved is proved for any.

**Proved** (`proofs/Renumber.antt`): that lowered tables hold only earlier positions (`Below`), and that sequences which give a block from the part of the input after `from` give it from the whole input too (`executes-in`). With these, `decodes` and `short` hold with no
bound on the size, and the public contracts are as they were. `levels::search_exact` has `search`'s contract. That the frames are libzstd's is tested, not proved, as before. `renumber` leaves everything as it is where its arithmetic would not work out (a limit lower than the window
and two blocks); with `LIMITS` that can't happen, which isn't proved.

**Tests.** `tests/renumber.py` builds a copy of 1.5.7 with those three constants in variables, and lowers them, so that inputs of some MB are corrected many times. `--often` compares with libzstd's own test build, `ZSTD_WINDOW_OVERFLOW_CORRECT_FREQUENTLY`, too, which corrects at other moments. libzstd's
frames are the same with it: a correction isn't meant to show in the output. So these tests say that ours loses nothing, but they would hardly notice one that comes a block early or late. `tests/exact.py --large` has the real limits.

| All with libzstd's bytes | Frames | Corrections |
|---|---|---|
| `renumber.py`, 26 levels of all strategies, seed 2 (12 inputs a level) and 101 (25), with `--often` | 324 + 675 | 2,171 + 4,130, and 142 + 277 in the long-distance table |
| `renumber.py --wide`, seed 9: libzstd's own windows | 11 | 47, and 5 there |
| `exact.py --large`: levels -100, -1 and 1 to 22 past the limit; 1, 3, 7, 9, 13, 16, 18, 19 and 22 at the last size without a correction and the first with one; 1 and 3 from 2^32 - 2 to 2^32 bytes; 9, 15, 17 and 22 past 2^32; 1, 3, 5 and 9 at 7.4 GB, which is corrected twice | 60 | 1 in each past the limit, 2 at 7.4 GB (by the formula, not counted) |

Each of the large frames was decoded by our `decompress` and by libzstd 1.4.8, and compared with the input. Of 14 breaks of the port, made one at a time (a table left as it is, a wrong cycle or window, an entry lowered by 1 too much), `renumber.py` noticed 13. The other was
the chain of `Finder::lower`, which can't get there.

**Time.** Below the limit there is no difference from `exact157-full` that is larger than the noise, with a new `profile.txt`; with the old one, `--exact=1.5.7` took up to 1% longer.

On varied data, as processes from a file to a file, the better of 2 runs, and the peak of memory:

| Input | Level | `exact157-large` | libzstd 1.5.7 |
|---|---|---|---|
| 3.6 GB (no correction) | 1 | 13.5 s, 5.3 GB (`exact157-full`: 12.7 s; in 8 more rounds in turn, both 12.2 s) | 11.3 s, 4.6 GB |
| 4.5 GB | 1 | 18.0 s, 9.7 GB | 13.9 s, 5.8 GB |
| 7.4 GB | 1 | 27.4 s, 10.6 GB | 23.1 s, 9.5 GB |
| 4.5 GB | 3 | 23.3 s, 9.5 GB | 18.8 s, 5.6 GB |
| 7.4 GB | 3 | 35.8 s, 10.3 GB | 30.6 s, 9.1 GB |

What we take more for 4.5 GB is the reading: the buffer of zlib's `cli` crate is copied when it grows, and there is a moment with two of 4 GB. `exact157-full` without `--exact` has the same peak there.

`exact.py --large` takes 75 minutes, a third of them for level 15 at 2^32 bytes, and 20 GB of disk.

## Phase 7: levels 5 to 15 on rows

[TUNING.md](TUNING.md) has the figures, every idea tried and what is left. The levels from 5 on, whatever the input's size up to 2^64 (10 to 14 have other rows since [phase 12](#phase-12-smaller-files-at-levels-9-to-15)):

| Level | Up to 256 KB | Over 256 KB |
|---|---|---|
| 5, 6, 7 | libzstd's greedy, lazy or lazy2 on chains, its parameters | lazy, lazy2, lazy2 on rows: 2^18, 2^18 and 2^19 positions, 16 to a row, 16 tried |
| 8, 9 | the same | lazy2 on rows: 2^20 positions, 16 and then 32 to a row, all tried |
| 10 | the same | the cheapest way: 2^19 positions, 16 to a row, 8 tried, `skip` 4 bits |
| 11, 12 | the cheapest way: 2^20 positions at most, 16 to a row, all tried, `skip` 4 and 2 bits | the same |
| 13, 14, 15 | the cheapest way: 2^20, 2^20 and 2^21 positions at most, 32 to a row, all tried, `skip` 2, 0 and 0 bits | the same |

The window is at most 2^22 bytes. `skip` is how much dearer the next byte has to be than this one for matches to be looked for here.

- **Rows** (`rows.rt`). Where a chain leads from candidate to candidate, each a wait for memory, a row has the last 8, 16 or 32 positions with a hash side by side, each with 8 more bits of its hash, in a word of 32 bits. One
  subtraction of vectors gives how far back they all are, and which have the tag. The word holds 24 bits of the position, more than the window has, so inputs of 4 GiB and more need nothing special. In place of a prefetch, the place of the oldest
  position is cleared as soon as the hash is known, 32 positions ahead (and since phase 8 the first line of a row of 32 positions is asked for too).
- **What is proved.** Of the rows only that they keep their size. A distance from them is tested to be at least 1 and within the input and the window, which is all that reading the bytes needs, and each match is counted from its first byte
  (`rows::find`; its contract is `lazy::find`'s). `rows::lazy` is then proved like `lazy::lazy` (`proofs/Rows.antt`), and `cheapest` as before. So `compress_level` has the contract that it had: the frame decodes to the data, and is no longer than `stored_size`.
  Which match is chosen, that the levels are ordered, and the speed are measured, not proved.
- **Early ends of blocks** (`presplit.rt`; from level 9 on, [phase 12](#phase-12-smaller-files-at-levels-9-to-15) replaced this). From level 5, a full block may end at a multiple of 8 KiB where the bytes change, by 1.5.7's sampling for double fast. The header of the block that is split off must fit in what was saved so far
  (`out.len() + 3 <= start`), so the bound on the size holds as it did.
- **`least`** (`lazy.rt`): once a match is found, the next search looks only for those long enough to replace it. The same bytes, a little sooner, in `--exact=1.4.8` too.

## Phase 8: a prefetch in assembly

The same bytes at every level, in less time where the tables are larger than the processor's caches. [TUNING.md](TUNING.md) has the figures and all that was tried. Rattle's only prefetch is an instruction of an `asm fn`, which is
never inlined, and whose stack arguments are copied once more; so each of these does the work of a whole loop or of three prefetches, and takes many numbers in one array:

- **`ahead`** (`rows.rt`, rows of 32 positions: levels 9 and 13 to 15 over 256 KB, 13 to 15 below): the loop that hashes the next positions and clears the last place of each one's row, with a prefetch of the row's first line. (Since phase 9 it clears nothing, and asks for both lines.)
- **`advance`** (`lazy157.rt`, tables of more than 2^19 entries): puts the positions before the one searched in the rows, and asks for the row 8 positions after each. The const generic `FAR` chooses between it and the old `fill` and `fetch`, once for each block: a test inside the search cost small inputs 2 to 5%.
- **`ask`** (`lazy.rt`, tables of more than 2^19 entries): for the binary trees of btlazy2 (`lazy.rt`) and of the optimal parsers (`opt157.rt`), the hash table's entry for the position 8 later, and for the one 4 later the first node and the first bytes. It changes nothing.

Also `push8` (`rows.rt`): in a gap of 16 positions or more, 8 positions side by side with the same hash go in their row at once, as in a run of one byte.

**What is proved.** Of `ahead` and `advance`, that the machine code makes exactly what their contracts say, which is what the loops before did; it stays in the tables and the data, and keeps the caller's registers (`proofs/Ahead.antt`, `proofs/Advance.antt`). Of `ask`, that it reads
only what is there and writes nothing (`proofs/Ask.antt`). A prefetch itself needs no proof: in Rattle's model of the processor it does nothing at any address. This adds nothing to trust beyond that model. An `asm fn` with `shrx` is for
`x86-64-v3`, which the compressor needed before too. That the output is the same as before is tested, not proved; that it decodes to the data is proved as before.

An unproved build runs an `asm fn`'s Rust-like body instead of its machine code, so `tests/loop` is a proved build now, or its times would be of something else.

## Phase 9: the key by the price of a literal

The searches of levels 1 to 9 find candidates by a hash of the next few bytes, and how many bytes is a choice: a hash of 4 finds more, a hash of 7 finds long matches sooner. Which is better depends on the data, and one number tells it well: what a literal has cost so far, in bits. Over 256 KB, `Matcher::priced`
(`levels.rt`) works it out after each block from the size of its literals section, in a mean that forgets, and chooses the next block's key (`key_at`); before the first block, `Matcher::sample` counts the values in 2 KB of the data.

| A literal costs | Level 1 | Level 2 | Levels 3 and 4 (short hash) | Levels 5 to 9 |
|---|---|---|---|---|
| over 6.5 bits: machine code, pictures, most numbers and databases | 6 bytes | 6 | 4 | 4 |
| in between | 7 | 6 (7 below 5.2 bits) | 5 (6 below 5.2 bits) | 6 |
| under 4.3 bits: logs, tables, DNA | 8 | 7 | 7 | 7 |

- **When the key changes**, the rows get their last 128 KiB of positions again (`Rows::rekey`). The tables of the fast searches stay as they are: what they hold is still before the block, which is all that is proved of them, and a candidate is compared before it is used.
- **`ahead`** (phase 8) takes the key as an argument, and asks for both lines of a row of 32 positions in place of clearing its last place. Its contract is now about the hashes only.
- **What is proved** is what was: the contracts of `compress_level` and of the searches are the same. That the key is a good one is measured, in [TUNING.md](TUNING.md).
- `--exact` doesn't adapt, and writes the same bytes as before.

## Phase 10: fewer page faults

The kernel gives a page of a new table at the first access to it. If that is a store, it is one fault. If it is a load, the page is a shared one of zeros, and the first store to it is a second fault, some 0.7 µs each here. A search loads from its tables before it stores, so each table cost two
faults for every 4 KB. `fresh::zeros` (`encoder/src/fresh.rt`) makes a table of zeros and stores a 0 in each of its pages; its contract is that the table is `replicate n 0`, as before, which `proofs/Fresh.antt` proves. The tables of the fast searches, of the chains and trees (`lazy.rt`), of
1.5.7's rows and chains (`lazy157.rt`), and the rows of 32 positions (levels 9 and 13 to 15) are made so. Rows of 8 and 16 aren't: `look` stores in them first.

- **What was slow**: phase 9 had taken out the 0 that `ahead` wrote to each row, and with it the store that came first: 1000 faults more at level 9, 0.7 ms, or 11 to 12% of the time on average on files of 256 KB to 4 MB that gained nothing by phase 9.
- **What it costs**: inputs that touch few pages of their tables, such as one byte repeated, pay for all: up to 2 ms at level 9 and above, up to 0.4 ms below.
- The bytes are the same at every level and mode.

## Phase 11: levels 16 to 22

`compress_level` and `compress -LEVEL` went up to 15, and only `--exact=1.5.7` had more. The blocks of the new levels are written as the exact mode writes them (`exact.rt`: split after the search, tables and trees of earlier blocks used again), by
the same proofs: `replay.rt` counts each match of a search again, so that of the searches themselves only the bounds and the end are proved. If one of these checks failed, which would be a bug, the frame would be level 15's.

| Level | Search | Window |
|---|---|---|
| 16 | level 15's, `cheapest.rt` | 4 MB |
| 17 | `deep.rt` on rows of 32 positions, each block once | 8 MB |
| 18, 19 | libzstd 1.5.7's btultra2 (`opt157.rt`), with 2^4 and 2^5 candidates instead of 2^7 | 8 MB |
| 20, 21, 22 | `deep.rt` on binary trees with 2^5, 2^6 and 2^7 candidates, each block 2, 2 and 3 times | 32, 64 and 128 MB |

`deep.rt` is an optimal parser of our own. It keeps two cheapest ways to each byte, one that ends with a match and one that ends with a literal, since what may follow differs. It keeps the matches that it has found, so that a block can be searched again with the
prices that the first search led to.

On the 20 development files of 0.35 to 6 MB, over libzstd 1.5.7's level 16, geometric means over kinds; pinned, best of two rounds (before [huge pages](#phase-13-huge-pages), which took our levels 16, 19 and 22 to 0.82, 0.82 and 0.91 of their time on 8 files):

| Level | Size: ours | libzstd's | Time: ours | libzstd's | `--exact=1.5.7`'s | Our score |
|---|---|---|---|---|---|---|
| 15 | 0.988 | 1.019 | 0.41 | 0.49 | – | 0.989 |
| 16 | 0.981 | 1.000 | 0.45 | 1.00 | 0.88 | 0.986 |
| 17 | 0.967 | 0.983 | 0.84 | 1.10 | 1.00 | 0.988 |
| 18 | 0.953 | 0.970 | 1.43 | 1.54 | 1.28 | 0.990 |
| 19 | 0.9496 | 0.9499 | 1.52 | 2.26 | 1.56 | 0.989 |
| 20 | 0.9483 | 0.9499 | 2.05 | 2.23 | 1.58 | 0.995 |
| 21 | 0.9479 | 0.9494 | 2.10 | 2.43 | 1.60 | 0.995 |
| 22 | 0.9476 | 0.9494 | 2.59 | 2.70 | 1.72 | 0.997 |

The score is over the hull of libzstd's levels 9, 12, 13 and 15 to 22. So levels 16 and 17 fill what was a gap, and 20 to 22 save 0.1 to 0.2% more than `--exact=1.5.7`'s, which is quicker. These files were used to choose the levels. On 78 new ones (`validation4`, one look on 2026-12-25) the scores are 0.990, 0.994, 0.996, 0.995, 0.996, 0.997 and 0.998 at levels 16 to 22, 0.995 on average. Level 16 was measured there with phase 12's search. Phase 15 has changed the output of all these levels since.

- **Memory**: a decoder needs the window, for inputs that are larger, as with libzstd's levels 20 to 22. A decoder that refuses windows over 8 MB, as RFC 8878 allows, refuses these. `compress -22` took 850 MB for an input of 150 MB.
- **From 4 GiB on**, whose positions the tables of 32 bits don't hold, these levels give the frames of `--exact=1.5.7` at the same level.
- **`--exact`** without a frame for the level still gives level 15's at most, and says so.

## Phase 12: smaller files at levels 9 to 15

[TUNING.md](TUNING.md) has the figures and what was dropped. Three things changed in the normal mode, no contract of the crate:

- **Blocks are cut after their search** (`cuts.rt`), at levels 9 to 15, in place of the split before it (`presplit.rt`, now for 5 to 8 and the exact mode). The codes of 128 KiB of input are counted by pieces of 4 KiB; then the two
  neighbours that gain most are joined, again and again, until two blocks seem at least 150 bytes shorter than one wherever they meet. So small inputs and the end of a large one can have several blocks too. The planner's estimates aren't proved.
  `parts` in `lib.rt` checks each cut, and `proofs/Parts.antt` proves that a block's sequences may be split at any of them, so that the parts decode to the same bytes (`specs.Steps`). If the parts together aren't shorter than a raw block, one is written.
- **A literal cost 1.2 times its entropy** in `cheapest.rt`'s prices (levels 11 to 16, and 10 over 256 KB), so it looks for more matches; since phase 15 it is 1.1 times and a tenth of a bit.
- **More rows** at levels 10 to 14, now:

| Level | Rows |
|---|---|
| 10 (over 256 KB) | 2^20 positions, 16 to a row, all tried, `skip` 4 bits (level 11's before) |
| 11, 12, 13 | 2^20 positions, 32 to a row, all tried, `skip` 4, 2 and 1 bits |
| 14, 15, 16 | as before: 2^20, 2^21 and 2^21 positions, 32 to a row, all tried, `skip` 0 |

## Phase 13: huge pages

The compressor's large buffers and tables, those of 4 MB or more, the input over 256 KB and the output of an input over 2 MB, ask the kernel for pages of 2 MB instead of 4 KB: one fault in place of 512, and fewer misses of the processor's cache of addresses. Rattle's heap asks for them only for
a mapping of exactly 2 MB, but such a mapping keeps them when it grows, so `roomy` (`format/src/out.rt`) makes a vector of that size and lets it grow while it is empty. Its contract says only that it is empty, so nothing rests on this but time. All levels and modes write the same bytes.

**This isn't an advantage of our algorithms.** libzstd gets much the same with `GLIBC_TUNABLES=glibc.malloc.hugetlb=1`, with no change to its code: on files of 2 to 9 MB, 0.95 to 1.00 of its time at levels 1 to 5, 0.83 at 9, 0.71 at 12, 0.72 at 15, and, beside `--exact=1.5.7`,
0.68 at 10, 0.59 at 13, 0.73 at 16 and 0.79 at 19 (1 to 4 MB at the last two). If its caller reads the input into such pages too, it is 0.85 at level 1 and 0.61 to 0.89 above. We take 0.88 of plain libzstd's time at level 1 and 0.83 at level 9, so against libzstd with the same pages we are a little behind there. This phase's gain
should be read as one over libzstd as it comes, not as one over what it can do. It also needs Linux to allow them (`madvise` or `always` in `/sys/kernel/mm/transparent_hugepage/enabled`), and costs memory: 1 to 5 MB more
at most levels, up to 22 MB on real files at `--exact=1.5.7` 19, and up to 95 MB in place of 9 on one byte repeated. [TUNING.md](TUNING.md) has the figures side by side.

## Phase 14: the decoder's time

`format` and `decompress` have the contracts and twins that they had. Four Huffman streams are decoded together; the output has room after its end, so that copies go 16 bytes at a time (`out.rt`); an FSE state is one word (`packed.rt`), with one test of the bits left for a whole sequence;
and each sequence is executed as it is read, without a list of them. `decompress` is built for the whole program with a profile, and has its input and output in huge pages. The pages took it from 1.17 to 0.80 of libzstd 1.5.7's time (with `whole_program`), and libzstd with huge pages takes 0.84 of its own.

`format` no longer exports `literals`, `sequences`, `no_tables`, `Sequence` and `Tables`; nothing here used them since the compressor's writers are proved.

## Phase 15: frames that decode faster

The normal mode at all levels; `--exact` keeps its bytes. One score now counts the size, the compression time and the decompression time of libzstd 1.5.7 together ([TUNING.md](TUNING.md) has its definition, the figures and what was dropped). By it phase 12 is in the tree,
and these are new. No contract changed; what is chosen is unproved as before, and the writers prove whatever is chosen.

- **Four Huffman streams from 256 literals on**, as in libzstd, not from 1,024. `literals.rt` writes them with `exact_huf.rt`'s `streams`, whose proof covers both.
- **Literals stay raw unless Huffman saves enough** (`literals::least`): with n literals and q sequences in a block, 32 + n/20 · n/(n + 4q) bytes, which is what decoding them is worth. So the literals of pictures, of numbers and of compressed files are often raw.
- **Raw literals have the shortest header that fits, and literals of one byte again and again are an RLE_Literals_Block**, at levels 1 to 15 too, by `exact_huf.rt`'s `raw` and `single`. This saves a byte or two in few blocks.
- **A block stays raw unless compressing it saves 1/64 of it and 2 bytes**, libzstd's rule.
- **Prices**: in `cheapest.rt` a literal costs 1.1 times its entropy and a tenth of a bit, and in `deep.rt` a sequence a bit beyond its codes.

On the development files libzstd takes 0.92 of the time to decompress the frames of levels 1 to 15, and 0.94 at 16 to 22; the sizes are 0.996 and 1.001 with phase 12's part, and 1.001 to 1.002 at levels 1 to 8, which phase 12 doesn't touch. Pictures, genomes and compressed files have most of the gain. Our own `decompress` takes 0.96 to 0.97 of the time, as a whole process on files over 300 KB.
Some files are 2 to 5% larger (`coastline-110m.float64`, a picture, a packed genome) and decode up to 20 times as fast. These are the files that the choices were made on.

On 80 new files (`validation5`, one look on 2026-12-25) the joint score over libzstd 1.5.7 went from 0.995 to 0.984 at levels 1 to 15 and from 0.995 to 0.992 at 16 to 22. libzstd takes 0.91 of the time that it took for our frames at 1 to 15, and 1.005 of that for its own;
most of this comes from already compressed files (0.35 to 0.38), databases and tables. Text, source and logs decode as fast as before. At levels 9 to 15 sizes are 1.1% smaller for 3% more time, and genomes, CSV and machine code take it 3 to 7% longer to decompress than before.

## Notes for later stages

The plan for catching up with libzstd, and for a byte-exact mode, is in [PLAN.md](PLAN.md).

- **Literals**: a Treeless_Literals_Block could reuse the tree of the block before, but `Step`
  promises a block from any tree, so it would have to say which tree the blocks before leave, as
  it now does of the recent offsets.
- **Repeat offsets** (stage 7): the search tries one recent offset per position; trying all three
  gained 0.05% for 4–9% more time. (This is about our own search; libzstd's, stage 10, weigh a repeat
  against a longer match.)
- The prototype's steps for the decoder (stage 4) are done since [phase 14](#phase-14-the-decoders-time).
- `decompress` and `compress` hold all of their input and output in memory, as zlib's do.
