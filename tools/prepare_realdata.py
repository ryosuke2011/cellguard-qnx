#!/usr/bin/env python3
"""CellGuard real-data adapter: NASA PCoE battery traces -> replay file.

Implements verification/realdata-protocol.md (pre-registered).
Reads the four BatteryAgingARC-FY08Q4 .mat files (B0005, B0006,
B0007, B0018; provenance in verification/realdata/PROVENANCE.md),
builds 16 "quartets" (the j-th discharge cycle of each battery,
each resampled by linear interpolation to 200 points over its own
measured duration, aligned by sample index), and writes a replay
file for `bms_gen replay`: 64 envelope trials (8 fault classes x
8, classes NONE OV UV OT MM FREEZE DRIFT STUCK) plus one
full-range scope probe.

The pack is an assembly of four real measured cell traces; it is
described that way everywhere. pack_v is the sum of the true cell
voltages (plus the MM offset on MM trials); for OV/UV/OT/FREEZE/
NONE it is the sum of the reported cells, matching the synthetic
generators' conventions.

Injection parameters are drawn per trial from random.Random
seeded 70000 + trial_index, in a fixed draw order, and recorded
on the TRIALHDR line so the whole campaign is reproducible from
this file alone.

Usage: prepare_realdata.py [--mat-dir verification/realdata/raw]
                           [--out verification/realdata/pack-replay.txt]
"""
import argparse
import os
import random
import sys

import numpy as np
import scipy.io as sio

CELLS = ["B0005", "B0006", "B0007", "B0018"]
NRES = 200
ENV_LO = 2.90
CLASSES = ["NONE", "OV", "UV", "OT", "MM", "FREEZE", "DRIFT", "STUCK"]
CODES = {"NONE": 0, "OV": 1, "OT": 2, "FREEZE": 3, "MM": 4,
         "UV": 5, "DRIFT": 6, "STUCK": 7}
QUARTETS = [int(round(x)) for x in np.linspace(0, 131, 16)]


def load_discharge(mat_dir, name):
    path = os.path.join(mat_dir, name + ".mat")
    m = sio.loadmat(path, squeeze_me=True, struct_as_record=False)
    key = [k for k in m if not k.startswith("__")][0]
    out = []
    for c in m[key].cycle:
        if c.type != "discharge":
            continue
        d = c.data
        t = np.atleast_1d(np.asarray(d.Time, dtype=float))
        v = np.atleast_1d(np.asarray(d.Voltage_measured, dtype=float))
        tmp = np.atleast_1d(np.asarray(d.Temperature_measured,
                                       dtype=float))
        out.append((t, v, tmp))
    return out


def resample(t, y, n=NRES):
    return np.interp(np.linspace(t[0], t[-1], n), t, y)


def build_quartet(discharges, j):
    """Return (cells[4][NRES], temps[2][NRES]) for quartet j."""
    cells, temps = [], []
    for bi, name in enumerate(CELLS):
        t, v, tmp = discharges[name][j]
        cells.append(resample(t, v))
        if bi == 0:
            temps.append(resample(t, tmp))
        elif bi == 1:
            temps.append(resample(t, tmp))
    return cells, temps


def envelope_len(cells):
    """First index where any cell < ENV_LO; NRES if never."""
    stack = np.vstack(cells)
    below = np.where((stack < ENV_LO).any(axis=0))[0]
    return int(below[0]) if len(below) else NRES


def draw_params(rng, cls):
    """Draw injection parameters in a fixed order (protocol)."""
    p = {"cell": rng.randrange(4), "inj_at": 22 + rng.randrange(24),
         "style": "none", "freeze_ms": 0, "mag": 0.0, "step": 0.0,
         "rate": 0.0, "cap": 0.0, "dir": 0}
    if cls == "OV":
        if rng.randrange(2):
            p["style"] = "ramp"
            p["step"] = 0.02 + 0.01 * rng.randrange(4)
        else:
            p["style"] = "step"
            p["mag"] = 4.32 + 0.01 * rng.randrange(30)
    elif cls == "UV":
        if rng.randrange(2):
            p["style"] = "ramp"
            p["step"] = 0.02 + 0.01 * rng.randrange(4)
        else:
            p["style"] = "step"
            p["mag"] = 2.68 - 0.01 * rng.randrange(30)
    elif cls == "OT":
        if rng.randrange(2):
            p["style"] = "ramp"
            p["step"] = 2.0 + rng.randrange(4)
        else:
            p["style"] = "step"
            p["mag"] = 66.0 + rng.randrange(25)
    elif cls == "MM":
        if rng.randrange(2):
            p["style"] = "ramp"
            p["step"] = 0.05 + 0.01 * rng.randrange(8)
        else:
            p["style"] = "step"
            p["mag"] = 0.50 + 0.01 * rng.randrange(100)
    elif cls == "FREEZE":
        p["style"] = "hold"
        p["freeze_ms"] = 300 + rng.randrange(500)
    elif cls == "DRIFT":
        p["style"] = "drift"
        p["rate"] = [0.002, 0.004, 0.008, 0.016][rng.randrange(4)]
        p["cap"] = [0.20, 0.35, 0.50][rng.randrange(3)]
        p["dir"] = 1 if rng.randrange(2) else -1
    elif cls == "STUCK":
        p["style"] = "stuck"
    return p


def params_str(cls, p):
    if cls in ("OV", "UV", "OT", "MM"):
        if p["style"] == "ramp":
            return "step:%.3f" % p["step"]
        return "mag:%.3f" % p["mag"]
    if cls == "FREEZE":
        return "freeze_ms:%d" % p["freeze_ms"]
    if cls == "DRIFT":
        return "rate:%.4f,cap:%.2f,dir:%+d" % (p["rate"], p["cap"],
                                               p["dir"])
    return "-"


def build_trial(cells, temps, nsamples, cls, p):
    """Return (rows, max_dev): rows are (reported cells[4], t0, t1,
    pack_v) per sample; true values are the quartet traces."""
    true = [c[:nsamples] for c in cells]
    t0 = temps[0][:nsamples]
    t1 = temps[1][:nsamples]
    rep = [c.copy() for c in true]
    rt1 = t1.copy()
    cell, inj_at = p["cell"], p["inj_at"]
    max_dev = 0.0
    frozen = None
    if cls == "STUCK" and inj_at < nsamples:
        frozen = float(true[cell][inj_at])
    for n in range(nsamples):
        if n < inj_at:
            continue
        k = n - inj_at + 1
        if cls == "OV":
            rep[cell][n] = (min(4.18 + p["step"] * k, 4.65)
                            if p["style"] == "ramp" else p["mag"])
        elif cls == "UV":
            rep[cell][n] = (max(2.87 - p["step"] * k, 2.30)
                            if p["style"] == "ramp" else p["mag"])
        elif cls == "OT":
            rt1[n] = (min(52.0 + p["step"] * k, 95.0)
                      if p["style"] == "ramp" else p["mag"])
        elif cls == "DRIFT":
            dev = min(p["cap"], p["rate"] * k)
            v = float(true[cell][n]) + p["dir"] * dev
            v = min(max(v, 2.90), 4.20)
            rep[cell][n] = v
            max_dev = max(max_dev, abs(v - float(true[cell][n])))
        elif cls == "STUCK":
            rep[cell][n] = frozen
            max_dev = max(max_dev,
                          abs(frozen - float(true[cell][n])))
    rows = []
    for n in range(nsamples):
        if cls == "MM":
            off = 0.0
            if n >= inj_at:
                k = n - inj_at + 1
                off = (min(0.10 + p["step"] * k, 1.60)
                       if p["style"] == "ramp" else p["mag"])
            pack = sum(float(rep[c][n]) for c in range(4)) + off
        elif cls in ("DRIFT", "STUCK"):
            pack = sum(float(true[c][n]) for c in range(4))
        else:
            pack = sum(float(rep[c][n]) for c in range(4))
        rows.append(([float(rep[c][n]) for c in range(4)],
                     float(t0[n]), float(rt1[n]), pack))
    return rows, max_dev


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mat-dir", default="verification/realdata/raw")
    ap.add_argument("--out", default="verification/realdata/pack-replay.txt")
    args = ap.parse_args()

    discharges = {name: load_discharge(args.mat_dir, name)
                  for name in CELLS}
    for name in CELLS:
        print("%s: %d discharge cycles" % (name, len(discharges[name])),
              file=sys.stderr)
    quartets = [build_quartet(discharges, j) for j in QUARTETS]

    lines = []
    lines.append("# CellGuard real-data replay file - generated by "
                 "tools/prepare_realdata.py")
    lines.append("# Source: NASA PCoE Battery Data Set (Saha & "
                 "Goebel 2007), BatteryAgingARC-FY08Q4; see "
                 "verification/realdata/PROVENANCE.md")
    lines.append("# Protocol: verification/realdata-protocol.md")

    def emit(idx, cls, q, nsamples, scope):
        cells, temps = quartets[q]
        p = draw_params(random.Random(70000 + idx), cls) \
            if cls != "NONE" else {"cell": -1, "inj_at": 0,
                                   "style": "none", "freeze_ms": 0,
                                   "mag": 0.0, "step": 0.0, "rate": 0.0,
                                   "cap": 0.0, "dir": 0}
        rows, max_dev = build_trial(cells, temps, nsamples, cls, p)
        src = ",".join("%s#%d" % (CELLS[i], QUARTETS[q])
                       for i in range(4))
        lines.append(
            "TRIALHDR idx=%d fault=%s code=%d cell=%d inj_at=%d "
            "style=%s params=%s freeze_ms=%d max_dev=%.3f "
            "nsamples=%d src=%s scope=%s"
            % (idx, cls, CODES[cls], p["cell"], p["inj_at"],
               p["style"], params_str(cls, p), p["freeze_ms"],
               max_dev, nsamples, src, scope))
        for cells_v, t0, t1, pack in rows:
            lines.append("%.5f %.5f %.5f %.5f %.3f %.3f %.5f"
                         % (cells_v[0], cells_v[1], cells_v[2],
                            cells_v[3], t0, t1, pack))
        lines.append("ENDTRIAL")
        return nsamples

    for t in range(64):
        cls = CLASSES[t // 8]
        q = (2 * (t // 8) + (t % 8)) % 16
        n = envelope_len(quartets[q][0])
        if n < 120:
            raise SystemExit("quartet %d envelope prefix too short: "
                             "%d samples" % (q, n))
        emit(t, cls, q, n, "env")
    emit(64, "NONE", 0, NRES, "full")

    with open(args.out, "w") as f:
        f.write("\n".join(lines) + "\n")
    print("wrote %s (%d lines)" % (args.out, len(lines)),
          file=sys.stderr)


if __name__ == "__main__":
    main()
