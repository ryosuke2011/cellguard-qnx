# CellGuard BMS Supervisor - safety case

This document states what "fails safe" means for CellGuard,
claim by claim. Each claim names the mechanism that enforces
it and the measured evidence behind it. All numbers are from
RESULTS.md and the committed verification/ logs; nothing here
is asserted without a pointer to evidence. The limits at the
end are part of the safety case, not fine print.

## System and safe state

Two QNX processes: `bms_gen` (sensor source) streams pack
samples to `bms_sup` (supervisor) over synchronous message
passing. The supervisor evaluates five rules on every sample
(cell overvoltage > 4.25 V, cell undervoltage < 2.80 V,
overtemperature > 60 C, pack plausibility
|sum(cells) - pack voltage| > 0.30 V, sensor timeout
> 250 ms) and owns the contactor state machine.

**Safe state: contactor OPEN** (pack disconnected). The
contactor is open at boot and can only close after 20
consecutive clean samples.

## Claims

### SC-1 - An out-of-envelope pack is disconnected on the first bad sample

- Mechanism: rules are evaluated on every received sample,
  in the supervisor, before anything else is done with the
  sample. Transport is synchronous `MsgSend`/`MsgReceive`:
  the generator blocks until the supervisor has taken the
  sample, so no queue of unchecked samples can build up
  between the sensor and the checker.
- Evidence: scripted scenarios - OV, UV, OT and MM each fire
  with detection latency **0 samples** (RESULTS.md "Scripted
  scenarios", gated by QNX Forge, 14/14 checks PASS). Scale
  run: step faults - whose first injected sample is already
  out of envelope - were detected at latency 0 in **982 of
  982 trials** (RESULTS.md "Re-analysis"). Ramp faults were
  detected on the first sample actually out of envelope
  (latency equals the ramp's own crossing time, max 4
  samples, 1,018/1,018 detected). Held-out evaluation
  (pre-registered, unseen seeds, frozen supervisor): step
  faults again latency 0 in **991 of 991 trials**, ramps
  1,009/1,009 with max 4 samples, and 2,500/2,500 fault
  trials detected overall (RESULTS.md "Held-out
  evaluation").

### SC-2 - Sensor silence disconnects the pack within a bounded time

- Mechanism: the supervisor waits on `MsgReceive` with a
  100 ms `TimerTimeout` and measures the inter-sample gap on
  `CLOCK_MONOTONIC`. Silence longer than 250 ms raises
  FAULT_SENS and opens the contactor. Detection depends on
  the *absence* of messages, so a hung, dead or disconnected
  sensor process cannot suppress it - and cannot fake it
  away either, because end-of-stream is a distinct protocol
  message (END), not silence (see SC-5).
- Evidence: scripted 1 s freeze caught at a 303 ms gap.
  Scale run: 500 FREEZE trials, detection latency p50
  303 ms, p95 303 ms, max 315 ms (RESULTS.md "Scale run").

### SC-3 - A healthy pack is never disconnected

- Mechanism: thresholds sit outside the healthy envelope by
  design, including the degraded envelope used in testing
  (one cell sagging 0.15-0.30 V, per-sample sensor noise up
  to 0.03 V, ambient -10 to 40 C). A rule fires only on a
  sample that is actually out of envelope (SC-1's step
  result cuts both ways: no unchecked bad sample, and no
  firing on a good one).
- Evidence: **0 false-positive trials in 3,000** randomized
  trials. All 250 no-fault trials of the condition batch
  carried a degraded cell and 182 also carried sensor noise;
  none produced a single fault counter of any rule.
  Detection stayed 100% at every ambient temperature
  (-10/0/25/40 C), so the margin is not bought by
  desensitising the rules in the cold or the heat. The
  held-out evaluation repeated this on unseen seeds: 0
  false positives in another 3,000 trials, including 250
  no-fault condition trials that all carried a degraded cell
  (189 also carried sensor noise), and 100% detection at
  every ambient (RESULTS.md "Held-out evaluation").

### SC-4 - Recovery cannot flap

- Mechanism: one fault opens the contactor immediately;
  re-closing requires a fresh run of 20 consecutive clean
  samples (1 s at the canonical 20 Hz). There is no instant
  or partial recovery path in the state machine.
- Evidence: scripted freeze scenario - fault opens the
  contactor, sensor returns, 20 clean samples pass,
  contactor re-closes (transitions=3 across the scenario:
  initial close, fault open, recovery close). State machine
  diagram in README.md.

### SC-5 - The checker does not depend on the checked process

- Mechanism: the supervisor is a separate process; the two
  share no memory. The kernel copies each sample into the
  supervisor's address space, so a corrupt generator can
  only send samples - every one of which is checked - and
  cannot reach the rule state or the contactor state. The
  contactor state machine exists only in the supervisor.
- Evidence: architecture (README.md, src/bms_sup.c,
  src/bms_gen.c). The one protocol confusion this design
  produced in testing - a *finished* generator looking like
  a *dead* sensor - was fixed at protocol level with an
  explicit END message, precisely so that the fail-safe
  reaction to silence (SC-2) never has to be weakened to
  accommodate the harness (RESULTS.md "Design note caught
  by testing").

### SC-6 - The evidence itself is auditable

- Mechanism: verification runs through QNX Forge; the
  committed report pins the exact binaries (SHA-256) that
  produced the results. The randomized campaign grades each
  trial against the generator's own injection marker - the
  ground truth travels inside the protocol - and the raw
  TRUTH/TRIAL logs are committed.
- Evidence: forge-report/ (14/14 PASS). Any reader can
  recount all 3,000 trials from the raw logs with
  `tools/analyze_scale.py`; it re-derives every published
  aggregate and aborts on any mismatch (run 2026-12-13:
  full match). The held-out campaign is auditable the same
  way (`tools/analyze_heldout.py`,
  `verification/heldout-results.json`), including its
  operational incidents: batch 2 was completed across two
  supervisor sessions after a console disconnect killed its
  first generator, and that composition - 928 + 572 trials,
  no seed graded twice, no grade discarded - is disclosed
  in RESULTS.md, not smoothed over.

### SC-7 - Detection without disconnection is not the safety function

- Mechanism: the rules and the contactor live in the same
  process on purpose: the sample that trips a rule opens
  the contactor in the same processing step. A monitor-only
  variant of the supervisor (same code, `monitor` flag)
  evaluates and grades identically but never opens the
  contactor - it exists to measure what the action adds.
- Evidence: A/B on identical streams (600 trials, seeds
  40000-40599; RESULTS.md "A/B: monitor vs enforce").
  Detection was identical in both modes (500/500 fault
  trials). Under enforce, out-of-envelope samples delivered
  while the contactor was still closed totalled exactly
  **400 - one per value-fault trial**, the tripping sample
  itself. Under monitor the same streams delivered
  **18,177** (mean ~45 per trial, the rest of each 80-sample
  trial). For sensor silence, enforce opened at detection
  (mean 303.6 ms of silence borne); monitor left the pack
  connected through the whole hold (mean 543.6 ms, max
  801 ms) and never opened at all.

## Evaluation discipline

The thresholds in this document are design values, present
unchanged in the repository's initial commit; no supervisor
parameter has ever been adjusted in response to a campaign's
results (the one defect a campaign produced was in the test
harness, fixed at protocol level - SC-5). The campaigns
behind SC-1 to SC-3 were nevertheless run during
development, so a separate held-out evaluation was
pre-registered (`verification/heldout-protocol.md`,
committed before the run): unseen seed ranges, a frozen
supervisor, a single execution, and full publication -
2,500/2,500 detected, 0 false positives, with the
operational incidents of the run disclosed alongside
(RESULTS.md "Held-out evaluation"). A post-hoc split of the
development logs into "tuning" and "evaluation" halves was
considered and rejected: a split chosen after the results
are known is not a held-out set.

## Assumptions and limits

- **Synthetic cell model.** All streams are generated, not
  recorded from real cells; there is no hardware-in-the-loop
  and no real battery. The claims above are about the
  supervisor's behaviour given its input stream, not about
  electrochemistry.
- **QEMU guest.** Timing evidence (notably the FREEZE wall
  clock) was measured on a QNX 8.0 QEMU x86_64 guest, not on
  automotive hardware.
- **Burst pace in the large campaigns.** The scale run and
  the held-out evaluation ran at a 2 ms burst pace;
  per-sample logic is pacing-independent, and the FREEZE
  hold is wall-clock in the generator in both modes, but
  the canonical 50 Hz suite (59 trials, 49/49) is the
  pacing-realistic evidence and is the one gated by Forge.
- **Design-value thresholds.** The five thresholds are
  engineering design values for this prototype. No claim of
  ISO 26262 (or any standard) compliance is made; a
  production BMS would need a hazard analysis, ASIL-rated
  development and redundant supervision that this entry does
  not have.
- **Single supervisor.** There is no redundant checker; the
  supervisor process itself is trusted, which is exactly the
  part a production design would duplicate.
- **Plausible-liar blind spot (measured, 2026-12-13).**
  No rule compares a channel against its own history, so a
  single channel that reports in-envelope values deviating
  from the truth is detected only by the pack cross-check,
  and only once the deviation exceeds 0.30 V. Measured
  (pre-registered, verification/blindspot-protocol.md):
  drifts capped at 0.20 V and channels frozen at a
  plausible value while the truth moves up to ~0.28 V are
  never detected, for any duration. Closing this needs a
  per-channel plausibility/staleness model, which this
  entry does not have. Full results: RESULTS.md,
  "Blind-spot measurement".
