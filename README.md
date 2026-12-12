# CellGuard BMS Supervisor

A battery-management safety supervisor for QNX 8.0, in the
automotive category. A sensor process streams a cell pack
(4 cells by default, up to 16 - the count is a protocol field)
over QNX message passing at 20 Hz; the supervisor checks every
sample against five safety rules (cell over/undervoltage,
overtemperature, pack plausibility, sensor timeout), drives a
contactor that closes only after 20 consecutive clean samples,
and fails safe - contactor open - on any violation, including
the sensor going silent.

Faults are injected deterministically and detection latency is
measured exactly (0 samples for scripted electrical faults; a
1 s sensor freeze is caught at a 303 ms gap, and the pack
recovers and re-closes the contactor after the sensor returns).
Beyond the scripted scenarios, a randomized trial mode injects
seeded faults (random cell, timing, step/ramp style, magnitude)
at 4 and 16 cells: 59 trials, 49 fault trials, 49/49 detected,
zero false positives (see RESULTS.md for the statistics).
The 2026-12-12 brush-up extended the campaign to **3,000
trials** (adding ambient-temperature, degraded-cell and
sensor-noise axes): **2,500/2,500 fault trials detected,
zero false positives in 3,000** - see RESULTS.md "Scale run".

Those campaigns ran during development, so a separate
**held-out evaluation** was pre-registered
(`verification/heldout-protocol.md`, committed before the
run) and executed once on 3,000 scenarios whose seed ranges
had never been run: **2,500/2,500 detected, zero false
positives** again - with the run's operational incidents
disclosed in RESULTS.md, not edited out. A monitor/enforce
A/B on identical streams measures what the contactor action
itself adds (400 vs 18,177 out-of-envelope samples delivered
to a closed contactor), and a threshold-only baseline
recomputed from the same logs detects 1,500/2,500 - it has
no plausibility rule, no sensor-timeout rule and no
contactor. See RESULTS.md, last three sections.

A 2026-12-13 re-analysis of the committed raw logs
(`tools/analyze_scale.py`, cross-checked against every
published aggregate) adds the step/ramp split the headline
numbers hide: **step faults were detected at latency 0 in
982 of 982 trials** - when the first injected sample is already
out of envelope, the supervisor fires on that sample, every
time. Ramp faults (1,018/1,018 detected, max latency 4
samples) measure the ramp's own threshold-crossing time,
because latency is counted from the injection marker and a
ramp is inside the envelope until it crosses.

![Scale-run results: latency distributions per fault type, step vs ramp, sensor-freeze latency, detection by ambient temperature](verification/scale-results-chart.png)

*The 3,000-trial scale run, recomputed from the committed raw
logs (verification/scale-analysis.json; chart by
tools/plot_scale.py). Both batches - classic 8-cell and
condition-axis 16-cell - independently score 250/250 per fault
type with zero false positives.*

## Architecture

```mermaid
flowchart LR
    GEN["bms_gen - sensor process<br/>streams pack samples (20 Hz canonical suite,<br/>burst pace in the scale run)<br/>embeds the injection marker in the protocol;<br/>sends END at the end of each trial"]
    SUP["bms_sup - supervisor process<br/>five rules evaluated on every sample<br/>contactor state machine<br/>in stats mode, grades each trial against<br/>the generator's injection marker"]
    CON["Contactor<br/>OPEN at boot - CLOSED only after<br/>20 consecutive clean samples"]
    GEN -->|"MsgSend / MsgReceive (synchronous) -<br/>samples copied by the kernel, no shared memory"| SUP
    SUP -->|"open / close"| CON
```

```mermaid
stateDiagram-v2
    [*] --> OPEN
    OPEN --> CLOSED: 20 consecutive clean samples
    CLOSED --> OPEN: any rule fires, or sensor silent > 250 ms
```

Recovery uses the same edge back: after a fault clears, the
contactor re-closes only after another 20 consecutive clean
samples - no flapping, no instant recovery.

## Why QNX is load-bearing here (not decoration)

- **The checker cannot be outrun.** Samples arrive by
  synchronous `MsgSend`/`MsgReceive`: the generator blocks
  until the supervisor has taken the sample, and the
  supervisor evaluates all five rules on every sample it
  receives. There is no buffer or queue in which unchecked
  samples can accumulate while the supervisor falls behind.
- **Sensor death is detected by absence, not by
  cooperation.** The supervisor waits on `MsgReceive` with a
  100 ms `TimerTimeout` and measures the gap on
  `CLOCK_MONOTONIC`; more than 250 ms of silence is itself
  the fault. A hung or dead sensor process cannot suppress
  the alarm - saying nothing is what triggers it.
- **The supervised process cannot write into the checker.**
  The two processes share no memory; the kernel copies each
  sample into the supervisor's address space. A corrupt
  generator can only send samples, and every sample is
  checked - it cannot reach the rule state or the contactor
  state.
- **The fail-safe state lives in exactly one process.** The
  contactor state machine exists only in the supervisor, so
  the pack's safety state never depends on the health of the
  process being supervised.

## Evidence of QNX use

Each QNX mechanism the design leans on, and the source file
that uses it:

| QNX area | API / mechanism | Where |
|----------|-----------------|-------|
| Synchronous message passing | `MsgSend` (sensor), `MsgReceive` / `MsgReply` (supervisor) - every sample is a kernel-copied message; there is no shared memory and no queue of unchecked samples | [src/bms_gen.c](src/bms_gen.c), [src/bms_sup.c](src/bms_sup.c) |
| Name space | `name_attach` registers the supervisor as `bms_sup`; the sensor finds it with `name_open` | [src/bms_sup.c](src/bms_sup.c), [src/bms_gen.c](src/bms_gen.c) |
| Receive timeout | `TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE, 100 ms)` bounds every `MsgReceive`, so silence is an observable event, not a hang | [src/bms_sup.c](src/bms_sup.c) |
| Monotonic time | `clock_gettime(CLOCK_MONOTONIC)` measures the inter-sample gap against the 250 ms sensor-timeout rule | [src/bms_sup.c](src/bms_sup.c) |
| Process isolation | Two processes, no shared state; the contactor state machine exists only in the supervisor, and a corrupt sensor can only send samples - each of which is checked | [src/bms_sup.c](src/bms_sup.c), [src/bms_gen.c](src/bms_gen.c) |
| Application protocol | Sample / END / QUIT message types; the injection marker travels inside the sample message, so ground truth is part of the protocol | [src/bms.h](src/bms.h) |

Verification runs on a QNX 8.0 (x86_64) QEMU guest through
QNX Forge (forge-report/, 14/14 checks PASS, binaries pinned
by SHA-256).

## The safety case

`SAFETY-CASE.md` states the safety claims one by one - a
faulty pack is disconnected on the first out-of-envelope
sample; sensor silence disconnects it within a bounded time;
a healthy pack, including a degraded, noisy, cold or hot one,
is never disconnected; recovery cannot flap - and maps each
claim to the mechanism that enforces it and the measured
evidence behind it, with the limits (synthetic cell model,
QEMU guest, no HIL) stated in the same document.

## How AI was used

- **Specified and decided by the human entrant:** the
  problem and the safe state (contactor open); the five
  rules and their design-value thresholds; the contactor
  state machine (20 consecutive clean samples, no instant
  recovery); the verification approach - the injection
  marker as ground truth inside the protocol, campaigns
  graded by the supervisor against that marker; and the
  evaluation discipline, including the pre-registered
  held-out protocol (verification/heldout-protocol.md).
  The human reviewed the measured results and decided what
  is published, including the limits.
- **Written by an AI coding assistant (Claude, Anthropic),
  under that direction:** the C implementation of the
  generator and supervisor, the test harnesses and analysis
  tools (guest-test.sh, tests/run_scale.py,
  tests/run_heldout.py, tools/), and the documentation.
- Every number in this repository was measured on the QNX
  guest or recomputed from the committed guest logs - the
  raw TRUTH/TRIAL logs are in verification/, and the
  analysis tools abort if a recomputation disagrees with a
  published aggregate. Nothing is reported without a log
  behind it, and the failures and limits are published as
  measured, not edited out.

## Verify it yourself

- Build: `./build-qnx.sh`. Verify: it is a QNX Forge project -
  `qnxforge.py --project . --name qnx-bms` reproduces the
  full report in forge-report/ (14/14 checks PASS, binaries
  pinned by SHA-256).
- Recount the scale run: the raw logs are committed in
  verification/ (TRUTH lines from the generator, TRIAL lines
  from the supervisor). `tools/analyze_scale.py` re-joins all
  3,000 trials and re-derives every number in RESULTS.md -
  it aborts if any aggregate disagrees with
  verification/scale-results.json. `tools/plot_scale.py`
  regenerates the chart above from the same data.
- Recount the held-out evaluation and the A/B:
  `tools/analyze_heldout.py` joins the heldout-*.log and
  ab-*.log raw logs (validating every trial's counters
  against ground truth, and asserting the two A/B TRUTH
  streams are identical) into
  verification/heldout-results.json;
  `tools/analyze_baseline.py scale|heldout` recomputes the
  threshold-only baseline from the same logs.
- Evidence: RESULTS.md. Design: DESIGN.md. Safety case:
  SAFETY-CASE.md. A browsable summary is in dashboard/.
