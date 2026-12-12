#!/usr/bin/env python3
"""Resume the held-out driver after a console-side timeout.

What happened: tests/run_heldout.py completed phase 0 (gate
14/14 PASS) and phase 1 batch 1, then its blocking console read
for batch 2 (trials2, seeds 30000-31499) hit the 1,500 s read
timeout and the driver exited. The guest-side command line was
a single shell line; the generator kept running in the guest
after the console disconnected. The evaluation itself was NOT
re-run and no trial was repeated.

This script therefore does not start phase 1 again. It
reconnects, sends nothing until the still-running batch-2
command prints its own PG-END-GEN2 marker, verifies the TRUTH
count from that same output, quits the evaluation supervisor,
verifies 3,000 TRIAL lines, then runs phase 2 (A/B) with a
poll-based wait (background generator + count polling instead
of one long blocking read), and fetches all logs.
"""
import os
import re
import subprocess
import sys
import time
import socket

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_heldout import (Lock, Console, wait_ready, body, save,
                         expect, VM_DIR, GUEST_DIR, PORT, OUTDIR)


def poll_gen(con, logname, wanted, tag, timeout=1500):
    """Poll `grep -c TRUTH <logname>` until it reaches `wanted`."""
    end = time.time() + timeout
    while time.time() < end:
        out = con.cmd("grep -c TRUTH %s/%s" % (GUEST_DIR, logname),
                      tag, timeout=30)
        t = body(out, tag)
        nums = [ln.strip() for ln in t.strip().splitlines()
                if re.fullmatch(r"\d+", ln.strip())]
        if nums and int(nums[-1]) >= wanted:
            return int(nums[-1])
        time.sleep(20)
    raise SystemExit("poll timeout for %s" % logname)


def trial_count(con, logname, tag):
    out = con.cmd("grep -c TRIAL %s/%s" % (GUEST_DIR, logname),
                  tag, timeout=30)
    t = body(out, tag)
    nums = [ln.strip() for ln in t.strip().splitlines()
            if re.fullmatch(r"\d+", ln.strip())]
    if not nums:
        raise SystemExit("no TRIAL count for %s: %r" % (logname, t[-200:]))
    return int(nums[-1])


def main():
    with Lock(VM_DIR):
        server = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(PORT),
             "--bind", "0.0.0.0"],
            cwd=os.path.dirname(OUTDIR),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(1)
            con = Console()
            # Batch 2 was left running in the guest shell's
            # foreground. Two cases: the shell is still busy (no
            # prompt answers), or the batch already finished
            # while no console was connected (its marker output
            # is lost; the shell sits at a prompt and the final
            # count is in the log). Probe for a prompt first -
            # a stray newline is harmless in both cases.
            busy = False
            try:
                con.s.sendall(b"\n")
                con.read_until("#", 15)
            except Exception:
                busy = True
            if busy:
                print("shell busy; waiting for in-flight GEN2...",
                      flush=True)
                text = con.read_until("PG-END-GEN2", 1800)
                lines = [ln.strip() for ln in text.splitlines()
                         if re.fullmatch(r"\d+", ln.strip())]
                if not lines:
                    raise SystemExit("GEN2 finished but no TRUTH "
                                     "count in output tail: %r"
                                     % text[-300:])
                expect(int(lines[-1]), 1500,
                       "heldout condition TRUTH")
            else:
                print("shell idle; GEN2 already finished, "
                      "verifying count from the log", flush=True)
                out = con.cmd("grep -c TRUTH %s/heldout-gen2.log"
                              % GUEST_DIR, "CHK2", timeout=30)
                nums = [ln.strip()
                        for ln in body(out, "CHK2").strip().splitlines()
                        if re.fullmatch(r"\d+", ln.strip())]
                if not nums:
                    raise SystemExit("no TRUTH count for heldout-gen2")
                expect(int(nums[-1]), 1500, "heldout condition TRUTH")

            wait_ready(con)
            out = con.cmd(
                "cd %s && ./bms-gen quit; sleep 2; "
                "grep -c TRIAL heldout-sup.log" % GUEST_DIR,
                "QUIT1", timeout=60)
            t = body(out, "QUIT1")
            nums = [ln.strip() for ln in t.strip().splitlines()
                    if re.fullmatch(r"\d+", ln.strip())]
            expect(int(nums[-1]), 3000, "heldout TRIAL")

            # ---- phase 2: A/B (poll-based) ------------------------
            out = con.cmd(
                "cd %s && rm -f ab-enforce-sup.log ab-gen.log && "
                "nohup ./bms-sup stats > ab-enforce-sup.log 2>&1 & "
                "sleep 2 && echo SUP-STARTED" % GUEST_DIR,
                "SUP2", timeout=60)
            print(out[-200:], flush=True)
            con.cmd(
                "cd %s && nohup ./bms-gen trials 40000 600 8 2 "
                "> ab-gen.log 2>&1 & echo ABGEN-STARTED" % GUEST_DIR,
                "ABGENL", timeout=60)
            expect(poll_gen(con, "ab-gen.log", 600, "ABPOLL"),
                   600, "A/B TRUTH")
            time.sleep(3)
            out = con.cmd(
                "cd %s && ./bms-gen quit; sleep 2; echo Q" % GUEST_DIR,
                "QUIT2", timeout=60)
            print(out[-200:], flush=True)
            expect(trial_count(con, "ab-enforce-sup.log", "TC2"),
                   600, "A/B enforce TRIAL")

            out = con.cmd(
                "cd %s && rm -f ab-monitor-sup.log ab-gen2.log && "
                "nohup ./bms-sup stats monitor "
                "> ab-monitor-sup.log 2>&1 & sleep 2 && "
                "echo SUP-STARTED" % GUEST_DIR, "SUP3", timeout=60)
            print(out[-200:], flush=True)
            con.cmd(
                "cd %s && nohup ./bms-gen trials 40000 600 8 2 "
                "> ab-gen2.log 2>&1 & echo ABGEN2-STARTED" % GUEST_DIR,
                "ABGEN2L", timeout=60)
            expect(poll_gen(con, "ab-gen2.log", 600, "ABPOLL2"),
                   600, "A/B monitor TRUTH")
            time.sleep(3)
            out = con.cmd(
                "cd %s && ./bms-gen quit; sleep 2; echo Q" % GUEST_DIR,
                "QUIT3", timeout=60)
            print(out[-200:], flush=True)
            expect(trial_count(con, "ab-monitor-sup.log", "TC3"),
                   600, "A/B monitor TRIAL")

            for name, tag in (("heldout-sup.log", "CATS1"),
                              ("heldout-gen1.log", "CATG1"),
                              ("heldout-gen2.log", "CATG2"),
                              ("ab-enforce-sup.log", "CATS2"),
                              ("ab-gen.log", "CATG3"),
                              ("ab-monitor-sup.log", "CATS3"),
                              ("ab-gen2.log", "CATG4")):
                t = con.cmd("cat %s/%s" % (GUEST_DIR, name), tag,
                            timeout=300)
                save(name, body(t, tag))
            con.s.close()
        finally:
            server.terminate()
    print("RESUME DRIVER DONE", flush=True)


if __name__ == "__main__":
    main()
