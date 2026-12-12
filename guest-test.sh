#!/bin/sh
# QNX Forge guest test for CellGuard BMS Supervisor.
cd /data/qnx-bms || exit 1
run() {
  nohup ./bms-sup > sup-$1.out 2>&1 &
  sleep 1
  ./bms-gen "$1"
  sleep 1
  cat sup-$1.out
}
OUT=$(run normal)
echo "$OUT" | grep -q "faults_ov=0 faults_uv=0 faults_ot=0 faults_mm=0 faults_sens=0 contactor=CLOSED" \
  && echo "FORGE-RESULT: PASS normal-closed-no-faults" || echo "FORGE-RESULT: FAIL normal-closed-no-faults"
OUT=$(run overvolt)
echo "$OUT" | grep -q "faults_ov=1" && echo "FORGE-RESULT: PASS overvolt-detected" || echo "FORGE-RESULT: FAIL overvolt-detected"
echo "$OUT" | grep -q "contactor=OPEN" && echo "FORGE-RESULT: PASS overvolt-contactor-open" || echo "FORGE-RESULT: FAIL overvolt-contactor-open"
OUT=$(run undervolt)
echo "$OUT" | grep -q "faults_uv=1" && echo "FORGE-RESULT: PASS undervolt-detected" || echo "FORGE-RESULT: FAIL undervolt-detected"
echo "$OUT" | grep -q "contactor=OPEN" && echo "FORGE-RESULT: PASS undervolt-contactor-open" || echo "FORGE-RESULT: FAIL undervolt-contactor-open"
OUT=$(run overtemp)
echo "$OUT" | grep -q "faults_ot=1" && echo "FORGE-RESULT: PASS overtemp-detected" || echo "FORGE-RESULT: FAIL overtemp-detected"
OUT=$(run freeze)
echo "$OUT" | grep -q "faults_sens=1" && echo "FORGE-RESULT: PASS freeze-failsafe" || echo "FORGE-RESULT: FAIL freeze-failsafe"
echo "$OUT" | grep -q "contactor=CLOSED" && echo "FORGE-RESULT: PASS freeze-recovery-reclose" || echo "FORGE-RESULT: FAIL freeze-recovery-reclose"
OUT=$(run mismatch)
echo "$OUT" | grep -q "faults_mm=1" && echo "FORGE-RESULT: PASS mismatch-detected" || echo "FORGE-RESULT: FAIL mismatch-detected"

# --- randomized fault-injection statistics -------------------------
# One stats-mode supervisor serves all trials. Fault type per seed is
# seed % 6 (OV/UV/OT/MM/FREEZE/NONE); cell, injection sample, style
# (step/ramp) and magnitude are PRNG-chosen. Trials stream 80 samples
# at 50 Hz to bound guest time; latencies are reported in samples.
nohup ./bms-sup stats > stats-sup.out 2>&1 &
sleep 1
: > truth.out
seed=1; while [ $seed -le 35 ]; do ./bms-gen trial $seed 16 >> truth.out; seed=$((seed+1)); done
seed=101; while [ $seed -le 124 ]; do ./bms-gen trial $seed 4 >> truth.out; seed=$((seed+1)); done
./bms-gen quit
sleep 1
cat truth.out
grep "^TRIAL" stats-sup.out
grep "STATS-DONE" stats-sup.out
T16=$(grep -c "^TRUTH .*cells=16" truth.out); R16=$(grep -c "^TRIAL cells=16" stats-sup.out)
T4=$(grep -c "^TRUTH .*cells=4 " truth.out); R4=$(grep -c "^TRIAL cells=4 " stats-sup.out)
echo "STATS-COUNT truth16=$T16 trial16=$R16 truth4=$T4 trial4=$R4"
if [ "$T16" = "$R16" ] && [ "$T4" = "$R4" ]; then
  echo "FORGE-RESULT: PASS stats-trial-count-match"
else
  echo "FORGE-RESULT: FAIL stats-trial-count-match"
fi
awk '
function nm(c) { return (c==0?"NONE":c==1?"OV":c==2?"OT":c==3?"FREEZE":c==4?"MM":"UV") }
/^TRIAL / {
  cells=""; inj=""; det=0; fp=0; dl=0; sl=0
  for (i=2; i<=NF; i++) { split($i, kv, "=")
    if (kv[1]=="cells") cells=kv[2]
    else if (kv[1]=="inj") inj=kv[2]
    else if (kv[1]=="detected") det=kv[2]
    else if (kv[1]=="falsepos") fp=kv[2]
    else if (kv[1]=="det_lat_samples") dl=kv[2]
    else if (kv[1]=="sens_lat_ms") sl=kv[2] }
  tr[cells]++
  tk=cells"/"inj; tt[tk]++
  if (inj+0 != 0) { ft[cells]++; if (det==1) { dt[cells]++; td[tk]++ } else md[cells]++ }
  if (fp==1) fpc[cells]++
  if (det==1 && (inj==1 || inj==2 || inj==4 || inj==5)) { n=++lc[cells]; lat[cells,n]=dl }
  if (det==1 && inj==3) { n=++fc[cells]; flat[cells,n]=sl }
}
END {
  for (c in tr) {
    ls="n/a"; if (lc[c]>0) { mn=1e9; mx=-1; sm=0
      for (j=1;j<=lc[c];j++) { v=lat[c,j]; sm+=v; if (v<mn) mn=v; if (v>mx) mx=v }
      ls=sprintf("min=%d mean=%.2f max=%d", mn, sm/lc[c], mx) }
    fs="n/a"; if (fc[c]>0) { mn=1e9; mx=-1; sm=0
      for (j=1;j<=fc[c];j++) { v=flat[c,j]; sm+=v; if (v<mn) mn=v; if (v>mx) mx=v }
      fs=sprintf("min=%d mean=%.2f max=%d", mn, sm/fc[c], mx) }
    printf "STATS cells=%d trials=%d fault_trials=%d detected=%d missed=%d falsepos_trials=%d det_lat_samples[%s] freeze_sens_lat_ms[%s]\n", c, tr[c], ft[c], dt[c], md[c], fpc[c], ls, fs
    for (k=0;k<=5;k++) { tk=c"/"k; if (tt[tk]>0)
      printf "STATS-TYPE cells=%d fault=%s trials=%d detected=%d\n", c, nm(k), tt[tk], td[tk] }
    printf "FORGE-RESULT: %s stats-%dcell-detection-complete\n", (md[c]==0 && ft[c]>0 ? "PASS" : "FAIL"), c
    printf "FORGE-RESULT: %s stats-%dcell-no-false-positives\n", (fpc[c]==0 ? "PASS" : "FAIL"), c
  }
}' stats-sup.out
exit 0
