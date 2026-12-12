#!/usr/bin/env python3
"""CellGuard large-scale randomized fault-injection run (brush-up wave).

Runs, inside the QNX guest, against one stats-mode supervisor:
  - 1,500 classic trials (seeds 1000..2499, 8 cells, 2 ms pace)
  - 1,500 condition-axis trials (seeds 5000..6499, 16 cells, 2 ms
    pace; ambient temperature / degraded cell / sensor noise axes)

The 2 ms pace is a burst pace for statistical scale: per-sample
detection logic is pacing-independent except the FREEZE channel,
whose hold is wall-clock in the generator in both modes (and the
canonical 50 Hz suite in guest-test.sh remains the pacing-realistic
evidence). Raw guest logs are saved to verification/scale-*.log and
aggregated into verification/scale-results.json.
"""
import json, os, re, socket, subprocess, sys, time

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR = os.path.join(PROJECT, "verification")
SERIAL_SOCK = "/tmp/qnx-serial.sock"
PORT = 8911

class Console:
    def __init__(self):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.connect(SERIAL_SOCK)
        self.s.settimeout(2.0)
        self.buf = b""
    def read_until(self, needle, timeout):
        end = time.time() + timeout
        while needle.encode() not in self.buf:
            if time.time() > end:
                raise TimeoutError("waiting for %r; tail: %r" % (needle, self.buf[-300:]))
            try:
                data = self.s.recv(65536)
                if data:
                    self.buf += data
            except socket.timeout:
                pass
        idx = self.buf.index(needle.encode()) + len(needle)
        out, self.buf = self.buf[:idx], self.buf[idx:]
        return out.decode(errors="replace")
    def cmd(self, command, tag, timeout=120):
        self.buf = b""
        line = 'echo "PG-BEGIN-""%s"; %s; echo "PG-END-""%s" rc=$?\n' % (tag, command, tag)
        self.s.sendall(line.encode())
        text = self.read_until("PG-END-%s" % tag, timeout)
        try:
            text += self.read_until("\n", 5)
        except TimeoutError:
            pass
        return text

def pct(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    i = min(len(s) - 1, max(0, int(round(p / 100.0 * (len(s) - 1)))))
    return s[i]

def agg(vals):
    if not vals:
        return {"n": 0}
    return {"n": len(vals), "min": min(vals), "p50": pct(vals, 50),
            "p95": pct(vals, 95), "p99": pct(vals, 99), "max": max(vals),
            "mean": round(sum(vals) / len(vals), 2)}

INJ = {0: "NONE", 1: "OV", 2: "OT", 3: "FREEZE", 4: "MM", 5: "UV"}

def main():
    os.makedirs(OUTDIR, exist_ok=True)
    server = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT),
                               "--bind", "0.0.0.0"], cwd=PROJECT,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(1)
        con = Console()
        for attempt in range(40):
            con.s.sendall(b"\n")
            try:
                con.read_until("#", 8)
                break
            except TimeoutError:
                if attempt == 39:
                    raise
                print("console busy, waiting (attempt %d)" % attempt, flush=True)
        dep = con.cmd("mkdir -p /data/qnx-bms && cd /data/qnx-bms && "
                      "curl -s -O http://10.0.2.2:%d/build/bms-gen && "
                      "curl -s -O http://10.0.2.2:%d/build/bms-sup && "
                      "chmod +x bms-gen bms-sup && ls -la" % (PORT, PORT),
                      "DEPLOY", timeout=60)
        print(dep[-400:], flush=True)
        out = con.cmd("cd /data/qnx-bms && rm -f scale-sup.log scale-gen1.log scale-gen2.log && "
                      "nohup ./bms-sup stats > scale-sup.log 2>&1 & sleep 2 && "
                      "echo SUP-STARTED; ls -la /data/qnx-bms",
                      "SUP", timeout=60)
        print(out[-300:], flush=True)
        out = con.cmd("cd /data/qnx-bms && ./bms-gen trials 1000 1500 8 2 > scale-gen1.log 2>&1; "
                      "echo GEN1-DONE; grep -c TRUTH scale-gen1.log",
                      "GEN1", timeout=1500)
        print(out[-300:], flush=True)
        out = con.cmd("cd /data/qnx-bms && ./bms-gen trials2 5000 1500 16 2 > scale-gen2.log 2>&1; "
                      "echo GEN2-DONE; grep -c TRUTH scale-gen2.log",
                      "GEN2", timeout=1500)
        print(out[-300:], flush=True)
        out = con.cmd("cd /data/qnx-bms && ./bms-gen quit; sleep 2; "
                      "echo SUP TAIL; tail -3 scale-sup.log; grep -c TRIAL scale-sup.log",
                      "QUIT", timeout=60)
        print(out[-400:], flush=True)
        sup = con.cmd("cat /data/qnx-bms/scale-sup.log", "CATSUP", timeout=300)
        gen1 = con.cmd("cat /data/qnx-bms/scale-gen1.log", "CATG1", timeout=300)
        gen2 = con.cmd("cat /data/qnx-bms/scale-gen2.log", "CATG2", timeout=300)
        con.s.close()
    finally:
        server.terminate()

    def body(text, tag):
        t = text.split("PG-BEGIN-%s" % tag, 1)[1]
        t = t.split("PG-END-%s" % tag, 1)[0]
        return t.replace("\r\n", "\n").replace("\r", "\n")
    sup_t, g1_t, g2_t = body(sup, "CATSUP"), body(gen1, "CATG1"), body(gen2, "CATG2")
    for name, t in (("scale-sup.log", sup_t), ("scale-gen1.log", g1_t), ("scale-gen2.log", g2_t)):
        with open(os.path.join(OUTDIR, name), "w") as f:
            f.write(t)

    truths = []
    for t in (g1_t, g2_t):
        for m in re.finditer(r"TRUTH seed=(\d+) cells=(\d+) fault=(\S+) cell=(\d+) inj_at=(\d+) "
                             r"style=(\S+) ambient=(-?\d+) deg_cell=(-?\d+) deg_sag=([\d.]+) noise=([\d.]+)", t):
            truths.append({"seed": int(m.group(1)), "cells": int(m.group(2)),
                           "fault": m.group(3), "ambient": int(m.group(7)),
                           "deg_cell": int(m.group(8)), "noise": float(m.group(10))})
    trials = []
    for m in re.finditer(r"TRIAL cells=(\d+) inj=(\d+) detected=(\d+) falsepos=(\d+) "
                         r"faults_ov=(\d+) faults_uv=(\d+) faults_ot=(\d+) faults_mm=(\d+) "
                         r"faults_sens=(\d+) det_lat_samples=(-?\d+) sens_lat_ms=(-?\d+) samples=(\d+)", sup_t):
        trials.append({"cells": int(m.group(1)), "inj": INJ[int(m.group(2))],
                       "detected": int(m.group(3)), "falsepos": int(m.group(4)),
                       "det_lat": int(m.group(10)), "sens_lat_ms": int(m.group(11))})
    print("truths=%d trials=%d" % (len(truths), len(trials)))
    assert len(truths) == len(trials), "TRUTH/TRIAL count mismatch - join unsafe"
    for tr, tv in zip(truths, trials):
        assert tr["fault"] == tv["inj"], "join misaligned at %s vs %s" % (tr, tv)
        tr.update(tv)

    res = {"total_trials": len(trials), "by_fault": {}, "by_ambient": {},
           "det_lat_samples": {}, "sens_lat_ms": agg([t["sens_lat_ms"] for t in trials
                                                      if t["inj"] == "FREEZE" and t["detected"]]),
           "falsepos_trials": sum(t["falsepos"] for t in trials)}
    for f in ("OV", "UV", "OT", "MM", "FREEZE", "NONE"):
        sub = [t for t in truths if t["fault"] == f]
        res["by_fault"][f] = {"trials": len(sub),
                              "detected": sum(t["detected"] for t in sub),
                              "falsepos": sum(t["falsepos"] for t in sub)}
        if f in ("OV", "UV", "OT", "MM"):
            res["det_lat_samples"][f] = agg([t["det_lat"] for t in sub if t["detected"] and t["det_lat"] >= 0])
    for amb in (-10, 0, 25, 40):
        sub = [t for t in truths if t["cells"] == 16 and t["ambient"] == amb]
        if sub:
            res["by_ambient"][str(amb)] = {
                "trials": len(sub),
                "fault_trials": sum(1 for t in sub if t["fault"] != "NONE"),
                "fault_detected": sum(t["detected"] for t in sub if t["fault"] != "NONE"),
                "falsepos": sum(t["falsepos"] for t in sub)}
    res["mode1_classic_8cell"] = {"trials": sum(1 for t in truths if t["cells"] == 8)}
    res["mode2_condition_16cell"] = {"trials": sum(1 for t in truths if t["cells"] == 16)}
    with open(os.path.join(OUTDIR, "scale-results.json"), "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res, indent=2))

if __name__ == "__main__":
    main()
