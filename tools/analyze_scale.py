#!/usr/bin/env python3
"""Re-analysis of the committed CellGuard scale-run raw logs.

No new measurement: joins the generator TRUTH lines
(verification/scale-gen1.log + scale-gen2.log, in run order) with
the supervisor TRIAL lines (verification/scale-sup.log) positionally
- the run driver (tests/run_scale.py) ran the classic batch first,
then the condition batch, against one supervisor session - and
recomputes every published aggregate. The recomputation is checked
against verification/scale-results.json; any mismatch aborts.

New breakdowns produced (all from the same committed logs):
  - step vs ramp detection latency for the value faults
  - per-batch (classic 8-cell / condition-axis 16-cell) results
  - latency histograms (samples for value faults, ms for FREEZE)
  - no-fault trials under each condition axis (degraded cell /
    sensor noise) - the false-positive side of the condition axes

Output: verification/scale-analysis.json
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VER = os.path.join(ROOT, "verification")

KV = re.compile(r"(\w+)=([^\s]+)")


def parse_kv(line):
    return dict(KV.findall(line))


def load_truth():
    rows = []
    for name in ("scale-gen1.log", "scale-gen2.log"):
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


def load_trials():
    rows = []
    with open(os.path.join(VER, "scale-sup.log")) as f:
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
            "p95": pct(vals, 95), "p99": pct(vals, 99), "max": max(vals),
            "mean": round(sum(vals) / len(vals), 2)}


def main():
    truth = load_truth()
    trials = load_trials()
    assert len(truth) == 3000, len(truth)
    assert len(trials) == 3000, len(trials)

    pairs = list(zip(truth, trials))
    # positional-join validation: pack size must agree on every row,
    # and the supervisor's per-rule counters must agree with the
    # generator's ground-truth fault type.
    fmap = {"OV": "ov", "UV": "uv", "OT": "ot", "MM": "mm",
            "FREEZE": "sens"}
    for t, r in pairs:
        assert t["cells"] == r["cells"], (t, r)
        if t["fault"] == "NONE":
            assert r["detected"] == 0 and r["falsepos"] == 0
            assert all(v == 0 for v in r["faults"].values())
        else:
            key = fmap[t["fault"]]
            assert (r["faults"][key] > 0) == (r["detected"] == 1), (t, r)
            assert r["falsepos"] == 0, (t, r)

    pub = json.load(open(os.path.join(VER, "scale-results.json")))

    # ---- recompute the published aggregates -------------------------
    by_fault = {}
    for f in ("OV", "UV", "OT", "MM", "FREEZE", "NONE"):
        sel = [(t, r) for t, r in pairs if t["fault"] == f]
        by_fault[f] = {
            "trials": len(sel),
            "detected": sum(r["detected"] for _, r in sel),
            "falsepos": sum(r["falsepos"] for _, r in sel),
        }
        ref = pub["by_fault"][f]
        assert by_fault[f]["trials"] == ref["trials"], f
        assert by_fault[f]["detected"] == ref["detected"], f
        assert by_fault[f]["falsepos"] == ref["falsepos"], f

    by_ambient = {}
    for amb in (-10, 0, 25, 40):
        sel = [(t, r) for t, r in pairs
               if t["seed"] >= 5000 and t["ambient"] == amb]
        by_ambient[str(amb)] = {
            "trials": len(sel),
            "fault_trials": sum(1 for t, _ in sel if t["fault"] != "NONE"),
            "fault_detected": sum(r["detected"] for _, r in sel),
            "falsepos": sum(r["falsepos"] for _, r in sel),
        }
        ref = pub["by_ambient"][str(amb)]
        assert by_ambient[str(amb)] == ref, (amb, by_ambient[str(amb)], ref)

    det_lat = {}
    for f in ("OV", "UV", "OT", "MM"):
        vals = [r["det_lat_samples"] for t, r in pairs
                if t["fault"] == f and r["detected"] == 1]
        det_lat[f] = lat_stats(vals)
        ref = pub["det_lat_samples"][f]
        for k in ("n", "min", "p50", "p95", "p99", "max"):
            assert det_lat[f][k] == ref[k], (f, k)
        assert abs(det_lat[f]["mean"] - ref["mean"]) < 0.011, f

    sens_vals = [r["sens_lat_ms"] for t, r in pairs
                 if t["fault"] == "FREEZE" and r["detected"] == 1]
    sens = lat_stats(sens_vals)
    ref = pub["sens_lat_ms"]
    for k in ("n", "min", "p50", "p95", "p99", "max"):
        assert sens[k] == ref[k], k
    assert abs(sens["mean"] - ref["mean"]) < 0.011

    total_detected = sum(v["detected"] for v in by_fault.values())
    total_fault = sum(v["trials"] for k, v in by_fault.items()
                      if k != "NONE")
    assert total_detected == total_fault == 2500
    assert sum(v["falsepos"] for v in by_fault.values()) == 0
    print("cross-check vs scale-results.json: ALL MATCH "
          "(3000 trials, 2500/2500 detected, 0 false positives)")

    # ---- new breakdown 1: step vs ramp (value faults) ---------------
    style_out = {}
    for style in ("step", "ramp"):
        sel = [(t, r) for t, r in pairs
               if t["style"] == style and t["fault"] in
               ("OV", "UV", "OT", "MM")]
        vals = [r["det_lat_samples"] for _, r in sel if r["detected"]]
        style_out[style] = {
            "trials": len(sel),
            "detected": sum(r["detected"] for _, r in sel),
            "latency": lat_stats(vals),
            "latency_hist": {str(v): vals.count(v)
                             for v in sorted(set(vals))},
        }
    style_by_fault = {}
    for f in ("OV", "UV", "OT", "MM"):
        style_by_fault[f] = {}
        for style in ("step", "ramp"):
            sel = [(t, r) for t, r in pairs
                   if t["fault"] == f and t["style"] == style]
            vals = [r["det_lat_samples"] for _, r in sel if r["detected"]]
            style_by_fault[f][style] = {
                "trials": len(sel),
                "detected": sum(r["detected"] for _, r in sel),
                "latency": lat_stats(vals),
            }

    # ---- new breakdown 2: per batch ---------------------------------
    batch_out = {}
    for name, lo, hi in (("classic_8cell", 1000, 2500),
                         ("condition_16cell", 5000, 6500)):
        sel = [(t, r) for t, r in pairs if lo <= t["seed"] < hi]
        per = {}
        for f in ("OV", "UV", "OT", "MM", "FREEZE", "NONE"):
            s2 = [(t, r) for t, r in sel if t["fault"] == f]
            per[f] = {"trials": len(s2),
                      "detected": sum(r["detected"] for _, r in s2)}
        batch_out[name] = {
            "trials": len(sel), "per_fault": per,
            "falsepos": sum(r["falsepos"] for _, r in sel),
        }

    # ---- new breakdown 3: latency histograms -------------------------
    hist = {}
    for f in ("OV", "UV", "OT", "MM"):
        vals = [r["det_lat_samples"] for t, r in pairs
                if t["fault"] == f and r["detected"] == 1]
        hist[f] = {str(v): vals.count(v) for v in sorted(set(vals))}
    sens_hist = {str(v): sens_vals.count(v)
                 for v in sorted(set(sens_vals))}

    # ---- new breakdown 4: NONE trials per condition axis (mode 2) ---
    none2 = [(t, r) for t, r in pairs
             if t["seed"] >= 5000 and t["fault"] == "NONE"]
    axis = {
        "with_degraded_cell": sum(1 for t, _ in none2 if t["deg_cell"] >= 0),
        "with_sensor_noise": sum(1 for t, _ in none2 if t["noise"] > 0),
        "with_both": sum(1 for t, _ in none2
                         if t["deg_cell"] >= 0 and t["noise"] > 0),
        "plain": sum(1 for t, _ in none2
                     if t["deg_cell"] < 0 and t["noise"] == 0),
        "total": len(none2),
        "falsepos": sum(r["falsepos"] for _, r in none2),
        "any_fault_counter": sum(sum(r["faults"].values())
                                 for _, r in none2),
    }

    out = {
        "source": "recomputed from verification/scale-gen1.log, "
                  "scale-gen2.log, scale-sup.log; cross-checked "
                  "against verification/scale-results.json",
        "by_fault": by_fault, "by_ambient_mode2": by_ambient,
        "det_lat_samples": det_lat, "sens_lat_ms": sens,
        "style_value_faults": style_out, "style_by_fault": style_by_fault,
        "by_batch": batch_out, "latency_hist": hist,
        "sens_lat_hist": sens_hist, "none_trials_mode2_axes": axis,
    }
    with open(os.path.join(VER, "scale-analysis.json"), "w") as f:
        json.dump(out, f, indent=1, sort_keys=True)

    print("step :", style_out["step"])
    print("ramp :", style_out["ramp"])
    print("batch:", {k: (v["trials"], v["falsepos"])
                      for k, v in batch_out.items()})
    print("NONE mode2 axes:", axis)
    print("wrote verification/scale-analysis.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
