#!/usr/bin/env python3
"""Aggregate the blind-spot (plausible-liar) campaign.

Joins verification/blindspot-gen.log (TRUTH + LIARDEV lines)
with verification/blindspot-sup.log (TRIAL lines) positionally
- the campaign ran one batch against one supervisor session -
validates the fault-name/injection-code mapping on every
trial, and evaluates the four predictions registered in
verification/blindspot-protocol.md:

  P1  no liar trial fires OV, UV, OT or SENS
  P2  DRIFT detected iff realized max deviation > 0.30 V
  P3  STUCK detected iff realized max deviation > 0.30 V
  P4  all NONE trials grade completely clean

Output: verification/blindspot-results.json + a printed
per-trial table. Nothing here re-runs anything; this is a
pure re-aggregation of the committed raw logs.
"""
import json
import os
import re
import sys

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VDIR = os.path.join(PROJECT, "verification")
INJ = {0: "NONE", 6: "DRIFT", 7: "STUCK"}
TOL = 0.30  # pack plausibility tolerance, V (supervisor rule)


def kv(line):
    out = {}
    for tok in line.split()[1:]:
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def main():
    gen = open(os.path.join(VDIR, "blindspot-gen.log")).read()
    sup = open(os.path.join(VDIR, "blindspot-sup.log")).read()

    truths = []
    for m in re.finditer(
            r"TRUTH seed=(\d+) cells=(\d+) fault=(\S+) cell=(\d+) "
            r"inj_at=(\d+) style=(\S+) rate=([\d.]+) cap=([\d.]+) "
            r"excursion=([\d.]+) dir=([+-]?\d+)", gen):
        truths.append({
            "seed": int(m.group(1)), "cells": int(m.group(2)),
            "fault": m.group(3), "cell": int(m.group(4)),
            "inj_at": int(m.group(5)), "style": m.group(6),
            "rate": float(m.group(7)), "cap": float(m.group(8)),
            "excursion": float(m.group(9)), "dir": int(m.group(10))})
    devs = {}
    for m in re.finditer(r"LIARDEV seed=(\d+) max_dev=([\d.]+)", gen):
        devs[int(m.group(1))] = float(m.group(2))
    trials = []
    for line in sup.splitlines():
        if line.startswith("TRIAL "):
            d = kv(line)
            trials.append({
                "cells": int(d["cells"]), "inj": int(d["inj"]),
                "detected": int(d["detected"]),
                "falsepos": int(d["falsepos"]),
                "f_ov": int(d["faults_ov"]), "f_uv": int(d["faults_uv"]),
                "f_ot": int(d["faults_ot"]), "f_mm": int(d["faults_mm"]),
                "f_sens": int(d["faults_sens"]),
                "det_lat": int(d["det_lat_samples"]),
                "samples": int(d["samples"]),
                "opened": int(d["opened"]),
                "exposed": int(d["exposed"])})

    assert len(truths) == len(trials) == 90, \
        "count mismatch: TRUTH=%d TRIAL=%d" % (len(truths), len(trials))
    rows = []
    for tr, tv in zip(truths, trials):
        assert INJ[tv["inj"]] == tr["fault"], \
            "join misaligned: %s vs inj=%d" % (tr, tv["inj"])
        assert tr["seed"] in devs, "no LIARDEV for seed %d" % tr["seed"]
        row = dict(tr)
        row.update(tv)
        row["max_dev"] = devs[tr["seed"]]
        rows.append(row)

    def mode(f):
        return [r for r in rows if r["fault"] == f]

    res = {"total_trials": len(rows), "tolerance_v": TOL, "by_fault": {}}
    for f in ("DRIFT", "STUCK", "NONE"):
        sub = mode(f)
        res["by_fault"][f] = {
            "trials": len(sub),
            "detected": sum(r["detected"] for r in sub),
            "falsepos_trials": sum(r["falsepos"] for r in sub),
            "any_ov": sum(1 for r in sub if r["f_ov"]),
            "any_uv": sum(1 for r in sub if r["f_uv"]),
            "any_ot": sum(1 for r in sub if r["f_ot"]),
            "any_mm": sum(1 for r in sub if r["f_mm"]),
            "any_sens": sum(1 for r in sub if r["f_sens"]),
            "opened": sum(r["opened"] for r in sub)}

    # Prediction checks (registered before the run).
    p1 = all(r["f_ov"] == 0 and r["f_uv"] == 0 and r["f_ot"] == 0
             and r["f_sens"] == 0 for r in rows)
    def iff_ok(f):
        bad = []
        for r in mode(f):
            want = 1 if r["max_dev"] > TOL else 0
            if r["detected"] != want:
                bad.append({"seed": r["seed"], "max_dev": r["max_dev"],
                            "detected": r["detected"]})
        return bad
    p2_bad = iff_ok("DRIFT")
    p3_bad = iff_ok("STUCK")
    p4 = all(r["detected"] == 0 and r["falsepos"] == 0
             and r["f_ov"] == r["f_uv"] == r["f_ot"] == r["f_mm"]
             == r["f_sens"] == 0 for r in mode("NONE"))
    res["predictions"] = {
        "P1_no_value_or_silence_rule_fired": bool(p1),
        "P2_drift_detected_iff_dev_gt_0.30": {"holds": not p2_bad,
                                              "violations": p2_bad},
        "P3_stuck_detected_iff_dev_gt_0.30": {"holds": not p3_bad,
                                              "violations": p3_bad},
        "P4_none_trials_clean": bool(p4)}
    res["rows"] = [{k: r[k] for k in
                    ("seed", "fault", "cell", "inj_at", "rate", "cap",
                     "excursion", "dir", "max_dev", "detected",
                     "falsepos", "f_mm", "det_lat", "opened",
                     "exposed")} for r in rows]

    with open(os.path.join(VDIR, "blindspot-results.json"), "w") as fh:
        json.dump(res, fh, indent=2)

    for f in ("DRIFT", "STUCK"):
        print("== %s ==" % f)
        print("seed     rate    cap   exc   dir  max_dev  det  det_lat opened")
        for r in mode(f):
            print("%-8d %.4f  %.2f  %.2f  %+d   %.3f    %d    %5d   %d"
                  % (r["seed"], r["rate"], r["cap"], r["excursion"],
                     r["dir"], r["max_dev"], r["detected"],
                     r["det_lat"], r["opened"]))
    print(json.dumps({k: res[k] for k in ("by_fault", "predictions")},
                     indent=2))


if __name__ == "__main__":
    sys.exit(main())
