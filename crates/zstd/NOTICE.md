# Third-party notices

Parts of `crates/zstd` are ported or adapted from other projects, and stay under their licenses.
The ported and adapted files are modified from the originals.

## libzstd 1.4.8

BSD license, in [third_party/libzstd/LICENSE](third_party/libzstd/LICENSE). libzstd is also offered
under the GPLv2; it is used here under the BSD license. Copyright (c) 2013-2020, Yann Collet,
Facebook, Inc. All rights reserved. From https://github.com/facebook/zstd.

Ported to Rattle, in `encoder/src/`:

- `fast.rt`, from `lib/compress/zstd_fast.c` and `zstd_double_fast.c`
- `lazy.rt`, from `lib/compress/zstd_lazy.c`
- `levels.rt` (the parameters of the levels), from `lib/compress/zstd_compress.c`
- `exact.rt`, from `lib/compress/zstd_compress.c`
- `exact_huf.rt`, from `lib/compress/huf_compress.c` and `zstd_compress_literals.c`
- `exact_fse.rt`, from `lib/compress/zstd_compress_sequences.c`, `zstd_compress.c` and
  `fse_compress.c`

`states.rt` and `custom.rt` follow parts of `fse_compress.c` and `fse.h` in outline.

## libzstd 1.5.7

BSD license, in [third_party/libzstd/LICENSE-1.5.7](third_party/libzstd/LICENSE-1.5.7), used as above. Copyright (c) Meta Platforms, Inc. and affiliates. All rights reserved. From https://github.com/facebook/zstd.

Ported to Rattle, in `encoder/src/`:

- `fast157.rt`, from `lib/compress/zstd_fast.c` and `zstd_double_fast.c`
- `lazy157.rt`, from `lib/compress/zstd_lazy.c`
- `opt157.rt`, from `lib/compress/zstd_opt.c`
- `ldm157.rt`, from `lib/compress/zstd_ldm.c` and `zstd_opt.c`
- `presplit.rt`, from `lib/compress/zstd_preSplit.c`
- `postsplit.rt`, from `lib/compress/zstd_compress.c`
- `replay.rt`, in part from `lib/compress/zstd_compress.c`
- `renumber.rt`, from `lib/compress/zstd_compress_internal.h` and `zstd_compress.c`
- the parts of `exact.rt`, `exact_huf.rt` and `exact_fse.rt` that are for 1.5.7, from the later versions of their files above

`tests/renumber.py` holds a few lines of `zstd_compress.c` and `zstd_ldm.c`, to patch libzstd for its test.

## Rattle

Apache-2.0, in [third_party/rattle/LICENSE](third_party/rattle/LICENSE), with its
[NOTICE](third_party/rattle/NOTICE). Copyright 2026 Anthropic PBC. From
https://github.com/anthropics/rattle, commit 3237c1496bb7566637d2bacf51c67d8c984d4e56. The paths that
its NOTICE names are in that repository.

Copied or adapted from its zlib example, `rattle/examples/zlib`:

- `format/`: `src/bits.rt`; `specs/Bits.antt`, `specs/Parser.antt` and `specs/Parsing.antt`;
  `proofs/Bits.antt`, `proofs/OnBits.antt`, `proofs/Parser.antt` and `proofs/Invariants/Bits.antt`
- `encoder/proofs/`: `Words.antt` and `Writer.antt`
- `compress/`: `proofs/Events.antt`, and `write_output` in `src/main.rt` with its proof in
  `proofs/Lib.antt`
- `decompress/src/main.rt`, which follows the example's `decompress`

Rattle's own `rattle/NOTICE` says that parts of that example began from crates that carry the notices
of flate2, libdeflate, zlib and zstd; their licenses are in its `rattle/third_party/`.
