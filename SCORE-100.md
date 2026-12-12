# CellGuard BMS (qnx-bms) — SCORE-100 Checklist
- Category: Automotive & Mobility
- Audit v2: **71 = Tech 21 / Design 15 / Impact 18 / Innovation 17**
- Rule: numbers only from README.md / RESULTS.md / forge-report/report.json.

## 1. Technological Implementation (25) — audit 21
### Evidence needed
- Every claimed safety rule exercised by a scripted scenario with exact latency, plus randomized fault-injection statistics with per-type breakdown and Forge gate.
### Present
- RESULTS.md scripted scenarios (20 Hz, 120 samples): normal CLOSED/no faults; OV 4.40 V, UV 2.50 V, OT 75 C, MM +1.0 V all FAULT + contactor OPEN with **det_lat_samples=0**; freeze FAULT_SENS at gap=303 ms with recovery and re-close (transitions=3).
- **UV gap closed** — audit v2 confirms undervoltage is now verified (previously the sole claim-vs-verification gap).
- Randomized stats RESULTS.md: **59 trials (16-cell 35 + 4-cell 24), 49 fault trials, 49/49 detected, 0 missed, 0 false-positive trials**; per-type OV 9/9, UV 10/10, OT 10/10, MM 10/10, FREEZE 10/10; electrical latency mean 0.70 (16-cell) / 0.88 (4-cell) samples; freeze mean 302.5 / 302.3 ms.
- Forge: `forge-report/report.json` verdict PASS, **14 checks**, test 163.62 s, artifact SHA-256s (bms-gen / bms-sup).
- Pack expanded 4 → up to 16 cells (protocol field, README.md).
### Missing / deductions
- No further Tech gap named by audit beyond scale: supervisor remains a small system; no HIL / real cell data (see Impact).
- [ ] Keep TRIAL raw lines accessible from dashboard/Devpost so judges can recount 49/49 without trusting the summary.

## 2. Design (25) — audit 15
### Evidence needed
- Live Devpost page, published video, pack-state visualisation / dashboard a judge can open.
### Present
- README.md concise with headline stats; NEW `dashboard/index.html` (sortable scenario + per-type tables, Forge transcript tab).
### Missing
- **Not submitted** (audit: video reportedly produced but unpublished) — effective score 0 until submitted.
- Submission-prep STATUS.md is **stale**: it still says RESULTS.md has no UV case — audit warns the submission text will keep calling UV "unverified" unless STATUS/draft/video text are updated to current RESULTS.md. [ ] Fix STATUS.md first.
- [ ] Publish page + video + link dashboard.

## 3. Potential Impact (25) — audit 18
### Evidence needed
- Real pack / real cell data, vehicle-relevant duty cycle, or an integrator's evaluation — something beyond synthetic streams.
### Present
- README.md / RESULTS.md: fail-safe design (contactor opens on any violation incl. sensor silence; closes only after 20 consecutive clean samples), exact latency accounting via generator injection marker.
- Design note caught by testing (RESULTS.md): END-message protocol fix so end-of-stream is not conflated with sensor death.
### Missing / deductions (audit)
- **Synthetic data only — no real pack, no real data.** Statistics do not close the "realness" gap vs king CANSHIELD (audit competitor context: held-out 15/20, false detection 0.021%, 83 µs detection — for gap context only).
- Supervisor scale essentially unchanged. [ ] Add at least a public real-cell dataset replay or HIL-style recorded stream, labelled honestly.

## 4. Innovation & AI Creativity (25) — audit 17 (lowest for this project)
### Evidence needed
- A mechanism or evaluation method competitors don't have, measured — not just correct threshold rules.
### Present
- Seeded randomized injection with self-grading against the injection marker (detected / false-positive defined in RESULTS.md), gated by 5 Forge stats checks incl. TRUTH count == TRIAL count.
- Fail-safe recovery path (freeze → recovery → re-close) is demonstrated, not just fault opening.
### Missing
- Five threshold rules themselves are standard BMS practice; no novel detection method, no ML / plausibility model beyond pack mismatch rule is evidenced in this folder.
- [ ] Add and measure one differentiated capability (e.g. ramp-vs-step discrimination analysis already latent in trial data) or accept Innovation as the ceiling.

## Brush-up wave 2026-12-12 — status
- **RESOLVED (evidence scale)**: randomized campaign 59 -> 3,000 trials (1,500 classic 8-cell + 1,500 condition-axis 16-cell: ambient -10/0/25/40 C, degraded cell, sensor noise). 2,500/2,500 fault trials detected, 0 false positives in 3,000, at every ambient. Latency distributions now statistical (value faults p50 0-1 samples, max 4; freeze p50 303 ms / max 315 ms over 500 trials).
- **FIXED (doc inconsistency)**: STATUS.md's stale "UV not verified" note superseded by the 2026-12-12 STATUS section (UV is verified: 500/500 in the scale run).
- Forge canonical suite re-verified with the new binaries: 14/14 PASS.
- **REMAINING**: synthetic pack only (no real battery), supervisor rule set is standard threshold practice (the Innovation ceiling the audit noted is a property of the domain, not of missing work), not yet submitted.

## Wave 2026-12-13 — audit-follow-up (post final audit: 79 = Tech 23 / Design 20 / Impact 18 / Innovation 18)
- **DONE (evidence re-analysis)**: `tools/analyze_scale.py` re-joins all 3,000 raw TRUTH/TRIAL log lines and reproduces every published aggregate in scale-results.json exactly (aborts on mismatch). New breakdowns in RESULTS.md "Re-analysis": step faults latency 0 in 982/982 trials; ramps 1,018/1,018 (latency = the ramp's own crossing time, max 4); each batch independently 250/250 per fault type, 0 FP; all 250 condition-batch NONE trials carried a degraded cell (182 also noise) with zero fault counters. Chart: verification/scale-results-chart.png (tools/plot_scale.py).
- **DONE (Design)**: README gains the architecture + contactor state-machine diagrams (Mermaid), a "Why QNX is load-bearing here" section grounded in the actual code (synchronous MsgSend rendezvous, TimerTimeout + CLOCK_MONOTONIC silence detection, no shared memory, supervisor-only contactor state), the chart, and a "Verify it yourself" recount path. Dashboard headline numbers updated from the stale 59-trial campaign to the 3,000-trial scale run.
- **DONE (safety case)**: SAFETY-CASE.md - six claims (SC-1..SC-6), each mapped to mechanism + measured evidence, with assumptions/limits (synthetic model, QEMU, burst pace, design-value thresholds, no ISO 26262 claim, single supervisor).
- **STILL OPEN (outside this repo)**: the submitted demo video's narration still cites the 59-trial campaign (bms-video-script.md [1:02]); corrected narration lines are in the Devpost additions file for a re-cut. Devpost text additions are prepared in qnx-submission-prep/cellguard-devpost-additions-2026-12-13.md, not yet applied. Synthetic-only data and the standard-threshold rule set remain the structural ceiling the final audit named.
