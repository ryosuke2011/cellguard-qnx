#!/usr/bin/env python3
"""Scale-run results chart, generated only from the committed
analysis (verification/scale-analysis.json, itself recomputed from
the committed raw logs and cross-checked against
verification/scale-results.json). No new measurement.

Output: verification/scale-results-chart.png
"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VER = os.path.join(ROOT, "verification")

A = json.load(open(os.path.join(VER, "scale-analysis.json")))

fig, axes = plt.subplots(2, 2, figsize=(13, 9))
fig.suptitle("CellGuard scale run - 3,000 randomized fault-injection trials\n"
             "2,500/2,500 fault trials detected - 0 false-positive trials",
             fontsize=14, fontweight="bold")

# A: detection-latency distribution, value faults
ax = axes[0][0]
faults = ["OV", "UV", "OT", "MM"]
lat = [0, 1, 2, 3, 4]
w = 0.2
for i, f in enumerate(faults):
    hist = A["latency_hist"][f]
    counts = [hist.get(str(v), 0) for v in lat]
    ax.bar([v + (i - 1.5) * w for v in lat], counts, width=w, label=f)
ax.set_xticks(lat)
ax.set_xlabel("detection latency (samples after injection marker)")
ax.set_ylabel("trials")
ax.set_title("A. Latency distribution - value faults (500 trials each)")
ax.legend(title="fault")

# B: step vs ramp
ax = axes[0][1]
x = np.arange(len(faults))
step_mean = [A["style_by_fault"][f]["step"]["latency"]["mean"]
             for f in faults]
ramp_mean = [A["style_by_fault"][f]["ramp"]["latency"]["mean"]
             for f in faults]
ax.bar(x - 0.2, step_mean, width=0.4, label="step")
ax.bar(x + 0.2, ramp_mean, width=0.4, label="ramp")
for xi, f in zip(x, faults):
    n = A["style_by_fault"][f]["step"]["trials"]
    ax.annotate("0 in all %d" % n, (xi - 0.2, 0.06),
                ha="center", fontsize=8, rotation=90)
ax.set_xticks(x)
ax.set_xticklabels(faults)
ax.set_ylabel("mean detection latency (samples)")
ax.set_title("B. Step faults: latency 0 in every trial;\n"
             "ramp latency is the ramp's own threshold-crossing time")
ax.legend(title="injection style")

# C: FREEZE latency histogram
ax = axes[1][0]
ms = sorted(int(k) for k in A["sens_lat_hist"])
counts = [A["sens_lat_hist"][str(v)] for v in ms]
ax.bar([str(v) for v in ms], counts)
ax.set_xlabel("sensor-freeze detection latency (ms, threshold: 250 ms gap)")
ax.set_ylabel("trials")
ax.set_title("C. Sensor-freeze latency - 500 trials "
             "(p50 303 ms, max 315 ms)")

# D: detection by ambient temperature (condition batch)
ax = axes[1][1]
ambs = ["-10", "0", "25", "40"]
det = [A["by_ambient_mode2"][a]["fault_detected"] for a in ambs]
tot = [A["by_ambient_mode2"][a]["fault_trials"] for a in ambs]
ax.bar([a + " C" for a in ambs], det)
for i, (d, t) in enumerate(zip(det, tot)):
    ax.annotate("%d/%d" % (d, t), (i, d + 6), ha="center", fontsize=10)
ax.set_ylim(0, max(tot) * 1.15)
ax.set_ylabel("fault trials detected")
ax.set_title("D. Detection by ambient temperature (16-cell condition batch)\n"
             "0 false positives at every temperature")

fig.tight_layout(rect=[0, 0, 1, 0.93])
out = os.path.join(VER, "scale-results-chart.png")
fig.savefig(out, dpi=110)
print("wrote", out)
