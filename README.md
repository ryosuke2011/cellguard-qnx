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

Build: `./build-qnx.sh`. Verify: it is a QNX Forge project -
`qnxforge.py --project . --name qnx-bms` reproduces the full
report in forge-report/. Evidence: RESULTS.md.
