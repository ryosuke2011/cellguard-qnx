# Real-data validation protocol (pre-registered)

Written and committed **before** the real-data campaign is run.
Everything up to this commit is synthetic: the generator invents
the pack. This campaign replays **measured** cell data through the
unmodified supervisor and measures the same things the synthetic
campaigns measured — detection per fault class, and false
positives on fault-free traces.

## Data

NASA Ames Prognostics Center of Excellence (PCoE) "Battery Data
Set" (Saha & Goebel, 2007): four Li-ion 18650 cells (B0005,
B0006, B0007, B0018) cycled at room temperature (24 C ambient) —
charge 1.5 A CC to 4.2 V then CV to 20 mA; discharge 2 A CC to
2.7 / 2.5 / 2.2 / 2.5 V respectively; run to 30 % capacity fade.
Only **discharge** cycles are used. Each discharge cycle is a
measured time series of terminal voltage, current and cell
temperature. Full provenance (canonical source, retrieval URL,
SHA-256 of each .mat file, retrieval date) is recorded in
`verification/realdata/PROVENANCE.md`.

## Pack construction (adapter: tools/prepare_realdata.py)

The data set contains single cells, not packs. The pack under
test is **assembled from four real cell traces**: one discharge
cycle from each of the four batteries, each resampled by linear
interpolation to 200 points over its own measured duration and
aligned by sample index (normalised discharge progress).
temp[0] is B0005's measured temperature trace, temp[1] is
B0006's, resampled the same way. This construction is stated
wherever the results are stated: the cell-level data is real
measured data; the pack is an assembly of four real cells.

`pack_v` is the sum of the four **true** cell voltages (the
independent pack measurement path, as in the plausible-liar
design), plus the MM offset on MM trials only.

## Envelope segment

The supervisor's envelope is 2.80–4.25 V per cell; a real
discharge deliberately leaves that envelope at the end (cut-off
2.2–2.7 V). The main campaign therefore uses, per trial, the
prefix of the resampled quartet up to (not including) the first
sample where any cell falls below **2.90 V**, capped at 200
samples. The realised sample count is printed on every TRUTH
line. One additional full-range scope probe (below) documents
what happens outside the envelope instead of hiding it.

## Trials

64 envelope trials + 1 scope probe, streamed in one stats-mode
supervisor session by the replay generator mode
(`bms_gen replay`), pace 2 ms.

- **Quartets**: 16, at discharge-cycle ordinals
  round(linspace(0, 131, 16)) — the j-th discharge cycle of each
  battery, spread over the common life of the four cells.
- **Classes**: NONE, OV, UV, OT, MM, FREEZE, DRIFT, STUCK —
  8 trials each. Trial t (0-based) has class index t // 8 and
  uses quartet (2*(t//8) + (t%8)) % 16, so every class is
  measured on 8 distinct quartets.
- **Injection parameters** per trial come from a PRNG seeded
  70000 + t, drawn in the adapter, and printed on the TRUTH
  line: target cell (of 4), injection sample inj_at in
  [22, 45], style and magnitude in the same ranges as the
  synthetic trial/liar modes:
  - OV: step to 4.32–4.61 V, or ramp from 4.18 V at
    0.02–0.05 V/sample.
  - UV: step to 2.38–2.68 V, or ramp down from 2.87 V at
    0.02–0.05 V/sample.
  - OT: temp[1] step to 66–90 C, or ramp from 52 C at
    2–5 C/sample.
  - MM: pack_v offset step 0.50–1.49 V, or ramp
    0.10 + 0.05–0.12 V/sample capped at 1.60 V.
  - FREEZE: 300–800 ms of silence inserted before the
    inj_at sample.
  - DRIFT (plausible liar): reported = true + dir *
    min(cap, rate * k), rate in {0.002, 0.004, 0.008,
    0.016} V/sample, cap in {0.20, 0.35, 0.50} V, reported
    clamped to [2.90, 4.20] V; pack_v from true values.
  - STUCK (plausible liar): reported frozen at the last
    honest reading while the real trace continues; the
    realised max deviation is whatever the real curve does
    and is printed (LIARDEV). No synthetic excursion is
    imposed — if the real curve moves too slowly for the
    pack cross-check to see, that is the result.
- **Scope probe**: quartet 0, full 200 resampled samples with
  no envelope clip, no injection. It is **not** counted in the
  false-positive rate: below 2.80 V the cells are outside the
  supervisor's stated envelope, and UV firing there is the
  rule working as specified. The probe exists so the envelope
  boundary is measured and published, not implied away.

## Grading

Unchanged supervisor, unchanged grading: the injection marker
in the stream is the ground truth; the supervisor's TRIAL line
grades detection (matching rule fired; for DRIFT the pack
cross-check, for STUCK any rule) and false positives (any other
rule). NONE trials must produce zero firings of any rule to
count as clean; every firing on a NONE trial is reported
individually, with the sample and the value that caused it
where the logs allow.

## Predictions (registered in advance)

- P1: OV/UV/OT/MM/FREEZE detection on real traces matches the
  synthetic campaigns (8/8 each), because the injected faults
  are the same shapes; the real baseline underneath them is
  not expected to matter.
- P2: NONE trials are clean (0/8 with any firing). The risk
  registered against this prediction is measurement artefacts
  in the real data (spikes) — if one fires, it is reported,
  not filtered.
- P3: DRIFT detection tracks the 0.30 V pack tolerance as in
  the synthetic blind-spot campaign (detected iff the realised
  deviation crosses 0.30 V).
- P4: STUCK detection will be **worse** than in the synthetic
  campaign: a resampled real discharge curve moves slowly, so
  the frozen channel's deviation may never reach 0.30 V inside
  the trial window. The realised deviations will show which.

## Execution discipline

- Phase 0: guest-test.sh regression gate on the rebuilt
  binaries (the replay mode is additive to bms_gen; the
  supervisor is byte-identical). Gate failure aborts the
  campaign.
- Phase 1: the campaign, run exactly once. TRUTH and TRIAL
  counts are asserted (65 each); a mismatch aborts instead of
  publishing partial results.
- The guest is used only while holding guest.lock.
