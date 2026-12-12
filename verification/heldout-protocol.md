# CellGuard - held-out evaluation protocol (pre-registered)

Registered: 2026-12-13, **before** any evaluation trial in the
held-out seed ranges below was run. This document is committed
to git before the run; the run uses the supervisor frozen at
the commit named below. Any change to this protocol after
registration would be a new protocol, not an amendment.

## Why this exists

Every number published for CellGuard before today comes from
campaigns that were visible while the code was being written:
the scripted scenarios, the 59-trial randomized suite and the
3,000-trial scale run. Those are development evidence. This
protocol defines a separate **held-out evaluation**: fresh
generator seeds that have never been run in any form, a frozen
supervisor, exactly one execution, and full publication of the
outcome - including any miss, with its reason, and no
fix-and-rerun inside this evaluation.

## What "tuning" has and has not happened (stated plainly)

- The five thresholds (cell OV > 4.25 V, cell UV < 2.80 V,
  OT > 60 C, pack plausibility > 0.30 V, sensor silence
  > 250 ms) are engineering design values. They are present,
  unchanged, in the repository's initial commit (eb0327e) and
  in every commit since; `git log -p -- src/bms_sup.c` shows
  no threshold was ever modified. **No supervisor parameter
  has ever been adjusted in response to any campaign's
  results.**
- The one defect a campaign did produce was in the test
  harness, not in a detection parameter: a finished generator
  looked like a dead sensor, fixed at protocol level with an
  explicit END message (RESULTS.md, "Design note caught by
  testing").
- Nevertheless the earlier campaigns are **not** retroactively
  called held-out: their results were seen during development.
  The held-out claim applies only to the evaluation defined
  here. (A post-hoc split of the old 3,000-trial logs into
  "tuning" and "evaluation" halves was considered and
  rejected: a split chosen after the results are known is not
  a held-out set, and this document does not pretend
  otherwise.)

## The split

The generator is deterministic per seed: fault type is
`seed % 6` (OV/UV/OT/MM/FREEZE/NONE), and the target cell,
injection sample, step/ramp style, magnitude and (in `trial2`
mode) the ambient / degraded-cell / noise draws all come from
the seeded PRNG. A seed range therefore defines a scenario
set, and consecutive ranges of 1,500 seeds contain exactly
250 scenarios of each fault type.

| Set | Seeds | Mode | Pack | Status |
|-----|-------|------|------|--------|
| development (scripted + stats suite) | 1-35, 101-124 | trial | 16 / 4 cells | run, published |
| development (scale run) | 1000-2499 | trials (classic) | 8 cells | run, published |
| development (scale run) | 5000-6499 | trials2 (condition axes) | 16 cells | run, published |
| **held-out evaluation** | **20000-21499** | trials (classic) | 8 cells | **this protocol** |
| **held-out evaluation** | **30000-31499** | trials2 (condition axes) | 16 cells | **this protocol** |
| A/B comparison (separate experiment) | 40000-40599 | trials (classic) | 8 cells | this protocol |

The held-out ranges are disjoint from every range ever run.
They are fresh draws from the same generator distribution -
the same relationship a held-out test set has to a training
set: unseen instances, frozen system, one evaluation.

## Frozen system

- Supervisor and generator source: commit **962b314**
  (instrumentation for the A/B metrics; enforce-mode rules,
  thresholds and grading identical to b194605, from which the
  development numbers were produced - the canonical
  guest-test.sh suite is re-run on the frozen binaries before
  the evaluation, as a regression gate, and its output is
  committed with the results).
- Binaries: built from that commit with `./build-qnx.sh`
  (QNX SDP 8.0, qcc x86_64), deployed to the QNX 8.0 QEMU
  guest exactly as in the scale run (2 ms burst pace; the
  canonical 50 Hz suite remains the pacing-realistic
  evidence).

## Execution rules

1. The evaluation batches run **exactly once**, in this
   order: classic held-out batch, condition held-out batch.
2. No source, threshold or harness change between this
   registration and the end of the evaluation run. (An
   operational failure - guest crash, lost log - may be
   re-run only if no trial results were produced, and the
   fact is recorded with the results.)
3. All 3,000 trials are published: per-fault detection,
   latencies, false positives, per-batch and per-ambient
   breakdowns, and the raw TRUTH/TRIAL logs.
4. A missed fault, if any, is published with a reason
   analysis (which rule, which scenario parameters). A miss
   is **not** followed by a fix and a re-run under this
   protocol; fixing starts a new development cycle that
   would need a new held-out set.

## A/B comparison (monitor vs enforce)

Same frozen supervisor, same seed range (40000-40599, 600
trials, classic mode), identical generator streams (the
analysis asserts the two TRUTH streams are identical). The
only difference is the supervisor's mode flag:

- **enforce** (the shipped configuration): a detected fault
  opens the contactor.
- **monitor**: rules are evaluated and graded identically,
  but the contactor never opens.

Reported per fault type: detection (expected to be identical
- detection is not what differs), trials in which the
contactor opened, out-of-envelope samples delivered while the
contactor was closed (`exposed`), and sensor-silence exposure
(`sens_exposed_ms`: gap at opening under enforce, full
silence under monitor). This is the CellGuard analogue of a
detect-only vs firewall comparison: it measures what the
contactor action itself prevents.

## Threshold-only baseline (definition, for the comparison)

The baseline is a supervisor with only the three value
thresholds - cell OV > 4.25 V, cell UV < 2.80 V,
OT > 60 C - and nothing else: no pack-plausibility rule, no
sensor-timeout rule, no contactor state machine. Its
detection is recomputed from the same TRIAL logs (development
scale run and this held-out evaluation): a trial counts as
baseline-detected iff the corresponding threshold counter
fired (for MM and FREEZE trials: iff any threshold counter
fired). No separate baseline run is needed, because the
counters record every rule's firing on identical input.
