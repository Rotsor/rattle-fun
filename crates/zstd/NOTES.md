# Notes for developers

For users there is the [README](README.md). This file has what helps with changing the code: how it is organised, what the proofs rest on, how a change is judged, and what has
been tried. It keeps conclusions only. The full history, with every measurement, is in git: `TUNING.md`, `PLAN.md` and the README as of commit `fee6002`.
Paths like `corpus/` are in the folder above `crates/`, and aren't in the repository.

## How the code is organised

**The decoder** (`format/`). There is one source file for each part of the RFC, a twin in AnTT for each in `specs/`, and the answers to its goals in `proofs/`. A twin reads a block's sequences into a list and then executes them; the code does both in one loop
and decodes four Huffman streams together (`proofs/Fused.antt` ties the two). `out.rt` keeps room after the output so that copies go 16 bytes at a time.

**The compressor** (`encoder/src/`). A search finds sequences, and a writer writes them.

| Levels | Search | Files |
|---|---|---|
| 1–4 | libzstd 1.4.8's fast and double-fast, with our parameters | `fast.rt` |
| 5–9 | Lazy, on rows of positions with tags; hash chains up to 256 KB | `rows.rt`, `lazy.rt` |
| 10–16 | Our own search for the cheapest way to write the next bytes, on rows; level 10 up to 256 KB is lazy | `cheapest.rt` |
| 17, 20–22 | Our own optimal parser, on rows (17) or binary trees | `deep.rt` |
| 18, 19 | libzstd 1.5.7's btultra2 with fewer candidates | `opt157.rt` |
| `--exact` | Ports of libzstd's searches | `fast.rt`, `lazy.rt` (1.4.8); `fast157.rt`, `lazy157.rt`, `opt157.rt`, `ldm157.rt` (1.5.7) |

- **Parameters** are in `levels.rt`. Without `--exact`, inputs of 4 GiB or more use `matches.rt` at 1–4 and the exact frames of the same level at 16–22.
- **Blocks**: at 5–8 they may end early before the search (`presplit.rt`), at 9–15 they are cut after it (`cuts.rt`), and from 16 on, and with `--exact`, they are split as libzstd does (`postsplit.rt`).
- **Writers**: `literals.rt`, `sequences.rt` and `states.rt` up to level 15; `exact.rt`, `exact_huf.rt` and `exact_fse.rt` from 16 on and with `--exact`. The latter reuse the tables of earlier blocks.
- **`renumber.rt`** does what libzstd does past 3500 MiB, where its 32-bit indexes run out. `fresh.rt` makes large tables, in huge pages.

## What the proofs rest on

- **Searches are mostly hints.** A match is counted in the data before it is used, so hashes, tags, tie-breaks, prices and parameters need no proof. Only bounds and termination do. `replay.rt` counts each match of `deep.rt`, `opt157.rt` and `ldm157.rt` again.
  In `fast.rt` and `lazy157.rt` the tables are proved to hold only earlier positions (`specs.Below`), which saves tests at run time.
- **Writers promise what the decoder makes of their bytes.** What they choose (a table, a cut, raw or compressed) is unproved. A block is a `Step`: whatever state the blocks before leave, it extends the decoder's output by the block's data. `Steps` is the same for several blocks from one search.
- **A crate can import another's `specs/`, not its `proofs/`.** So lemmas that the encoder needs about the format are in `format/specs/`.
- **An `as` that narrows is an obligation.** A build without proofs assumes that it holds, and may write wrong frames where it doesn't.
- **In `exact.rt`, the frame's length is compared with the bound** at levels 16 and up, since blocks are split there by estimates. No input is known that fails.

## Changing the code

- **Fast check**: `bazel run //zstd/encoder:encoder.dev -- --only PREFIX` lists open goals. `bazel build //zstd/... //zstd/tests/loop` proves everything.
- **`--exact` has to keep its bytes**: run `tests/exact.py`, and `tests/renumber.py` if positions or tables changed. `exact.py --large` takes 75 minutes and 20 GB of disk.
- **Profiles** (`compress/profile.txt`, `decompress/profile.txt`) steer the optimizer and change no result. Remake them with `tests/profile/make.sh` and `decoding.sh` when the code has changed much. Merge the compressor's with the old one by `merge.py`, or other levels move by up to 1%.
  A changed function loses its counts, which can cost up to 15% of its time, so remake the profile before judging it.
- **An `asm fn` can't be inlined**, and an unproved build runs its Rust-like body instead. Time only proved builds.

## Judging a change

**The score** is our size over the best that libzstd 1.5.7's levels give in the same time. Below 1 is better. **The joint score** multiplies it by `(D / D_ref) ^ p`, where `D` is the time that libzstd 1.5.7's decoder takes for our frame, and `D_ref` that for libzstd's own frame
at our compression time. The price `p` is what libzstd's own levels pay for compression time: 0.19 at level 1, 0.10 at 2, 0.07 at 3 to 8 and 0.05 above. So decompression counts at least as much as compression. `tests/tune.py` computes both, and its docstring defines them exactly:

```bash
python3 zstd/tests/tune.py --save NEW
```

```bash
python3 zstd/tests/tune.py OLD NEW --joint
```

The rules that kept us from fooling ourselves:

1. Write down the reason for a change, which must not be about particular files, and what would refute it, before measuring.
2. It has to improve the joint score on development by at least 0.001, at `p` and at `2p`, on both halves of the files. A change with the same output has to save time beyond the noise.
3. Constants are round numbers, or come from the format or the hardware. If halving or doubling one flips the verdict, it is probably overfitted.
4. Then it gets **one** look at a validation set that nobody has inspected, with the rules for passing written before. It is dropped, not adjusted, if it fails, or if a kind of data gets worse by more than 1%.

**All sets are used up**: `validation` to `validation5`, Silesia and Canterbury. More tuning of the output needs new files (`tests/corpus.py` has the lists; `--compare` finds overlaps). `tests/validation.log` has the looks so far.

Pitfalls of measuring:

- **Times under 5% at levels 1 to 3 may be the copy of the program**, by where its pages lie in memory. Copy it and time it again.
- **Page faults**: if a whole process is slower than the warm loop says, count them first (`tests/whole.py` shows them). One costs some 0.7 µs.
- **`memset` in glibc** makes libzstd look up to twice as slow on this machine (Zen 3) for files of 100 to 700 KB. The scripts turn that off with `GLIBC_TUNABLES`.
- **Huge pages aren't an advantage of our algorithms.** libzstd gets much the same with `GLIBC_TUNABLES=glibc.malloc.hugetlb=1`. Rattle's heap uses them for a `Vec` that starts just under 2 MiB and grows (`roomy` in `format/src/out.rt`).
- **Decompression is timed into memory that was touched before.** That flatters raw literals: in fresh memory the gain from leaving them raw is perhaps a third to a half.
- **The score hides time at high levels**, where the curve is flat: a third less time is worth about 0.5%. Look at the time at equal size too.

What libzstd 1.5.7's decoder pays, for setting prices in the searches (fitted over 5,535 frames, in ns on Zen 3): 6.4 for a sequence, 0.5 for a Huffman literal in four streams and 2.0 in one, 2,200 for a compressed block with its tables, and under 0.05 for a byte copied.
At levels 9 to 15 a nanosecond is worth about 0.15 bits at `p`.

## Ideas that are open

- **A prefetch that needs no call.** Prototypes in `--exact=1.5.7`'s row search gave 5 to 8% less time at levels 6 to 12 beyond what the present one does, and 3 to 8% on inputs up to 256 KB, where a call costs what it gains. They predate huge pages, so measure again. It needs a change to Rattle's compiler.
- **The decoder**: `format::decode` alone still takes about 1.25 to 1.33 times libzstd's time; whole programs are ahead by starting faster and by huge pages.
- **`--long`** (long-distance matching without `--exact`, for repeats far apart in large archives), **dictionaries** (for many small similar files) and **threads** (independent frames). These would gain far more than tuning, on the data they are for.
- **Tables of the block before used again** at levels up to 15. `Step` would have to say what a block leaves behind, as the exact mode's proofs do. Expected: up to 0.2% on average, more on small outputs.
- **Matches of 3 bytes at 10 to 15** make pictures and machine code 3 to 5% smaller, but these then take libzstd 17 to 26% longer to decompress. By the old limit on decompression they were out; the joint score wasn't tried on them.
- **Weak data**: logs and small databases at 3 to 5, numbers at 5 to 9, inputs up to 64 KB at 13 and above (prices have to be learnt from the block itself).
- **Slow files**: at 5 to 9, some pictures take 3 to 4 times libzstd's time, since short matches are found so often that the search never speeds up. A fix failed validation twice (below).

## Ideas that didn't work

So that nobody tries them again without a new reason.

**Speed, same output**

- Reshaping the inner loops of `fast.rt` for the register allocator (some twenty forms). Translating our code to C showed that the gap to libzstd was in what the code did, not in how it was compiled.
- Prefetching candidates' bytes early in the row searches (5 to 25% slower), or both tables of double fast.
- Rows as circles with a head, tags and positions in one line, or hits found ahead of the search.
- Testing a candidate's distance before loading it in `--exact=1.5.7` at 3 and 4: 2% slower on ordinary files.
- `in_rows` as one `asm fn`: 0 to 4% once huge pages were in, for some 2,000 lines of proof.

**Levels 1 to 4**

- 1.5.7's own search loops: 3 to 8% slower for 0.1 to 0.3% less output.
- Splitting blocks early, other table sizes, a greedy search, and longer steps: no gain in the score.

**Levels 5 to 9**

- Rows for inputs up to 256 KB: no better than the chains.
- Keys of 4 or 5 bytes for all data: good for machine code, bad for text. So the key follows what a literal costs (`Matcher::priced`).
- Leaving short keys out where matches cover little of the data, with longer steps: much faster on pictures, but it failed its look at validation twice, on two sets.
- Cutting blocks after the search, as at 9 to 15: it costs more time than it is worth here.

**Levels 9 to 22**

- A second search of the first block, or starting prices from the predefined tables: 0.15% for twice the time.
- Cheaper repeats in `cheapest.rt` (2 bits in place of 4): fixed one spreadsheet and made others larger.
- More than three searches of a block, or more than 2^7 candidates, in `deep.rt`: nothing.
- Tables by match length instead of binary trees: slower at the same size.

**Decompression speed**

- A least saving for a block's own FSE tables, surcharges for long or near matches, and fewer short far matches: no gain, or size lost more than time gained.
- A stricter rule for raw literals (`literals::least` with n/10 for n/20): the joint score prefers it by 0.5%, but files get 0.4% larger, one by 8%, and the score overstates the gain (see the pitfall about touched memory).
