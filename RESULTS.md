# CellGuard BMS Supervisor - verification results
# (2026-12-11, QNX 8.0 QEMU x86_64 guest, via QNX Forge: all 14 checks PASS;
#  2026-12-12 brush-up: 3,000-trial scale run;
#  2026-12-13: held-out evaluation, monitor/enforce A/B and the
#  threshold-only baseline - see the last three sections)

## Scripted scenarios

20 Hz pack stream, 120 samples per scenario. Detection latency is
measured exactly: the generator marks the first injected sample,
and the supervisor reports (fault sample - marked sample).

| Scenario | Result | Evidence (FINAL line) |
|----------|--------|-----------------------|
| normal | contactor CLOSED, zero faults | samples=120 faults all 0, transitions=1 (initial close after 20 clean samples) |
| overvoltage (cell 4.40 V) | FAULT_OV, contactor OPEN | faults_ov=1, **det_lat_samples=0** |
| undervoltage (cell 2.50 V) | FAULT_UV, contactor OPEN | faults_uv=1, **det_lat_samples=0**, transitions=2 |
| overtemp (75 C) | FAULT_OT, contactor OPEN | faults_ot=1, **det_lat_samples=0** |
| pack mismatch (+1.0 V) | FAULT_MM, contactor OPEN | faults_mm=1, **det_lat_samples=0** |
| sensor freeze (1 s silence) | FAULT_SENS fail-safe, then recovery | faults_sens=1, detected at gap=303 ms; sensor recovered, 20 clean samples -> **contactor CLOSED again**, transitions=3 |

All five safety rules are now verified by a scripted scenario,
including undervoltage (previously implemented but unexercised).

## Randomized fault-injection statistics

Method: one supervisor in `stats` mode serves a sequence of
generator trials. Each trial streams 80 samples at 50 Hz (the
faster rate bounds guest time; latencies below are in samples).
The fault type is fixed by seed (seed % 6 -> OV/UV/OT/MM/FREEZE/
NONE) while the target cell, injection sample (22-45), style
(step or ramp) and magnitude are chosen by a seeded PRNG. The
generator's injection marker is the ground truth: after each
trial the supervisor grades itself against the marker (detected
= the matching rule fired, false positive = any other rule
fired) and prints a TRIAL line. 59 trials total.

| Pack | Trials | Fault trials | Detected | Missed | False-positive trials |
|------|--------|--------------|----------|--------|-----------------------|
| 16 cells | 35 | 29 | **29 (100%)** | 0 | 0 |
| 4 cells | 24 | 20 | **20 (100%)** | 0 | 0 |

Per-type detection (both pack sizes combined): OV 9/9, UV 10/10,
OT 10/10, MM 10/10, FREEZE 10/10. The 10 NONE trials produced no
faults at all.

Detection latency, value faults (samples, detected trials only):
- 16 cells: min 0, mean 0.70, max 2 (step faults detect on the
  injection sample; ramps detect when the threshold is crossed)
- 4 cells: min 0, mean 0.88, max 4

Sensor-freeze latency (wall clock, threshold is a 250 ms gap):
- 16 cells: min 302 ms, mean 302.5 ms, max 304 ms (6 trials)
- 4 cells: min 302 ms, mean 302.3 ms, max 303 ms (4 trials)

Raw TRIAL lines are printed by the guest test; the aggregation
is done in guest-test.sh and gated by the Forge checks
stats-16cell-detection-complete, stats-16cell-no-false-positives,
stats-4cell-detection-complete, stats-4cell-no-false-positives
and stats-trial-count-match (TRUTH count == TRIAL count).

## Design note caught by testing
The first Forge run showed a spurious sensor fault in every
scenario: the supervisor outlived the generator, and a finished
generator looks exactly like a dead sensor (which, fail-safe, it
must). The fix is protocol-level, not a threshold tweak: the
generator now sends an explicit END message, and end-of-stream is
no longer conflated with sensor death. The fail-safe itself was
never wrong - the harness was.

## Scale run (2026-12-12 brush-up): 3,000 randomized trials

The 59-trial statistics above were extended to **3,000 trials**
in one stats-mode supervisor session (driver
`tests/run_scale.py`; raw logs `verification/scale-*.log`,
aggregation `verification/scale-results.json`):

- **1,500 classic trials** (seeds 1000-2499, 8 cells) - the
  original trial design, batch-driven from one generator
  process.
- **1,500 condition-axis trials** (seeds 5000-6499, 16 cells)
  - a new generator mode (`trial2`) adding three axes drawn
  from the same seeded PRNG and reported on the TRUTH line:
  ambient temperature (-10 / 0 / 25 / 40 C), one degraded cell
  (baseline sag 0.15-0.30 V), and per-sample sensor noise
  (0-0.03 V). The axes are sized to stay inside the healthy
  envelope on their own, so a NONE trial under any condition
  must still grade clean.

Both batches ran at a 2 ms burst pace. Per-sample detection
logic is pacing-independent except the FREEZE channel, whose
hold is wall-clock in the generator in both modes; the
canonical 50 Hz suite above remains the pacing-realistic
evidence.

**Result: 2,500 fault trials, 2,500 detected (100%); 0
false-positive trials in 3,000.**

| Fault | Trials | Detected | Detection latency (samples): p50 / p95 / max / mean |
|---|---|---|---|
| OV | 500 | 500 | 0 / 3 / 3 / 0.81 |
| UV | 500 | 500 | 0 / 3 / 3 / 0.87 |
| OT | 500 | 500 | 1 / 4 / 4 / 1.18 |
| MM | 500 | 500 | 1 / 4 / 4 / 1.09 |
| FREEZE | 500 | 500 | wall clock: p50 303 ms, p95 303 ms, max 315 ms, mean 302.9 ms |
| NONE | 500 | 0 faults (correct) | - |

By ambient (condition batch): -10 C: 302/302 fault trials
detected; 0 C: 339/339; 25 C: 299/299; 40 C: 310/310 - and
zero false positives at every ambient, i.e. the degraded cell
and sensor noise never pushed a healthy pack over a threshold,
and cold/heat never hid a real fault.

## Re-analysis of the scale run (2026-12-13)

No new measurement: the committed raw logs were re-joined
(generator TRUTH lines x supervisor TRIAL lines, positionally -
the driver ran the classic batch first, then the condition
batch, against one supervisor session) by
`tools/analyze_scale.py`, and every aggregate published above
was recomputed. **The recomputation reproduces
verification/scale-results.json exactly** (per-fault counts,
per-ambient counts, all latency percentiles and means); the
script aborts on any mismatch. Full output:
verification/scale-analysis.json; chart:
verification/scale-results-chart.png (tools/plot_scale.py).

### Step vs ramp (value faults, 2,000 trials)

Latency is counted from the generator's injection marker. For
a step fault the first injected sample is already out of
envelope; for a ramp the value is inside the envelope until
the ramp crosses the threshold, so ramp latency is the
waveform's own crossing time.

| Fault | Step trials | Step detected | Step latency | Ramp trials | Ramp detected | Ramp latency p50 / max / mean |
|---|---|---|---|---|---|---|
| OV | 258 | 258 | **0 in every trial** | 242 | 242 | 1 / 3 / 1.68 |
| UV | 244 | 244 | **0 in every trial** | 256 | 256 | 1 / 3 / 1.69 |
| OT | 241 | 241 | **0 in every trial** | 259 | 259 | 2 / 4 / 2.27 |
| MM | 239 | 239 | **0 in every trial** | 261 | 261 | 2 / 4 / 2.08 |
| Total | 982 | 982 | min = p50 = p95 = max = **0** | 1,018 | 1,018 | mean 1.94, max 4 |

So the supervisor adds no detection delay of its own: across
982 step trials there is not one trial in which an
out-of-envelope sample passed unchecked, and the non-zero
latencies in the pooled statistics are entirely the ramps
reaching their thresholds.

### Per batch

Each batch independently covers every fault type 250 times:

| Batch | Trials | Per fault type | False-positive trials |
|---|---|---|---|
| classic (8 cells, seeds 1000-2499) | 1,500 | 250/250 detected, all six types | 0 |
| condition axes (16 cells, seeds 5000-6499) | 1,500 | 250/250 detected, all six types | 0 |

### No-fault trials under the condition axes

All 250 NONE trials of the condition batch carried a degraded
cell (baseline sag 0.15-0.30 V); 182 of them also carried
per-sample sensor noise (up to 0.03 V). **None of the 250
produced a single fault counter of any rule.** Together with
the classic batch, 500/500 no-fault trials graded completely
clean - the healthy-but-degraded pack stays inside its
envelope and the supervisor never trips on it.

## Held-out evaluation (2026-12-13, pre-registered)

The campaigns above were development evidence: their results
were visible while the code was being written. This section
is a separate, pre-registered **held-out evaluation**
(protocol: `verification/heldout-protocol.md`, committed
before the run). The supervisor was frozen at commit 962b314
- enforce-mode rules, thresholds and grading identical to the
code that produced the numbers above; the only change is the
A/B instrumentation described below. The evaluation seed
ranges (classic 20000-21499, condition 30000-31499) had never
been run in any form. Before the evaluation, the canonical
guest-test.sh suite was re-run on the frozen binaries as a
regression gate: **14/14 checks PASS**
(`verification/guest-test-2026-12-13.log`).

**Result: 2,500 fault trials, 2,500 detected (100%); 0
false-positive trials in 3,000.** There were no misses, so
the protocol's miss-publication rule has nothing to list.

| Fault | Trials | Detected | Detection latency (samples): p50 / p95 / max / mean |
|---|---|---|---|
| OV | 500 | 500 | 0 / 3 / 3 / 0.90 |
| UV | 500 | 500 | 0 / 3 / 3 / 0.85 |
| OT | 500 | 500 | 0 / 4 / 4 / 1.09 |
| MM | 500 | 500 | 1 / 4 / 4 / 1.14 |
| FREEZE | 500 | 500 | wall clock: p50 303 ms, p95 303 ms, max 313 ms, mean 302.99 ms |
| NONE | 500 | 0 faults (correct) | - |

Step vs ramp (value faults, 2,000 trials): step faults were
detected at latency **0 in 991 of 991 trials**; ramps
1,009/1,009, mean 1.97 samples, max 4 - the same shape as the
development scale run, on unseen seeds. Per batch: classic
1,250/1,250 and condition 1,250/1,250, each covering every
fault type 250 times, 0 false positives in both. Per ambient
(condition batch): -10 C 297/297, 0 C 331/331, 25 C 309/309,
40 C 313/313 fault trials detected, 0 false positives. All
250 NONE trials of the condition batch carried a degraded
cell (189 also carried sensor noise); none produced a single
fault counter.

Raw logs: `verification/heldout-gen1.log`,
`heldout-gen2.log`, `heldout-gen3.log` (TRUTH) and
`heldout-sup.log`, `heldout-sup2.log` (TRIAL); aggregation by
`tools/analyze_heldout.py` into
`verification/heldout-results.json` (the join validates
pack size and per-rule counters on every one of the 3,000
trials and asserts the totals above).

### Operational incidents (recorded under the protocol)

Three failures occurred around this evaluation; none produced
a published trial result, and they are recorded here rather
than edited out:

1. First driver attempt: the shared guest was down (serial
   socket absent). Zero trials produced.
2. Second attempt: commands reached the guest's boot shell
   before its disk was mounted and failed. Zero trials
   produced. The driver was rewritten to probe for a
   functional guest (mkdir on the guest disk), not just a
   shell prompt.
3. The evaluation run itself: batch 1 completed (1,500/1,500
   TRUTH, verified). Batch 2's generator had been started in
   the guest shell's foreground (the supervisor, started
   with nohup, was unaffected); when the driver's blocking
   console read timed out at 1,500 s and the console
   disconnected, the foreground generator was killed, after
   929 TRUTH lines of which 928 trials had been graded.
   Completion rule, decided from those counts only - before
   any per-trial result of batch 2 was inspected: **no seed
   is evaluated twice and no grade is discarded.** The 928
   graded trials stand as session 1; the never-graded
   remainder (seeds 30928-31499, 572 trials; seed 30928's
   TRUTH had been printed but its trial was interrupted
   mid-stream and produced no grade) was run once, in a
   fresh supervisor session, with the generator under nohup
   and progress polled. Batch 2 is therefore 928 + 572 =
   1,500 distinct held-out scenarios, each graded exactly
   once. All later runs in this project background the
   generator.

## A/B: monitor vs enforce (2026-12-13)

What does the contactor action itself add? 600 classic
trials (seeds 40000-40599, 8 cells) were streamed twice -
identical generator streams (the analysis asserts the two
TRUTH streams are identical) - once to the supervisor in its
shipped **enforce** configuration and once in **monitor**
mode: same rules, same grading, but a fault never opens the
contactor. Per-trial exposure is reported by the supervisor
itself (TRIAL fields `opened`, `exposed`,
`sens_exposed_ms`; instrumentation commit 962b314).

Detection is identical in the two modes - 500/500 fault
trials, 0 false positives - because detection is not what
differs. What differs is what the pack is exposed to:

| Fault | Trials | Detected (both modes) | Contactor opened: enforce / monitor | Out-of-envelope samples delivered while contactor CLOSED, per trial (mean): enforce / monitor |
|---|---|---|---|---|
| OV | 100 | 100 | 100 / 0 | 1.0 / 45.11 |
| UV | 100 | 100 | 100 / 0 | 1.0 / 45.85 |
| OT | 100 | 100 | 100 / 0 | 1.0 / 45.46 |
| MM | 100 | 100 | 100 / 0 | 1.0 / 45.35 |
| FREEZE | 100 | 100 | 100 / 0 | silence borne by a closed contactor: 303.6 ms mean (max 329) / 543.6 ms mean (max 801) |
| NONE | 100 | 0 (correct) | 0 / 0 | - |

Totals over the 400 value-fault trials: **400 exposed bad
samples under enforce vs 18,177 under monitor.** Under
enforce the count is exactly 1 per trial - the sample that
trips the rule is processed while the contactor is still
closed, and the contactor opens on that same sample. Under
monitor the fault value keeps being delivered for the rest
of the 80-sample trial. For FREEZE, enforce opens the
contactor at detection (~303 ms into the silence); monitor
detects at the same moment but the pack stays connected
through the whole generator hold (up to 801 ms) - and never
opens at all. A detector that only logs is not a supervisor;
this is the measured difference.

Raw logs: `verification/ab-gen.log`, `ab-gen2.log` (TRUTH,
asserted identical), `ab-enforce-sup.log`,
`ab-monitor-sup.log` (TRIAL); aggregation in
`verification/heldout-results.json` (same analysis run).

## Threshold-only baseline (recomputed, both campaigns)

Baseline, as defined in the protocol: a supervisor with only
the three value thresholds (cell OV > 4.25 V, UV < 2.80 V,
OT > 60 C) - no pack-plausibility rule, no sensor-timeout
rule, no contactor. Its verdicts are recomputed from the
same TRIAL logs (`tools/analyze_baseline.py`; a trial counts
as baseline-detected iff the corresponding threshold counter
fired), so the comparison is on identical input:

| Fault | Trials | CellGuard | Baseline | Trials | CellGuard | Baseline |
|---|---|---|---|---|---|---|
| | **scale run (development)** | | | **held-out evaluation** | | |
| OV | 500 | 500 | 500 | 500 | 500 | 500 |
| UV | 500 | 500 | 500 | 500 | 500 | 500 |
| OT | 500 | 500 | 500 | 500 | 500 | 500 |
| MM | 500 | 500 | **0** | 500 | 500 | **0** |
| FREEZE | 500 | 500 | **0** | 500 | 500 | **0** |
| NONE false positives | 500 | 0 | 0 | 500 | 0 | 0 |
| **all fault trials** | **2,500** | **2,500** | **1,500** | **2,500** | **2,500** | **1,500** |

Stated plainly: on the three value thresholds the baseline
is exactly as good as CellGuard - they are the same
thresholds, firing on the same samples. Everything above
60% comes from the two rules a threshold-only design does
not have (pack plausibility and sensor timeout), and the
baseline has no contactor action at all, which the A/B above
quantifies. The comparison tables are in
`verification/baseline-scale.json` and
`verification/baseline-heldout.json`.
