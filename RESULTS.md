# CellGuard BMS Supervisor - verification results
# (2026-12-11, QNX 8.0 QEMU x86_64 guest, via QNX Forge: all 14 checks PASS;
#  2026-12-12 brush-up: 3,000-trial scale run;
#  2026-12-13: held-out evaluation, monitor/enforce A/B and the
#  threshold-only baseline - see the last three sections;
#  2026-12-13: blind-spot (plausible-liar) campaign - see the
#  Blind-spot measurement section; forge-report/ regenerated
#  against the post-blind-spot binaries, 14/14 PASS;
#  2026-12-13: real-data validation on NASA PCoE measured
#  battery traces - see the last section)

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

## Blind-spot measurement (2026-12-13, pre-registered)

Every fault above announces itself: a value leaves the
envelope, the pack total disagrees, or the stream stops.
This section measures the opposite class - a **plausible
liar**: one cell channel that keeps streaming in-envelope
values that are wrong. Protocol:
`verification/blindspot-protocol.md`, committed before the
run (7030ce6); predictions P1-P4 were registered in advance.
Two new generator modes (codes 6/7 in the existing marker
scheme; the supervisor's five rules and thresholds are
unchanged - its diff is grading-only for the new codes, and
the canonical guest-test.sh suite was re-run on the rebuilt
binaries as a regression gate: **14/14 PASS**,
`verification/blindspot-gate.log`):

- **DRIFT** - the reported value of one channel walks away
  from its true value (rate 0.002-0.016 V/sample, cap
  0.20/0.35/0.50 V, either direction), clamped to
  [2.90, 4.20] V so no value threshold can fire.
- **STUCK** - the reported value freezes at its last honest
  reading while the true value trends away underneath it
  (excursion 0.15/0.30/0.45 V). The stream never stops, so
  the silence rule cannot fire - the in-envelope freeze,
  distinct from INJ_FREEZE.

In both modes pack_v is generated from the true cell
values (the independent pack path of the MM design; a liar
that also owned the pack reading would blind even the
cross-check - named here as a scope limit, not measured).
90 trials, seeds 60000-60089 (never used before), 8 cells,
one stats session, run exactly once. Raw logs:
`verification/blindspot-gen.log` (TRUTH + LIARDEV),
`verification/blindspot-sup.log` (TRIAL); aggregation by
`tools/analyze_blindspot.py` into
`verification/blindspot-results.json`; the generator's
deviation arithmetic is replicated on the host by
`tools/replicate_liardev.py` (matches all 90 LIARDEV lines
to print precision).

**Result: the blind spot is exactly the pack-plausibility
tolerance.** Across all 90 trials the OV, UV, OT and SENS
counters never fired - not once, in any mode (prediction
P1 holds). The only rule that ever fired was FAULT_MM.

| Mode | Trials | Detected | How |
|------|--------|----------|-----|
| DRIFT | 30 | 9 | all FAULT_MM, contactor opened in all 9 |
| STUCK | 30 | 24 | all FAULT_MM, contactor opened in all 24 |
| NONE | 30 | 0 (correct) | no counter of any rule in any trial (P4 holds) |

- **DRIFT**: detection is an exact step function of the
  realized deviation (P2 holds, no exceptions): every
  trial whose deviation crossed 0.30 V was detected
  (smallest detected 0.304 V), and none at or below was
  (largest undetected 0.288 V). The 21 undetected include
  all 7 trials capped at 0.20 V - lies that by construction
  can never cross, however long they persist - and slow
  drifts (0.002 V/sample) that reached only ~0.09-0.11 V
  inside the 80-sample window. Detection latency equals
  the crossing time (18 samples at 0.016 V/sample, 37 at
  0.008): the supervisor fires on the crossing sample.
- **STUCK**, by drawn excursion: 0.15 V -> **0/4 detected**
  (realized deviation 0.150-0.162 V); 0.45 V -> **15/15**
  (realized 0.418-0.470 V); 0.30 V -> 9/11. The 0.30 group
  is the boundary itself: realized deviation is the
  excursion plus/minus the pattern phase (up to 0.02 V),
  and four trials landed within 2e-7 of exactly 0.300 V
  (replication-verified) and split 3 detected / 1 not on
  float32 summation rounding inside the supervisor's pack
  sum. One further 0.30 trial realized only 0.277 V (trend
  window and phase) and was not detected. Every trial that
  realized >= 0.310 V was detected; none at <= 0.277 V
  was. P3 therefore holds everywhere except exactly at
  the tolerance, where the outcome is rounding noise -
  stated as such, not smoothed over. (The TRIAL line's
  det_lat_samples is -1 for STUCK trials by grading
  design: latency is attributed only to a trial's own
  rule code, and to DRIFT via MM. STUCK detection is
  recorded by the faults_mm counter.)

**Why the invisible lies are invisible** - no rule compares
a channel against its own history: there is no per-channel
staleness or plausibility check. OV/UV bound only the
reported value, which the liar keeps plausible; SENS
watches the stream, which never stops; OT is uninvolved.
The pack cross-check is the sole witness, and its
tolerance defines the blind spot: **a single-channel lie
whose pack discrepancy stays below 0.30 V - a permanent
0.20 V drift, a channel frozen at a plausible value while
the truth moves a quarter of a volt - is undetectable by
this supervisor, for any duration.** The threshold-only
baseline of the previous section detects **0 of the 54**
liar fault trials (its three counters are zero everywhere
in this campaign): on this fault class the plausibility
rule is the difference between 33 detections and none.

### Operational incidents (recorded under the protocol)

1. First driver attempt: the QEMU binary was absent (the
   VM had been replaced since the morning's runs - the
   known disappearance pattern). Reinstalled
   qemu-system-x86 8.2.2 via apt, which required the
   authenticated egress proxy (the stock apt proxy config
   stalls). Zero trials produced.
2. Second attempt: the guest deploy curl failed
   (connection refused) - a freshly booted guest mounts
   its disk (~16 s) well before its network can fetch
   (~38 s), and the readiness probe only checked the disk.
   The driver was amended to retry the deploy until the
   fetch path answers. Zero trials produced. The campaign
   then ran exactly once, as registered.

## Real-data validation (2026-12-13, pre-registered)

Every campaign above runs on generator-invented traces. This
one replays **measured** data through the unmodified
supervisor. Protocol: `verification/realdata-protocol.md`,
committed before the run (6d06c01); predictions P1-P4 were
registered in advance.

**Data.** NASA Ames PCoE "Battery Data Set" (Saha & Goebel,
2007): four Li-ion 18650 cells (B0005, B0006, B0007, B0018)
discharged at 2 A at room temperature, measured terminal
voltage / current / temperature time series, 168 / 168 / 168 /
132 discharge cycles (provenance, retrieval and SHA-256:
`verification/realdata/PROVENANCE.md`). The data set holds
single cells, not packs, so the pack under test is an
**assembly of four real cell traces**: the j-th discharge
cycle of each battery, each resampled by linear interpolation
to 200 points over its own measured duration and aligned by
sample index (16 quartets spread over the cells' common
life). temp[0]/temp[1] are B0005's and B0006's measured
temperature traces. `pack_v` is the sum of the true cell
voltages (the independent pack path), exactly as in the
liar design. The adapter is `tools/prepare_realdata.py`;
its output, `verification/realdata/pack-replay.txt`, is
committed and reproduces the campaign byte for byte.

**Method.** 64 envelope trials (8 fault classes x 8, on the
prefix of each quartet inside the supervisor's envelope -
first sample where any cell falls below 2.90 V ends the
prefix; realised lengths 160-187 samples) plus one
full-range scope probe, streamed by the new `bms_gen replay`
mode at 2 ms pace into one stats-mode supervisor session.
The supervisor is byte-identical to the blind-spot build;
the regression gate (canonical guest-test.sh) was re-run
first: **14/14 PASS** (`verification/realdata-gate.log`).
Raw logs: `verification/realdata-gen.log` (TRUTH + LIARDEV),
`verification/realdata-sup.log` (TRIAL); aggregation by
`tools/analyze_realdata.py` into
`verification/realdata-results.json`. Run exactly once;
TRUTH and TRIAL counts asserted (65 = 65).

| Class | Trials | Detected | False-positive trials |
|-------|--------|----------|-----------------------|
| OV    | 8 | **8** | 0 |
| UV    | 8 | **8** | 0 |
| OT    | 8 | **8** | 0 |
| MM    | 8 | **8** | 0 |
| FREEZE| 8 | **8** | 0 |
| DRIFT | 8 | 4 | 0 |
| STUCK | 8 | **8** | 0 |
| NONE  | 8 | 0 firings of any rule, in any trial | - |

![Real-data validation results: per-class detection over 64 NASA PCoE envelope trials - OV, UV, OT, MM, FREEZE and STUCK 8/8, DRIFT 4/8 (the measured blind spot), NONE 0 firings](verification/realdata-detection-chart.png)

(Figure generated from `verification/realdata-results.json`
by `tools/plot_realdata_figures.py`; no new measurement.)

- **P1 holds.** The five announced faults behave on real
  traces exactly as on synthetic ones: 40/40 detected,
  detection latency 0-4 samples (means 0.6-1.4 by class),
  FREEZE caught by the silence rule at gap 302-303 ms.
  The real baseline underneath the faults - four aged cells
  with different capacities, real measurement noise, the
  load-step transient at discharge start - changed nothing.
- **P2 holds.** The 8 fault-free real traces produced **zero
  firings of any rule**: no false OV/UV from measurement
  noise, no false MM from float summation over real values,
  no false OT (measured cell temperatures peak at ~41 C,
  far under the 60 C threshold).
- **P3 holds.** DRIFT detection is again the exact 0.30 V
  step function of the realised deviation, no exceptions:
  detected at max_dev 0.350 / 0.500 / 0.500 / 0.350 V,
  undetected at 0.200 / 0.266 / 0.200 / 0.200 V - the same
  blind spot, at the same place, on real data.

  ![DRIFT liar detection against realised deviation: synthetic campaign (30 trials) and real NASA PCoE traces (8 trials) form the same step function at the 0.30 V pack-plausibility tolerance](verification/drift-step-chart.png)

  (Both series plotted from the committed aggregations -
  `verification/blindspot-results.json` and
  `verification/realdata-results.json` - by
  `tools/plot_realdata_figures.py`, which asserts the step
  property from the data before drawing it.)
- **P4 fails - and the reason is measured, not spun.** The
  prediction was that a frozen channel would drift too
  slowly against a real curve to reach 0.30 V inside the
  window. In fact the frozen channel is compared against
  the **whole remaining fall** of its real trace inside the
  envelope segment (freezes at samples 23-45 of 160-187):
  realised deviations were 0.446-0.812 V, all past the
  tolerance, so STUCK was caught 8/8, every time by
  FAULT_MM. The synthetic campaign's 0.15 V excursion group
  (0/4 detected) has no analogue here because a real
  discharge does not stop falling after 0.15 V.
- **Scope probe (not in the rates above).** Quartet 0 at
  full range, no envelope clip, no injection: FAULT_UV
  fired 4 times, once as each cell crossed 2.80 V on its
  way to its real cut-off (2.7 / 2.5 / 2.2 / 2.5 V). That
  is the rule working as specified outside the stated
  envelope, measured and published rather than clipped
  away in silence - the envelope trials above end at
  2.90 V precisely so that "no false positives" is a claim
  about in-envelope operation only.

Net: on measured battery data the supervisor detects every
announced fault and every fast liar it detected on synthetic
data, stays silent on fault-free real traces, and keeps
exactly the one blind spot the synthetic campaign mapped -
a lie that never grows past 0.30 V of pack discrepancy.
