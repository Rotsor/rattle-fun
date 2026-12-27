# zstd in Rattle

A Zstandard (RFC 8878) compressor and decompressor written in [Rattle](https://github.com/anthropics/rattle), with machine-checked proofs that
decompressing gives back what was compressed.

- **`compress` and `decompress`**, programs from standard input to standard output, and the libraries behind them.
- **Levels 1 to 22**, with sizes and speeds close to libzstd's: [see below](#how-it-compares-with-libzstd).
- **A byte-exact mode**: `--exact=1.5.7` writes the very bytes of libzstd 1.5.7's `ZSTD_compress`, at all its levels.

## Building

Rattle has to be cloned into `rattle/` beside `crates/` and [bootstrapped](https://github.com/anthropics/rattle/blob/main/rattle/README.md#bootstrapping), which takes hours the first time.
Then, with [Bazelisk](https://github.com/bazelbuild/bazelisk), from `crates/`:

```bash
bazel build //zstd/compress //zstd/decompress
```

This checks all the proofs, so if it succeeds, what [is proved](#what-is-proved) below holds for these programs. They need Linux and an x86-64-v3 processor (AVX2 and BMI2).

## The programs

```bash
./bazel-bin/zstd/compress/compress < file > file.zst
```

```bash
./bazel-bin/zstd/decompress/decompress < file.zst > file
```

`compress` takes these arguments, in either order:

| Argument | Meaning |
|---|---|
| `-1` to `-22` | The level: 1 is the fastest, 22 gives the smallest output. The default is 3 |
| `--exact=1.5.7` | libzstd 1.5.7's bytes, at levels 1 to 22 and `--fast=N`, for inputs of any size |
| `--exact=1.4.8` | libzstd 1.4.8's bytes, at levels up to 15 for inputs over 256 KB (and under 3.5 GiB), up to 12 for 16 to 256 KB, and up to 10 for smaller ones |
| `--fast=N` | libzstd's level −N. Only with `--exact=1.5.7`; otherwise it means level 1 |

- **Exit status**: 0 on success, 1 if a read or write failed, 2 (`decompress` only) if the input isn't valid.
- **If `--exact` can't give libzstd's bytes**, because the version or level isn't covered, `compress` writes an ordinary frame, exits with 0, and says so on standard error.
- **"Exact" means one version and one call**, `ZSTD_compress`. The `zstd` command and the streaming API write other bytes.

**Choosing a level.** Levels 1 to 4 are for speed, 5 to 9 the middle ground, and 10 to 15 smaller output for more time. Levels 16 to 22 are much slower for a few percent less. At the very top, `--exact=1.5.7` at 19 to 22 is quicker than our own 20 to 22, for
about the same size. Frames of our levels 20, 21 and 22 need 32, 64 and 128 MB in the decoder for large inputs, and up to 8 MB below that. Some decoders refuse more than 8 MB.

## The libraries

```rattle
encoder::compress(data: &[u8]) -> Vec<u8>                                    // level 3
encoder::compress_level(data: &[u8], level: usize) -> Vec<u8>
encoder::compress_bound(len: usize) -> usize                                 // the longest output for this length
encoder::exact(data: &[u8], level: usize, version: Version) -> Result<Vec<u8>, Inexact>
encoder::exact_fast(data: &[u8], n: usize, version: Version) -> Result<Vec<u8>, Inexact>   // level -n
encoder::compress_exact(data: &[u8], level: usize, version: Version) -> Vec<u8>            // or an ordinary frame
encoder::covers(level: usize, size: usize, version: Version) -> bool         // whether `exact` has a frame

format::decode(stream: &[u8]) -> Option<Vec<u8>>                             // None if the stream isn't valid
```

They are the Bazel targets `//zstd/encoder` and `//zstd/format`.

## What it doesn't do

- **Streaming**: input and output are held in memory as a whole.
- **Dictionaries**: a frame that names one is refused.
- **Checksums on compression**: none is written, as with `ZSTD_compress`. `decompress` checks those it finds.
- **Threads**: it uses one.

## What is proved

The build fails if any of these isn't proved. Nothing is assumed beyond [what Rattle itself trusts](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md).

- **Round trip**: `decode` of whatever `compress`, `compress_level`, `compress_exact` or `exact` gives is the data, for all data, levels and versions.
- **Size**: the output has at most `18 + 3 · (n / 131072 + 1) + n` bytes for `n` bytes of data.
- **The decoder does what its specification says**: `format::decode` equals a function in AnTT (`format/specs/`), written section by section after the RFC, on every input.
- **The programs**: they read only standard input and write only standard output (and, with `--exact`, at most one warning to standard error). They never panic. If they exit with 0, they have read all of the input and written exactly the right output, and
  `decompress` writes nothing for an invalid input. The full statements are in `compress/proofs/Guarantee.antt` and `decompress/proofs/Guarantee.antt`.

What isn't proved:

- **That the specification is the RFC.** It was checked by reading it beside the RFC, and by [tests](#tests) against libzstd.
- **That `--exact` writes libzstd's bytes.** This is tested only.
- **Speed, memory and compression ratio.** Either program may abort if memory runs out.

## How it compares with libzstd

Measured once, on 2026-12-24, on two standard corpora that no tuning had used, Silesia (12 files, 212 MB) and Canterbury (11 files, 2.8 MB). One thread, on a Zen 3 processor. All 2,277 frames decoded to their inputs, and all those of `--exact=1.5.7` were libzstd's, byte for byte.

![Size against time on Silesia](final-silesia.svg)

![Size against time on Canterbury](final-canterbury.svg)

**Our own levels** are ahead of libzstd's on Silesia and level with them on Canterbury. This is the size of each level over the best that libzstd reaches in the same time:

![Size at equal time, by level](final-score.svg)

Averaged over levels 1 to 15, ours have 0.994 on Silesia and 1.004 on Canterbury; libzstd's own have 1.005 and 1.007, since not every level of its is worth its time.

**The byte-exact mode** takes a little longer than libzstd at low levels, and about a third less time at the highest:

![Time of the exact mode over libzstd's, by level](final-exact-time.svg)

What to know about these figures:

- **They are of an older build.** Since then, our levels 16 to 22 were added, levels 1 to 15 changed, and both programs got faster. This corpus was not run again.
- **Weak spots**: `kennedy.xls`, a spreadsheet that is over a third of Canterbury, came out 17 to 21% larger than libzstd's at levels 10 to 15, and level 10 was a poor choice on both corpora.
- **Compiler settings differ**: our programs are built for x86-64-v3, libzstd with its usual `-O3` for any x86-64. In a quick check with libzstd built for x86-64-v3 too, its time was 0.98 to 1.04 of that at levels 1 to 13 and 0.89 to 0.97 at 16 to 22.
- libzstd 1.6.0 writes the same bytes as 1.5.7, in the same time to within 2%, so it isn't drawn.

All the numbers are in [final.md](final.md).

## Where the decoder differs from libzstd's

On valid streams the two agree. On corrupted ones, ours follows the RFC's text where libzstd is more lenient. It refuses, and libzstd accepts:

- empty input (the RFC wants at least one frame);
- Huffman and sequence bitstreams that aren't consumed exactly;
- reserved bits of `Symbol_Compression_Modes` that aren't zero;
- compressed blocks larger than a window that is smaller than 128 KiB;
- Huffman codes of 12 bits, and a repeat offset that comes to 0.

It accepts windows over 2 GiB, which libzstd refuses.

## Tests

Beside the proofs, `tests/` has scripts that compare with libzstd. From `crates/`, after `bazel build //zstd/...`:

```bash
python3 zstd/tests/against_libzstd.py --quick
```

```bash
python3 zstd/tests/exact.py
```

The first checks decoding of valid and corrupted streams and compression at each level, the second the bytes of `--exact`. Their docstrings list what they need and their other options.

## For developers

| Folder | What it has |
|---|---|
| `format/` | The decoder. `specs/` has the format's definition in AnTT |
| `encoder/` | The compressor |
| `decompress/`, `compress/` | The programs, with their guarantees |
| `reference/` | Decodes many streams in one process, for the tests |
| `tests/` | Tests, benchmarks and the scripts of the final test |

[NOTES.md](NOTES.md) explains how the code and proofs are organised, how changes to the compressor are judged, and what has been tried.
Parts of the compressor are ported from libzstd: see [NOTICE.md](NOTICE.md) for its licence.
