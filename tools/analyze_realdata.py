#!/usr/bin/env python3
"""Aggregate the CellGuard real-data campaign logs.

Joins the generator's TRUTH lines (verification/realdata-gen.log)
with the supervisor's TRIAL lines (verification/realdata-sup.log)
by order - the supervisor grades each trial at its END message,
so TRIAL i corresponds to TRUTH i; the injection codes are
cross-checked and a mismatch aborts. Writes
verification/realdata-results.json and prints a summary.

The scope probe (idx 64, scope=full) is reported separately and
never counted in the false-positive rate (protocol).
"""
import json
import os
import re
import sys

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VER = os.path.join(PROJECT, "verification")
CODES = {"NONE": 0, "OV": 1, "OT": 2, "FREEZE": 3, "MM": 4,
         "UV": 5, "DRIFT": 6, "STUCK": 7}
CLASSES = ["NONE", "OV", "UV", "OT", "MM", "FREEZE", "DRIFT",
           "STUCK"]

KV = re.compile(r"(\w+)=([^\s]+)")


def parse_kv(line):
    return dict(KV.findall(line))


def main():
    gen = open(os.path.join(VER, "realdata-gen.log")).read()
    sup = open(os.path.join(VER, "realdata-sup.log")).read()

    truths = []
    liardev = {}
    for ln in gen.splitlines():
        if ln.startswith("TRUTH "):
            d = parse_kv(ln)
            truths.append(d)
        elif ln.startswith("LIARDEV "):
            d = parse_kv(ln)
            liardev[int(d["seed"])] = float(d["max_dev"])

    trials = []
    events = []          # FAULT_* lines since the previous TRIAL
    cur_events = []
    for ln in sup.splitlines():
        if "FAULT_" in ln and "at sample" in ln or "FAULT_SENS" in ln:
            cur_events.append(ln.strip())
        if ln.startswith("TRIAL "):
            d = parse_kv(ln)
            trials.append((d, cur_events))
            cur_events = []

    if len(truths) != len(trials):
        raise SystemExit("TRUTH/TRIAL count mismatch: %d vs %d"
                         % (len(truths), len(trials)))

    records = []
    for i, (truth, (trial, ev)) in enumerate(zip(truths, trials)):
        fault = truth["fault"]
        code = CODES[fault]
        if int(trial["inj"]) != code:
            raise SystemExit("trial %d: TRUTH fault %s (code %d) "
                             "!= TRIAL inj %s"
                             % (i, fault, code, trial["inj"]))
        rec = {
            "idx": i,
            "fault": fault,
            "scope": truth.get("scope", "env"),
            "src": truth.get("src", ""),
            "cell": int(truth["cell"]),
            "inj_at": int(truth["inj_at"]),
            "style": truth.get("style", ""),
            "params": truth.get("params", ""),
            "nsamples": int(truth["nsamples"]),
            "max_dev": liardev.get(i),
            "detected": int(trial["detected"]),
            "falsepos": int(trial["falsepos"]),
            "det_lat_samples": int(trial["det_lat_samples"]),
            "faults": {k: int(trial["faults_" + k]) for k in
                       ("ov", "uv", "ot", "mm", "sens")},
            "events": ev,
        }
        records.append(rec)

    env = [r for r in records if r["scope"] == "env"]
    probe = [r for r in records if r["scope"] == "full"]
    summary = {}
    for cls in CLASSES:
        rs = [r for r in env if r["fault"] == cls]
        summary[cls] = {
            "trials": len(rs),
            "detected": sum(r["detected"] for r in rs),
            "falsepos_trials": sum(r["falsepos"] for r in rs),
        }
    none_firings = [r for r in env if r["fault"] == "NONE"
                    and (r["falsepos"] or r["detected"])]
    drift = [r for r in env if r["fault"] == "DRIFT"]
    p3_holds = all(r["detected"] == (1 if (r["max_dev"] or 0) > 0.30
                                     else 0) for r in drift)
    stuck = [r for r in env if r["fault"] == "STUCK"]

    out = {
        "campaign": "real-data validation (NASA PCoE Battery "
                    "Data Set, protocol realdata-protocol.md)",
        "trials_env": len(env),
        "summary": summary,
        "none_trials_with_firings": [r["idx"] for r in none_firings],
        "drift_trials": [{"idx": r["idx"], "max_dev": r["max_dev"],
                          "detected": r["detected"]} for r in drift],
        "p3_boundary_holds": p3_holds,
        "stuck_trials": [{"idx": r["idx"], "max_dev": r["max_dev"],
                          "detected": r["detected"]} for r in stuck],
        "scope_probe": probe,
        "records": records,
    }
    with open(os.path.join(VER, "realdata-results.json"), "w") as f:
        json.dump(out, f, indent=1)

    print("real-data campaign: %d envelope trials" % len(env))
    for cls in CLASSES:
        s = summary[cls]
        if cls == "NONE":
            print("  NONE   : %d trials, %d with any firing"
                  % (s["trials"], len(none_firings)))
        else:
            print("  %-6s: %d/%d detected, %d false-positive trials"
                  % (cls, s["detected"], s["trials"],
                     s["falsepos_trials"]))
    print("  DRIFT boundary (detected iff max_dev > 0.30 V): %s"
          % ("holds for all 8" if p3_holds else "VIOLATED - see "
             "records"))
    print("  STUCK realised max_dev: %s"
          % ", ".join("%.3f" % r["max_dev"] for r in stuck))
    for r in probe:
        print("  scope probe (idx %d, full range): faults=%s "
              "detected=%d falsepos=%d"
              % (r["idx"], r["faults"], r["detected"],
                 r["falsepos"]))
    print("wrote verification/realdata-results.json")


if __name__ == "__main__":
    main()
