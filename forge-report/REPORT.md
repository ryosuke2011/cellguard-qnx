# QNX Forge report - qnx-bms
Verdict: **PASS** (all stages passed)
Started: 2026-12-13T10:51:30+0000

## build: OK
- build/bms-gen (22168 B) sha256 `98ab53a8ccd58294...`
- build/bms-sup (13768 B) sha256 `7136901b1f1c298a...`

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
