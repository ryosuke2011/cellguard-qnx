#!/usr/bin/env python3
"""Threshold-only baseline comparison, recomputed from raw logs.

No new measurement: joins generator TRUTH lines with supervisor
TRIAL lines (positionally, as in tools/analyze_scale.py) and
recomputes what a threshold-only supervisor - cell OV/UV and
temperature thresholds only, no pack-plausibility rule, no
sensor-timeout rule, no contactor - would have detected on the
identical input streams. The TRIAL counters record every rule's
firing, so the baseline's verdict on each trial is derivable:
a trial is baseline-detected iff the corresponding threshold
counter fired (for MM and FREEZE trials: iff any threshold
counter fired). Definition: verification/heldout-protocol.md.

Usage: analyze_baseline.py scale|heldout
Writes verification/baseline-<set>.json and prints a table.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VER = os.path.join(ROOT, "verification")

KV = re.compile(r"(\w+)=([^\s]+)")
FAULTS = ("OV", "UV", "OT", "MM", "FREEZE", "NONE")
FMAP = {"OV": "ov", "UV": "uv", "OT": "ot", "MM": "mm",
        "FREEZE": "sens"}


def parse_kv(line):
    return dict(KV.findall(line))


def load_pairs(gen_names, sup_name):
    truth = []
    for name in gen_names:
        with open(os.path.join(VER, name)) as f:
            for line in f:
                if line.startswith("TRUTH"):
                    d = parse_kv(line)
                    truth.append({"seed": int(d["seed"]),
                                  "cells": int(d["cells"]),
                                  "fault": d["fault"],
                                  "style": d["style"]})
    trials = []
    with open(os.path.join(VER, sup_name)) as f:
        for line in f:
            if line.startswith("TRIAL"):
                d = parse_kv(line)
                trials.append({
                    "cells": int(d["cells"]),
                    "detected": int(d["detected"]),
                    "falsepos": int(d["falsepos"]),
                    "faults": {k: int(d["faults_" + k]) for k in
                               ("ov", "uv", "ot", "mm", "sens")},
                })
    assert len(truth) == len(trials), (len(truth), len(trials))
    pairs = list(zip(truth, trials))
    for t, r in pairs:
        assert t["cells"] == r["cells"], (t, r)
        if t["fault"] == "NONE":
            assert r["detected"] == 0
        else:
            assert (r["faults"][FMAP[t["fault"]]] > 0) == \
                   (r["detected"] == 1), (t, r)
    return pairs


def baseline_detected(truth, trial):
    c = trial["faults"]
    thr = c["ov"] + c["uv"] + c["ot"]
    f = truth["fault"]
    if f in ("OV", "UV", "OT"):
        return c[FMAP[f]] > 0
    if f in ("MM", "FREEZE"):
        return thr > 0
    return False


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "scale"
    if which == "scale":
        pairs = load_pairs(("scale-gen1.log", "scale-gen2.log"),
                           "scale-sup.log")
    elif which == "heldout":
        # Segmented join, identical to tools/analyze_heldout.py:
        # gen1 + gen2[:928] + gen3 against sup + sup2 (batch 2
        # was completed in a second session after a console
        # disconnect killed its first generator; see RESULTS.md).
        sys.path.insert(0, HERE)
        import analyze_heldout as ah
        g1 = ah.load_truth(("heldout-gen1.log",))
        g2 = ah.load_truth(("heldout-gen2.log",))
        g3 = ah.load_truth(("heldout-gen3.log",))
        truth = g1 + g2[:928] + g3
        trials = ah.load_trials("heldout-sup.log") \
            + ah.load_trials("heldout-sup2.log")
        assert len(truth) == len(trials) == 3000
        pairs = list(zip(truth, trials))
        for t, r in pairs:
            assert t["cells"] == r["cells"], (t, r)
            if t["fault"] == "NONE":
                assert r["detected"] == 0
            else:
                assert (r["faults"][FMAP[t["fault"]]] > 0) == \
                       (r["detected"] == 1), (t, r)
    else:
        sys.exit("usage: analyze_baseline.py scale|heldout")

    out = {"set": which, "trials": len(pairs), "by_fault": {}}
    for f in FAULTS:
        sel = [(t, r) for t, r in pairs if t["fault"] == f]
        out["by_fault"][f] = {
            "trials": len(sel),
            "cellguard_detected": sum(r["detected"] for _, r in sel),
            "baseline_detected":
                sum(1 for t, r in sel if baseline_detected(t, r)),
            "cellguard_falsepos":
                sum(r["falsepos"] for _, r in sel),
            "baseline_falsepos":
                sum(1 for _, r in sel
                    if r["faults"]["ov"] + r["faults"]["uv"]
                    + r["faults"]["ot"] > 0) if f == "NONE" else 0,
        }
    tf = [f for f in FAULTS if f != "NONE"]
    out["totals"] = {
        "fault_trials": sum(out["by_fault"][f]["trials"] for f in tf),
        "cellguard_detected":
            sum(out["by_fault"][f]["cellguard_detected"] for f in tf),
        "baseline_detected":
            sum(out["by_fault"][f]["baseline_detected"] for f in tf),
    }
    with open(os.path.join(VER, "baseline-%s.json" % which), "w") as fh:
        json.dump(out, fh, indent=2)

    print("| Fault | Trials | CellGuard | Threshold-only baseline |")
    print("|---|---|---|---|")
    for f in FAULTS:
        b = out["by_fault"][f]
        if f == "NONE":
            print("| NONE | %d | %d false positives | %d false positives |"
                  % (b["trials"], b["cellguard_falsepos"],
                     b["baseline_falsepos"]))
        else:
            print("| %s | %d | %d | %d |"
                  % (f, b["trials"], b["cellguard_detected"],
                     b["baseline_detected"]))
    t = out["totals"]
    print("| **all fault trials** | **%d** | **%d** | **%d** |"
          % (t["fault_trials"], t["cellguard_detected"],
             t["baseline_detected"]))


if __name__ == "__main__":
    main()
