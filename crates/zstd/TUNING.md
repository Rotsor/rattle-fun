# Tuning the normal mode without fooling ourselves

Goal: a better speed/size curve than libzstd 1.4.8's for `compress_level`. The byte-exact mode is
not part of this. These rules were fixed on 2026-12-23, before any tuning. A change to them after
that is recorded at the end, with its reason.

## Three sets of files

| Set | Used for | Who sees it |
|---|---|---|
| Development | Profiling, ideas, choosing constants | Anyone, any time |
| Validation | A yes or no on a finished idea; every look is logged | Scores only; nobody profiles or inspects these files |
| Test | One run, after the design is frozen | Nobody; not downloaded until then |

- **Files from one source stay in one set.** Two slices of one file, or two versions of one
  program, are never on both sides.
- **Development** includes the inputs used so far (Rattle's sources, `bin/antt`), which are already
  tuned on.
- **Validation** has kinds of data that development lacks, as well as new examples of the same kinds.
- **Test** is the Silesia corpus (12 files) and the Canterbury corpus (11 files), whole. They are
  named here in advance, so they can't be picked to suit the result. They are well known, and
  libzstd's own authors may have tuned on them. If so, that counts against us, which is the safe
  direction.

## The score

- **The reference curve:** for each file, libzstd 1.4.8's (time, size) points at levels 1–15, and the
  lower envelope through them, interpolated in log time and log size.
- **The score of one of our levels on a file:** our size over the reference's size at our time.
  Below 1 is better. The time at equal size is reported too.
- **Averages:** geometric means, first over the files of a kind, then over kinds, so that many
  files of one kind don't dominate. The spread and the worst file are always shown beside them.
- **Timing:** both compressors measured the same way, pinned, interleaved, on an otherwise idle
  machine. The noise is measured by scoring one build against itself, and smaller differences don't
  count.
- **A second reference:** the newest libzstd release, reported beside 1.4.8 but not a target. 1.4.8
  is from 2020, and beating it isn't the same as beating zstd today.

## Accepting a change

1. It has a reason that isn't about particular files, written down before it is measured.
2. It improves the development score by more than the noise.
3. Then it gets one look at validation. It is kept if the score improves there too and no kind of
   data gets worse by more than 1%.
4. New constants are round numbers, or come from the format or the hardware. The score must be
   flat around them: if doubling or halving one changes the verdict, it is probably overfitted.
5. Decompression of the result gets no slower by more than 3%.
6. Rejected ideas are logged with their numbers, so that it is known how many were tried.

The contracts and proofs stay as strong as they are. The byte-exact mode's output doesn't change.

## The final run

The code is frozen, then the test files are downloaded and scored once, for the frozen build, the
build before tuning, and both versions of libzstd. That result is published whatever it is. If it is
much worse than validation's, the tuning was overfitted, and we say so. More tuning after that
needs new test files.

## Log

| Date | Idea and reason | Development | Validation | Kept |
|---|---|---|---|---|

## Changes to these rules

- **2026-12-23, before any tuning: same-output speedups come first** (the user's suggestion).
  We take up to about 10% longer than libzstd for the same sequences at low levels. That gap is
  closed before the output changes, since any new search or entropy coding would inherit it.
  - Such a change must leave every output byte the same, so it can't overfit the size. It needs a
    speed gain above the noise on development, with no kind slower by more than the noise, and one
    look at validation at the end of the phase instead of one per change.
  - A claimed cause (register allocation, page faults, run-time checks) counts only once an
    experiment that removes it has moved the time.
  - The build at the end of this phase becomes a second "before" build, so that the final run
    shows separately what the speedups and what the new choices gained.
