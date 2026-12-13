# CellGuard - blind-spot measurement protocol (pre-registered)

Registered: 2026-12-13, **before** any plausible-liar trial
was run. This document is committed to git before the run.
Any change to this protocol after registration would be a
new protocol, not an amendment.

## Why this exists

Every fault CellGuard has ever been graded on announces
itself: a value leaves the envelope (OV / UV / OT), the pack
total disagrees with the cells (MM), or the stream stops
(FREEZE). A different class of sensor failure does none of
that: the channel keeps streaming plausible, in-envelope
values that are simply wrong - a **plausible liar**. The
held-out evaluation (verification/heldout-protocol.md)
cannot say anything about this class, because its generator
has no such fault. This protocol defines a separate,
small measurement whose only question is: **where exactly
is the boundary of what the supervisor cannot see?**

## The two liar modes (new injection codes)

Added to the generator only, in the existing marker scheme
(src/bms.h): `INJ_DRIFT 6`, `INJ_STUCK 7`. The supervisor's
five detection rules and all five thresholds are
**unchanged, byte for byte**; the supervisor change is
grading-only (the END-of-trial grading switch learns what
"detection" means for codes 6 and 7, and a DRIFT trial's
pack-plausibility firing is attributed as its detection
latency). No rule, threshold or contactor behaviour changes
for codes 0-5, and the canonical guest-test.sh suite is
re-run on the rebuilt binaries as a regression gate before
the campaign.

Both modes share one structural assumption, stated plainly:
**pack_v is generated from the true cell values** - the
pack measurement is an independent path, as it is in the
existing MM design. If pack_v were derived from the same
lying front-end as the cell channels, the pack-plausibility
rule could never fire and the blind spot would be total;
that consistent-chain variant is out of scope here and is
named as a scope limit, not measured.

- **DRIFT (6)** - one cell channel's reported value walks
  away from its true value linearly from the injection
  sample: deviation = dir x min(cap, rate x k). Draws from
  the seeded PRNG: rate in {0.002, 0.004, 0.008, 0.016}
  V/sample, cap in {0.20, 0.35, 0.50} V, dir up or down.
  The reported value is clamped to [2.90, 4.20] V, strictly
  inside the OV/UV envelope, so no value threshold can
  fire; only the pack cross-check can notice, and only
  once the deviation exceeds its 0.30 V tolerance.
- **STUCK (7)** - one cell channel's reported value freezes
  at its last honest reading (a plausible ~3.7 V) while the
  true value moves away underneath it (charge/discharge
  trend: dir x excursion, reaching full excursion 40
  samples after injection and holding). Excursion drawn
  from {0.15, 0.30, 0.45} V. The stream never stops, so
  the silence rule cannot fire - this is the in-envelope
  freeze, distinct from INJ_FREEZE (stream silence). Only
  the pack cross-check can notice, again only past 0.30 V
  of accumulated deviation.

The generator tracks the realized maximum deviation
|reported - true| of the target channel per trial and
prints it on a LIARDEV line; that number, not the drawn
parameters, is what detection is graded against.

## Fixed conditions

| Item | Value |
|------|-------|
| Seeds | 60000-60089 (90 trials; never used in any prior campaign) |
| Fault per seed | seed % 3 -> DRIFT / STUCK / NONE (30 each) |
| Pack | 8 cells |
| Trial length | 80 samples, injection sample 22-45 (seeded) |
| Pace | 2 ms burst (as in the scale / held-out batches; these modes involve no wall-clock channel, so per-sample logic is pacing-independent) |
| Supervisor | stats mode, enforce configuration, one session |
| Runs | exactly once; the guest-test.sh gate runs first and is not part of the measurement |

## Predictions (registered in advance)

- **P1** No liar trial fires OV, UV, OT or SENS: reported
  values stay in [2.90, 4.20] V, temperatures are nominal,
  the stream is never silent.
- **P2** A DRIFT trial is detected (FAULT_MM fires) if and
  only if its realized max deviation exceeds 0.30 V.
- **P3** A STUCK trial is detected (FAULT_MM fires) if and
  only if its realized max deviation exceeds 0.30 V.
- **P4** All 30 NONE trials grade completely clean.

If the predictions hold, the blind spot is exactly the set
of in-envelope lies whose pack discrepancy stays at or
below the 0.30 V plausibility tolerance - for a single
channel, any lie smaller than 0.30 V, held for any
duration. The campaign measures that boundary; it does not
assume it. Any prediction failure is published with its
reason, and is not followed by a fix-and-rerun under this
protocol.
