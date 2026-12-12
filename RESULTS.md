# CellGuard BMS Supervisor - verification results
# (2026-12-11, QNX 8.0 QEMU x86_64 guest, via QNX Forge: all 14 checks PASS;
#  2026-12-12 brush-up: 3,000-trial scale run - see the last section)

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
