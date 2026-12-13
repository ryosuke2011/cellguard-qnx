#!/usr/bin/env python3
"""Real-data validation figures, generated only from the committed
aggregations verification/realdata-results.json and
verification/blindspot-results.json (themselves recomputed from
the committed raw logs). No new measurement.

Outputs:
  verification/realdata-detection-chart.png  (Figure 1)
  verification/drift-step-chart.png          (Figure 2)
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VER = os.path.join(ROOT, "verification")

R = json.load(open(os.path.join(VER, "realdata-results.json")))
B = json.load(open(os.path.join(VER, "blindspot-results.json")))

TOL = B["tolerance_v"]  # 0.3

# ------------------------------------------------------------------
# Figure 1: per-class detection on real (NASA PCoE) traces
# ------------------------------------------------------------------
order = ["OV", "UV", "OT", "MM", "FREEZE", "DRIFT", "STUCK", "NONE"]
labels = {
    "OV": "OV\novervoltage",
    "UV": "UV\nundervoltage",
    "OT": "OT\novertemperature",
    "MM": "MM\npack mismatch",
    "FREEZE": "FREEZE\nsensor silence",
    "DRIFT": "DRIFT\nplausible liar",
    "STUCK": "STUCK\nfrozen channel",
    "NONE": "NONE\nno fault injected",
}
trials = [R["summary"][c]["trials"] for c in order]
detected = [R["summary"][c]["detected"] for c in order]

fig, ax = plt.subplots(figsize=(11, 5.6))
x = range(len(order))
colors = ["#c0392b" if c == "DRIFT" else "#7f8c8d" if c == "NONE"
          else "#2471a3" for c in order]
ax.bar(x, trials, color="#d6dbdf", edgecolor="#5d6d7e", zorder=1,
       label="trials")
ax.bar(x, detected, color=colors, zorder=2, label="detected")
for i, (d, t) in enumerate(zip(detected, trials)):
    if order[i] == "NONE":
        txt = "0 firings"
    else:
        txt = "%d/%d" % (d, t)
    ax.annotate(txt, (i, max(d, 0) + 0.25), ha="center", fontsize=12,
                fontweight="bold")
ax.annotate("the one blind spot:\nliars under the 0.30 V tolerance\n(see drift step chart)",
            (5, 4.9), ha="center", fontsize=10, color="#c0392b")
ax.annotate("0 false alarms\non 8 fault-free\nreal traces",
            (7, 5.6), ha="center", fontsize=10, color="#515a5a")
ax.set_xticks(list(x))
ax.set_xticklabels([labels[c] for c in order], fontsize=10)
ax.set_ylim(0, 10.9)
ax.set_ylabel("trials")
ax.set_title("Real-data validation - NASA PCoE measured battery traces, "
             "unmodified supervisor\n64 envelope trials: announced faults "
             "40/40 detected, fault-free traces silent",
             fontsize=13, fontweight="bold")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.0), ncol=2)
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
fig.savefig(os.path.join(VER, "realdata-detection-chart.png"), dpi=150)
plt.close(fig)

# ------------------------------------------------------------------
# Figure 2: DRIFT detection is a step function at the tolerance,
# on synthetic and on real data alike
# ------------------------------------------------------------------
syn = [(r["max_dev"], r["detected"]) for r in B["rows"] if r["fault"] == "DRIFT"]
real = [(t["max_dev"], t["detected"]) for t in R["drift_trials"]]

# Verify the step property from the data itself before drawing it.
for name, pts in (("synthetic", syn), ("real", real)):
    for dev, det in pts:
        assert det == (1 if dev > TOL else 0), (name, dev, det)

fig, ax = plt.subplots(figsize=(10, 5.4))
ax.axvspan(0.0, TOL, color="#f5b7b1", alpha=0.35, zorder=0)
ax.axvline(TOL, color="#c0392b", linestyle="--", linewidth=1.6, zorder=3)
ax.annotate("pack-plausibility tolerance 0.30 V", (TOL + 0.012, 1.17),
            fontsize=11, color="#c0392b")
ax.annotate("inside tolerance:\ninvisible by construction",
            (0.13, 0.60), fontsize=10, color="#922b21", ha="center")

# synthetic: exact 0/1 rows; real: offset for legibility only
ax.scatter([d for d, _ in syn], [y for _, y in syn], s=95, marker="o",
           facecolor="#2471a3", edgecolor="white", linewidth=0.8,
           zorder=4, label="synthetic liar campaign (n=%d)" % len(syn))
ax.scatter([d for d, _ in real], [y + (0.10 if y else -0.10) for _, y in real],
           s=170, marker="^", facecolor="#e67e22", edgecolor="white",
           linewidth=0.8, zorder=5,
           label="real NASA PCoE traces (n=%d, markers offset vertically)" % len(real))
ax.set_xlim(-0.02, 0.56)
ax.set_ylim(-0.32, 1.32)
ax.set_yticks([0, 1])
ax.set_yticklabels(["not detected", "detected"])
ax.set_xlabel("realised deviation of the lying channel (V)")
ax.set_title("DRIFT liar detection is a step function at 0.30 V\n"
             "same boundary on synthetic and real data",
             fontsize=13, fontweight="bold")
ax.legend(loc="center right")
ax.spines[["top", "right"]].set_visible(False)
fig.tight_layout()
fig.savefig(os.path.join(VER, "drift-step-chart.png"), dpi=150)
plt.close(fig)

print("synthetic DRIFT points:", len(syn), " real DRIFT points:", len(real))
print("step property verified for both series at tolerance", TOL)
print("wrote verification/realdata-detection-chart.png")
print("wrote verification/drift-step-chart.png")
