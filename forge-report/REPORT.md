# QNX Forge report - qnx-bms
Verdict: **PASS** (all stages passed)
Started: 2026-12-11T20:21:32+0000

## build: OK
- build/bms-gen (17912 B) sha256 `1f684e0c65996612...`
- build/bms-sup (13768 B) sha256 `ef36d739e8bcb0ab...`

## boot: OK

## deploy: OK

## test: OK
- PASS: normal-closed-no-faults
- PASS: overvolt-detected
- PASS: overvolt-contactor-open
- PASS: undervolt-detected
- PASS: undervolt-contactor-open
- PASS: overtemp-detected
- PASS: freeze-failsafe
- PASS: freeze-recovery-reclose
- PASS: mismatch-detected
- PASS: stats-trial-count-match
- PASS: stats-4cell-detection-complete
- PASS: stats-4cell-no-false-positives
- PASS: stats-16cell-detection-complete
- PASS: stats-16cell-no-false-positives
