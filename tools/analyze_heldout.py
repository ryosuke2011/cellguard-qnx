#!/usr/bin/env python3
"""Analysis of the held-out evaluation and the A/B comparison.

Reads the raw logs produced by tests/run_heldout.py
(verification/heldout-*.log, verification/ab-*.log), joins
generator TRUTH lines with supervisor TRIAL lines positionally
(the driver ran the classic batch first, then the condition
batch, against one supervisor session), validates the join the
same way tools/analyze_scale.py does, and computes:

  - held-out aggregates: per-fault detection and latencies,
    step vs ramp, per batch, per ambient, false positives
  - A/B (seeds 40000-40599): the two TRUTH streams are asserted
    identical; per fault type, detection / contactor openings /
    exposed out-of-envelope samples / sensor-silence exposure
    under enforce vs monitor

Output: verification/heldout-results.json (+ printed tables).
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


def load_truth(names):
    rows = []
    for name in names:
        with open(os.path.join(VER, name)) as f:
            for line in f:
                if line.startswith("TRUTH"):
                    d = parse_kv(line)
                    rows.append({
                        "seed": int(d["seed"]), "cells": int(d["cells"]),
                        "fault": d["fault"], "cell": int(d["cell"]),
                        "inj_at": int(d["inj_at"]), "style": d["style"],
                        "ambient": int(d["ambient"]),
                        "deg_cell": int(d["deg_cell"]),
                        "deg_sag": float(d["deg_sag"]),
                        "noise": float(d["noise"]),
                    })
    return rows


def load_trials(name):
    rows = []
    with open(os.path.join(VER, name)) as f:
        for line in f:
            if line.startswith("TRIAL"):
                d = parse_kv(line)
                rows.append({
                    "cells": int(d["cells"]), "inj": int(d["inj"]),
                    "detected": int(d["detected"]),
                    "falsepos": int(d["falsepos"]),
                    "faults": {k: int(d["faults_" + k]) for k in
                               ("ov", "uv", "ot", "mm", "sens")},
                    "det_lat_samples": int(d["det_lat_samples"]),
                    "sens_lat_ms": int(d["sens_lat_ms"]),
                    "samples": int(d["samples"]),
                    "opened": int(d.get("opened", -1)),
                    "exposed": int(d.get("exposed", -1)),
                    "sens_exposed_ms": int(d.get("sens_exposed_ms", -1)),
                    "monitor": int(d.get("monitor", -1)),
                })
    return rows


def pct(vals, p):
    s = sorted(vals)
    i = min(len(s) - 1, max(0, int(round(p / 100.0 * (len(s) - 1)))))
    return s[i]


def lat_stats(vals):
    if not vals:
        return None
    return {"n": len(vals), "min": min(vals), "p50": pct(vals, 50),
            "p95": pct(vals, 95), "p99": pct(vals, 99),
            "max": max(vals),
            "mean": round(sum(vals) / len(vals), 2)}


def validate(pairs):
    for t, r in pairs:
        assert t["cells"] == r["cells"], (t, r)
        if t["fault"] == "NONE":
            assert r["detected"] == 0 and r["falsepos"] == 0, (t, r)
            assert all(v == 0 for v in r["faults"].values()), (t, r)
        else:
            key = FMAP[t["fault"]]
            assert (r["faults"][key] > 0) == (r["detected"] == 1), (t, r)
            assert r["falsepos"] == 0, (t, r)


def main():
    # ---------------- held-out evaluation -------------------------
    # Segmented join (see RESULTS.md "operational incidents"):
    # batch 2's session 1 graded seeds 30000-30927 (928 trials)
    # before its generator was killed by a console disconnect;
    # seed 30928's TRUTH was printed but its trial was never
    # graded. Session 2 graded seeds 30928-31499 (572 trials).
    # The join is: gen1 (1500) + gen2[:928] + gen3 (572) against
    # sup (2428) + sup2 (572) - every held-out seed exactly once.
    g1 = load_truth(("heldout-gen1.log",))
    g2 = load_truth(("heldout-gen2.log",))
    g3 = load_truth(("heldout-gen3.log",))
    assert len(g1) == 1500 and len(g2) == 929 and len(g3) == 572, \
        (len(g1), len(g2), len(g3))
    assert g2[928]["seed"] == 30928 and g3[0]["seed"] == 30928
    assert [r["seed"] for r in g3] == list(range(30928, 31500))
    truth = g1 + g2[:928] + g3
    trials = load_trials("heldout-sup.log") \
        + load_trials("heldout-sup2.log")
    assert len(truth) == len(trials) == 3000, (len(truth), len(trials))
    pairs = list(zip(truth, trials))
    validate(pairs)
    assert all(r["monitor"] == 0 for _, r in pairs)
    print("held-out join validated: 3000 trials, counters consistent")

    res = {"heldout": {}, "ab": {},
           "incidents": [
               "driver attempt 1: guest was down (serial socket "
               "absent); zero trials produced",
               "driver attempt 2: commands reached the guest boot "
               "shell before the disk was mounted; zero trials "
               "produced; driver rewritten with a functional "
               "readiness probe",
               "evaluation run: batch 2's foreground generator "
               "was killed by a serial-console disconnect after "
               "929 TRUTH lines (928 trials graded); the "
               "remaining seeds 30928-31499 were run once in a "
               "fresh session (generator under nohup). No seed "
               "was evaluated twice and no grade was discarded; "
               "the completion decision was taken from counts "
               "only, before any per-trial result was inspected",
           ]}
    ho = res["heldout"]
    ho["trials"] = len(pairs)
    ho["by_fault"] = {}
    for f in FAULTS:
        sel = [(t, r) for t, r in pairs if t["fault"] == f]
        ho["by_fault"][f] = {
            "trials": len(sel),
            "detected": sum(r["detected"] for _, r in sel),
            "falsepos": sum(r["falsepos"] for _, r in sel),
            "missed_seeds": [t["seed"] for t, r in sel
                             if f != "NONE" and r["detected"] == 0],
        }
        if f in ("OV", "UV", "OT", "MM"):
            ho["by_fault"][f]["det_lat_samples"] = lat_stats(
                [r["det_lat_samples"] for _, r in sel if r["detected"]])
        if f == "FREEZE":
            ho["by_fault"][f]["sens_lat_ms"] = lat_stats(
                [r["sens_lat_ms"] for _, r in sel if r["detected"]])
    ho["step_ramp"] = {}
    for style in ("step", "ramp"):
        sel = [(t, r) for t, r in pairs
               if t["style"] == style
               and t["fault"] in ("OV", "UV", "OT", "MM")]
        ho["step_ramp"][style] = {
            "trials": len(sel),
            "detected": sum(r["detected"] for _, r in sel),
            "det_lat_samples": lat_stats(
                [r["det_lat_samples"] for _, r in sel if r["detected"]]),
        }
    ho["by_batch"] = {}
    for name, lo, hi in (("classic_8cell", 20000, 21500),
                         ("condition_16cell", 30000, 31500)):
        sel = [(t, r) for t, r in pairs if lo <= t["seed"] < hi]
        ho["by_batch"][name] = {
            "trials": len(sel),
            "fault_trials": sum(1 for t, _ in sel
                                if t["fault"] != "NONE"),
            "detected": sum(r["detected"] for _, r in sel),
            "falsepos": sum(r["falsepos"] for _, r in sel),
        }
    ho["by_ambient"] = {}
    for amb in (-10, 0, 25, 40):
        sel = [(t, r) for t, r in pairs
               if t["seed"] >= 30000 and t["ambient"] == amb]
        ho["by_ambient"][str(amb)] = {
            "trials": len(sel),
            "fault_trials": sum(1 for t, _ in sel
                                if t["fault"] != "NONE"),
            "fault_detected": sum(r["detected"] for _, r in sel),
            "falsepos": sum(r["falsepos"] for _, r in sel),
        }
    none_cond = [(t, r) for t, r in pairs
                 if t["fault"] == "NONE" and t["seed"] >= 30000]
    ho["none_condition_trials"] = {
        "trials": len(none_cond),
        "with_degraded_cell": sum(1 for t, _ in none_cond
                                  if t["deg_sag"] > 0),
        "with_noise": sum(1 for t, _ in none_cond if t["noise"] > 0),
        "any_fault_counter": sum(
            1 for _, r in none_cond
            if any(v > 0 for v in r["faults"].values())),
    }
    ho["total_detected"] = sum(v["detected"]
                               for v in ho["by_fault"].values())
    ho["total_fault_trials"] = sum(
        v["trials"] for k, v in ho["by_fault"].items() if k != "NONE")
    ho["total_falsepos"] = sum(v["falsepos"]
                               for v in ho["by_fault"].values())

    # ---------------- A/B --------------------------------------
    t_ab = load_truth(("ab-gen.log",))
    t_ab2 = load_truth(("ab-gen2.log",))
    assert t_ab == t_ab2, "A/B TRUTH streams differ"
    enf = load_trials("ab-enforce-sup.log")
    mon = load_trials("ab-monitor-sup.log")
    assert len(t_ab) == len(enf) == len(mon) == 600
    pe = list(zip(t_ab, enf))
    pm = list(zip(t_ab, mon))
    validate(pe)
    validate(pm)
    assert all(r["monitor"] == 0 for _, r in pe)
    assert all(r["monitor"] == 1 for _, r in pm)
    print("A/B join validated: 600 trials x 2 modes, TRUTH identical")

    ab = res["ab"]
    ab["trials_per_mode"] = 600
    ab["by_fault"] = {}
    for f in FAULTS:
        se = [(t, r) for t, r in pe if t["fault"] == f]
        sm = [(t, r) for t, r in pm if t["fault"] == f]
        row = {"trials": len(se),
               "detected_enforce": sum(r["detected"] for _, r in se),
               "detected_monitor": sum(r["detected"] for _, r in sm),
               "opened_enforce": sum(r["opened"] for _, r in se),
               "opened_monitor": sum(r["opened"] for _, r in sm)}
        if f in ("OV", "UV", "OT", "MM"):
            row["exposed_enforce"] = {
                "total": sum(r["exposed"] for _, r in se),
                "mean": round(sum(r["exposed"] for _, r in se)
                              / max(1, len(se)), 2)}
            row["exposed_monitor"] = {
                "total": sum(r["exposed"] for _, r in sm),
                "mean": round(sum(r["exposed"] for _, r in sm)
                              / max(1, len(sm)), 2)}
        if f == "FREEZE":
            row["sens_exposed_enforce_ms"] = lat_stats(
                [r["sens_exposed_ms"] for _, r in se if r["detected"]])
            row["sens_exposed_monitor_ms"] = lat_stats(
                [r["sens_exposed_ms"] for _, r in sm if r["detected"]])
        ab["by_fault"][f] = row
    ab["total_exposed_enforce"] = sum(r["exposed"] for _, r in pe)
    ab["total_exposed_monitor"] = sum(r["exposed"] for _, r in pm)
    ab["total_opened_enforce"] = sum(r["opened"] for _, r in pe)
    ab["total_opened_monitor"] = sum(r["opened"] for _, r in pm)

    with open(os.path.join(VER, "heldout-results.json"), "w") as fh:
        json.dump(res, fh, indent=2)

    print("\n== held-out ==")
    for f in FAULTS:
        b = ho["by_fault"][f]
        print("%s: %d/%d detected, %d falsepos"
              % (f, b["detected"], b["trials"], b["falsepos"]))
    print("total: %d/%d fault trials, %d false positives"
          % (ho["total_detected"], ho["total_fault_trials"],
             ho["total_falsepos"]))
    print("\n== A/B ==")
    for f in FAULTS:
        b = ab["by_fault"][f]
        print("%s: det %d/%d both modes, opened enf %d mon %d"
              % (f, b["detected_enforce"], b["trials"],
                 b["opened_enforce"], b["opened_monitor"]))
    print("total exposed samples: enforce %d, monitor %d"
          % (ab["total_exposed_enforce"], ab["total_exposed_monitor"]))


if __name__ == "__main__":
    main()
