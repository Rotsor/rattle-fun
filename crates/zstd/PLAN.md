# Plan: catching up with libzstd

Two goals. First, compress as fast as libzstd at the same ratio, under the contract that the
compressor has now. Second, a mode that writes exactly the bytes that libzstd 1.4.8 writes. In
that mode, that the output decodes is still proved; that it matches libzstd byte for byte is only
tested.

## Where we stand (2026-12-21)

All figures are the best of 3 runs. libzstd 1.4.8 is called through `ZSTD_compress`, by the
scratchpad's `zcat` filter.

| Input | Ours | Level 1 | Level 3 | Level 5 | Level 7 | Level 9 |
|---|---|---|---|---|---|---|
| 8 MB of text | 22.7%, 79 MB/s | 26.0%, 287 MB/s | 23.8%, 222 MB/s | 22.4%, 146 MB/s | 20.9%, 93 MB/s | 20.3%, 51 MB/s |
| 3 MB of a binary | 37.1%, 62 MB/s | 39.5%, 300 MB/s | 37.5%, 198 MB/s | 36.7%, 101 MB/s | 35.8%, 71 MB/s | 35.6%, 53 MB/s |

We compress about as well as level 5, at the speed of levels 7 to 9. Level 3's speed means about
4.5 ms per MB of text, where we take 12.7. A sampling profile of `compress` splits our time like
this:

| Part | Text | Binary |
|---|---|---|
| Match search (`matches.rt`, inlined into `compressed`, and `find`) | 66% | 63% |
| Sequences section (`custom::body`) | 18% | 12% |
| Reading the sections back (format's `sequences` and `literals::stream`) | 8% | 12% |
| Huffman coding (`huffman::section`) | 1% | 5% |
| Allocation, checksum, I/O | 4% | 5% |

Outside the match search we spend about 4.4 ms per MB, which is already libzstd's whole time at
level 3. Both halves have to shrink about three times.

Our search costs this much because of what it does at each position. It follows a hash chain of
up to 4 candidates, tries the next byte again for lazy matching, and adds every position inside a
match to the table. libzstd's levels 1 to 4 do much less:
- one or two hash tables with a single candidate each, and no chains;
- a check of the most recent offset before the table;
- after a match, only a few positions go back in the table;
- a step that grows the longer no match is found (`kSearchStrength`).

## Can verified Rattle match gcc? (probe, 2026-12-22)

A throwaway crate wrote libzstd 1.4.8's hot loops in Rattle. Each one was proved with safety
contracts only: 1 to 6 loop invariants and no hand-written answers. Each was timed against the
same C built with gcc -O3, on 8 MB of text, pinned to one core.

| Kernel | Rattle against gcc |
|---|---|
| `ZSTD_compressBlock_fast` loop (level 1), with the same sequences | +5% |
| `ZSTD_compressBlock_doubleFast` loop (level 3), with the same sequences | +2–4% |
| `ZSTD_count`: 8-byte XOR and `tzcnt` | +0–6% |
| Hash and insert, with a `u32` table | +0–10% |
| Our own hash chains with lazy matching, ported to C | −12%: gcc is slower |
| `ZSTD_encodeSequences` loop (the FSE writer) | +43–50% |

- **The search loops reach gcc's speed with what Rattle has today.** These idioms each compile to
  a single instruction:
  - unaligned word loads and stores (`copy_chunk_at` with `from_le_bytes`, and `chunk_at_mut`);
  - `tzcnt`, `lzcnt` and `bswap`, from `trailing_zeros`, `leading_zeros` and `swap_bytes`;
  - `cmov`, from `min`;
  - `shlx` and `shrx`, for variable shifts.

  Bounds and overflow checks are proved, so they cost nothing at run time. Our gap to libzstd
  in the search is the algorithm, not codegen.
- **The one codegen gap is the register allocator, in loops that carry many values.** It shows in
  the FSE writer. It spills loop-carried states, and it has 13 allocatable registers to gcc's 15,
  because r14 and r15 are reserved. That writer is 13–15% of libzstd's time, so the gap costs
  about +7% overall at level 1.
- **The fixes:** in the compiler, better spill choices (`codegen/optimizing/passes/alloc`, which
  needs no proof changes) and a few peepholes (`bzhi`, folding a shift into a multiply). In our
  source, fixed-size tables held in locals instead of Vecs in a struct. Prefetch can't be reached
  from source, but libzstd 1.4.8 doesn't prefetch on x86.
- **Result (done, README's stage 9):** with no contract changed and the same output at every
  level, as processes, levels 1–4 took 1.16–1.17× libzstd's time on the text at level 1 and 1.13–1.14× at
  level 3, 1.18–1.19× on the binary at level 1 and 1.19–1.21× at level 3. (The 1.09, 1.10–1.12 and
  1.13× that stood here were too favourable: libzstd's input was read more slowly than ours.) The
  sequences section finds the codes once and checks each state with one subtraction, and reads its
  descriptions once (`description-append`); the per-block buffers keep one size, which saves
  300 page faults a run on the binary. What is left on the binary's level 3 is the double-fast
  search. (That only the register allocator could fix it was wrong: see TUNING.md, phase 1.)
- **Phase 1 of the tuning (done, TUNING.md):** 1.33 → 1.10 times libzstd's time at level 1, 1.31 → 1.11 at level 3, 1.18 → 1.08 at level 5 and 1.12 → 1.06 at level 7, with every output byte the same and the public
  contracts unchanged. Not level with libzstd: most of what is left at level 3 is the search.

- **Phase 2 of the tuning (done, TUNING.md):** the score against libzstd 1.4.8's curve went from 1.012 to 1.004 on development
  and from 1.017 to 1.003 on validation, by a search of our own at levels 11–15 (`cheapest.rt`), other
  parameters at levels 5–7, and hash chains filled ahead of the search. Levels 1–4 are what was left above
  1: their search is libzstd's and takes 1.05–1.11 times as long.
- **Phase 3 of the tuning (done, TUNING.md):** levels 1–4 went from 1.05–1.11 to 1.00–1.05 times libzstd's time, with the same output and
  public contracts. What was left then is the recent offsets that the search tracks for the proof, tests that safety needed,
  counting and checking the sequences' codes, and clearing buffers.
- **Phase 4 of the tuning (done, TUNING.md):** levels 1–4 went from 1.00–1.05 to 0.88–0.92 times libzstd's time on development files, 1.01–1.08 to 0.89–0.94 on validation, by
  proofs in place of tests and of the third recent offset. The output of levels 1–4 is 0.04–0.07% larger; public contracts are the same.

## Part 1: measure, and cut the cost around the match search

- **A benchmark script**, `zstd/tests/bench.py`:
  - inputs made in the same way every run, from files in the repo;
  - the ratio and MB/s of our `compress` and of libzstd's levels;
  - the profile above, made by the scratchpad's sampler and symbolizer, moved into `zstd/tests/`.
- **Speed up everything but the search:**
  - the sequences section (`custom.rt`, `codes.rt`, `states.rt`);
  - the Huffman coder;
  - the read-back, that is format's `sequences` and its literals decoding (which speeds up `decompress` as well);
  - allocations.
- **The output stays byte for byte what it is now**, so the ratio can't move. A saved copy of
  each output, made before the first change, is compared after each step.
- **Target:** halve the time spent outside the search, or better.
- **No contract changes.** The proofs only follow the code.
- **Result (done, README's stage 6):** the time outside the search fell by a third, not half:
  35.2 → 23.3 ms on the text (4.4 → 2.9 ms per MB) and 17.3 → 10.8 ms on the binary, with the
  same output for all 148 check inputs. `compress` went from 78 to 92 MB/s on the text and from 65
  to 75 MB/s on the binary (`bench.py`), and `decompress` gained 2–10%. What is left is mostly
  the backward pass of `custom::body` and format's sequence decoder reading the section back.

## Part 2: repeat offsets in the proofs

- **The obstacle:** `Ran` and `Executes` (`encoder/specs/Lib.antt`) hold "whatever the recent
  offsets", so every Offset_Value is an offset plus 3.
- **Within a block:** make them track what is known of the three recent offsets, starting with
  those set inside the block.
- **Across blocks:** also use those the block before leaves. `Step` then holds from the state the
  encoder knows, not from every state, and `Blocks` follows that state.
- **In the current search:** try the known repeat offsets before the hash chain. That gains ratio,
  mostly on binaries.
- **Why parts 3 and 4 need it:** libzstd's searches check `rep[0]` at the next byte before their
  tables, and swap `rep[0]` and `rep[1]` after a match (`zstd_fast.c`, `zstd_double_fast.c`).
  They also carry the offsets from block to block.
- **Result (done, README's stage 7):** within and across blocks. `Step`, `Ran` and `Executes` go
  from the recent offsets `before` to `after` (`Rep`, `recent`), `blocks` carries them from 1, 4, 8,
  and `Blocks` and `compress`'s contract are unchanged. `offset_value` gives a match's Offset_Value
  and the offsets after it, its contract the twin's `offset`. The search tries Repeated_Offset1, or
  Repeated_Offset2 right after a match, at each position and takes it at once. The binary's output
  is 2.1% shorter (37.14% → 36.35%) and the text's 0.2% (25.58% → 25.54%), 0.6% on all 148 check
  inputs; the time is the same on the binary and 1.5% more on the text. 11 small or random inputs
  got longer, by up to 38 bytes in 1,000 (listed in the README).

## Part 3: levels, with libzstd's fast searches proved

- **Port from 1.4.8 tie-break for tie-break:** `ZSTD_compressBlock_fast` and
  `ZSTD_compressBlock_doubleFast`, with their hash functions and skipping rule.
- **Parameters:** `ZSTD_defaultCParameters`, chosen by input size as `ZSTD_getCParams` and
  `ZSTD_adjustCParams_internal` do.
- **Why it can be proved:** as in our search, every candidate is checked byte by byte, so
  `Repeats` is proved as it is now. libzstd does the same check (`ZSTD_count`).
- **Levels:**
  - `compress` takes a level: 1 and 2 use the fast search, 3 and 4 the double-fast one;
  - our hash chains stay for now as the level that gives the most compression;
  - every level has the same contract.
- **The program:** it reads the level from its arguments (`std::env::args`). Its guarantee
  doesn't mention the level.
- **Target:** at levels 1 and 3, within 20% of libzstd's speed and within 1% of its ratio.
- **Result (done, README's stage 8):** levels 1–4 are libzstd's fast and double-fast searches,
  proved, and give libzstd's very sequences on the text and the binary; the ratio is within 0.04%
  of libzstd's at levels 1–4. As processes, ours takes 1.18–1.20× libzstd's time on the text at
  levels 1 and 3, and 1.22–1.24× on the binary, by a comparison that was 4–7% too favourable (README,
  "A correction"): so the target was missed on both. The search is within 5% of libzstd's; the gap is the sequences section (about
  2× libzstd's time) and the per-block work. The read-backs are gone: proved writers (`writer.rt`,
  `sequences::coded`, `literals::stream`) check each FSE state and Huffman code instead, and the
  frame has no checksum, as `ZSTD_compress`'s.

## Between parts 3 and 4: levels 5 to 15

- **Result (done, README's stage 10):** libzstd's greedy, lazy, lazy2 and btlazy2 searches, proved,
  with libzstd's very sequences wherever its strategy is one of these. The ratio is within 0.07 points
  of libzstd's on the text and the binary, and the time within
  11% of libzstd's (corrected; it was given as within 10%, but for level 11). Of the searches, part 4 (stage 11) still needs
  greedy at level 4 for inputs up to 16 KB and of 128 to 256 KB, and `zstd_opt.c` for the highest
  levels.

## Part 4: a byte-exact mode

**Done (stage 11, README), with the first way of checking below,** for every level whose search is
ported: to 15, to 12 for inputs up to 256 KB, to 10 up to 16 KB. No mismatch is known. The decoding
pass makes it 1.6–2.0× libzstd's time at levels 1 and 3 (corrected from 1.5–1.8×). Left: levels 16 to 22, inputs of 3.5 GiB or more,
and the second way of checking.

`compress_exact(data, level)` gives the bytes that libzstd 1.4.8's `ZSTD_compress(data, level)`
gives. Besides part 3's searches, this needs ports of the following, all from `lib/compress`:

- **The frame header:**
  - content size, single segment, no checksum;
  - the window from the level's parameters, adjusted to the size.
- **Blocks:**
  - 128 KiB blocks;
  - raw and RLE blocks;
  - a compressed block is kept only if it saves enough (`ZSTD_minGain`).
- **Literals** (`ZSTD_compressLiterals`, `huf_compress.c`):
  - the choice of raw, RLE, one stream or four;
  - whether to reuse the block before's tree (`HUF_repeat`);
  - `HUF_buildCTable`, with its sorting and depth limit, and `HUF_writeCTable`.
- **Sequences** (`zstd_compress_sequences.c`, `fse_compress.c`):
  - `ZSTD_seqToCodes`;
  - `ZSTD_selectEncodingType`, which picks predefined, RLE, compressed or repeat tables by estimated cost;
  - `FSE_optimalTableLog`, `FSE_normalizeCount`, `FSE_writeNCount`, `FSE_buildCTable`;
  - `ZSTD_encodeSequences`.
- **State carried from block to block:** the repeat offsets, the FSE tables and the Huffman tree.

How it is checked:

- **That the output decodes, first version.** Decode the whole frame with format's proved
  `decode` and compare it with the input. On a mismatch, or if the output is too long, return the
  verified compressor's output instead. `compress_exact` then has `compress`'s contract as it is.
  The cost is one decoding pass: format decodes level 3 text at 440 MB/s today.
- **That the output decodes, later, if that pass costs too much:** part 2's `Step` from a known
  state, with each section read back as it is now. This needs `free` generalized to the
  Repeat_Mode and Treeless cases.
- **That the bytes match:** `against_libzstd.py` compares them with libzstd's at each ported level
  and reports the first block that differs.

Order of the levels:
1. levels 1 to 4 (part 3's searches);
2. levels 5 to 9 (`zstd_lazy.c`: greedy, lazy, lazy2);
3. levels 10 to 15 (btlazy2);
4. levels 16 to 22 (`zstd_opt.c`), last, if ever.

Two limits:
- Byte-exact means that one version and that one call. libzstd 1.5 writes different bytes, and so
  do its streaming API and its command line, which adds a checksum.
- libzstd is BSD-licensed, so the ported files keep its copyright notice.

## Afterwards

- Proofs of the FSE and Huffman writers, so that nothing needs reading back.
- The decoder's next steps, the prototype's (README, stage 4).

## Order

1. Part 1 helps every later part and needs no work on proofs.
2. Part 2 is the proof work that parts 3 and 4 need.
3. Part 3 brings the speed.
4. Part 4 builds on part 3. Its frame read-back works without part 2's step across blocks, so
   part 4 can start once part 3's searches exist.
