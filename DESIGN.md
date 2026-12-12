# CellGuard BMS Supervisor - Automotive entry design

## What
A battery-management safety supervisor for QNX, in the PulseGuard
pattern: a sensor source process streams a cell pack over QNX
message passing at 20 Hz; the supervisor evaluates safety rules
on every sample, drives a contactor state machine, and fails safe
(contactor open) on any violation - including the sensor going
silent. The pack size is a protocol field (`ncells`, 1-16);
the rule engine is written against it, not against a fixed 4.

## Rules (evaluated per sample)
- Cell overvoltage  > 4.25 V  -> FAULT_OV
- Cell undervoltage < 2.80 V  -> FAULT_UV
- Overtemperature   > 60 C    -> FAULT_OT
- Plausibility: |sum(cells) - pack voltage| > 0.30 V -> FAULT_MM
- Sensor timeout: no sample for > 250 ms -> FAULT_SENS (fail-safe)

## Contactor state machine
Starts OPEN. Closes only after 20 consecutive clean samples
(1 s at 20 Hz). Any fault opens it immediately. Re-closes only
after another 20 consecutive clean samples - no flapping, no
instant recovery.

## Proof
Deterministic fault injection: the generator embeds an injection
marker in the first faulty sample, so detection latency is
measured exactly (fault sample index - injection index), not
estimated. Scenarios: normal / overvoltage / **undervoltage** /
overtemp / sensor freeze (with recovery and contactor re-close)
/ pack mismatch - all five rules exercised.

Randomized statistics: in `stats` mode the supervisor serves a
sequence of seeded trials (fault type by seed; cell, timing,
step/ramp style and magnitude by PRNG) and grades each trial
against the generator's marker, printing one TRIAL line per
trial. Run at 4 and 16 cells; aggregated in guest-test.sh and
gated by QNX Forge. Results and latency statistics: RESULTS.md.
The campaign later scaled to 3,000 trials (RESULTS.md "Scale
run"), and the safety argument - claims, mechanisms, evidence
and limits - is written out in SAFETY-CASE.md.
