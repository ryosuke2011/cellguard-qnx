#!/usr/bin/env python3
"""Held-out driver, second resume: complete batch 2's remainder.

Incident record (also in RESULTS.md): the first driver's
blocking console read for batch 2 timed out at 1,500 s and the
driver exited; when the serial console disconnected, the
guest shell's foreground job - the batch-2 generator, which
(unlike the supervisor) had not been started with nohup - was
killed. Batch 2 stopped after 929 of 1,500 TRUTH lines. The
nohup'd supervisor survived and holds the grades in
heldout-sup.log.

Completion rule applied (decided from counts only, before any
per-trial result was inspected): no held-out seed is ever run
twice and no produced grade is discarded. Batch 2's graded
prefix (the first K2 trials of session 1, counted from
heldout-sup.log) stands; the remainder - seeds 30000+K2 ..
31499, which were never graded - is run once, in a fresh
supervisor session, with the generator backgrounded under
nohup and progress polled, so a console disconnect can no
longer kill it. If K2 is one less than the TRUTH count, the
last TRUTH seed was interrupted mid-stream; it produced no
TRIAL line and is part of the remainder.

Then phase 2 (A/B) runs as in the protocol, poll-based.
"""
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_heldout import (Lock, Console, wait_ready, body, save,
                         expect, VM_DIR, GUEST_DIR, PORT, OUTDIR)
from run_heldout_resume import poll_gen, trial_count


def grep_count(con, logname, pattern, tag):
    out = con.cmd("grep -c %s %s/%s" % (pattern, GUEST_DIR, logname),
                  tag, timeout=30)
    nums = [ln.strip() for ln in body(out, tag).strip().splitlines()
            if re.fullmatch(r"\d+", ln.strip())]
    if not nums:
        raise SystemExit("no count for %s in %s" % (pattern, logname))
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
            wait_ready(con)

            truth2 = grep_count(con, "heldout-gen2.log", "TRUTH", "C1")
            total_trial = grep_count(con, "heldout-sup.log", "TRIAL",
                                     "C2")
            k2 = total_trial - 1500
            print("batch2: TRUTH=%d, graded in session 1: K2=%d"
                  % (truth2, k2), flush=True)
            if not (0 <= k2 <= truth2 <= 1500):
                raise SystemExit("unexpected batch-2 state")
            start_seed = 30000 + k2
            remaining = 1500 - k2
            print("remainder: seeds %d..%d (%d trials)"
                  % (start_seed, 31499, remaining), flush=True)

            # End session 1 cleanly if its supervisor is still
            # alive (name must be free for session 2). Harmless
            # if it already exited.
            con.cmd("cd %s && ./bms-gen quit; sleep 2; echo Q"
                    % GUEST_DIR, "QUIT1", timeout=60)
            for name, tag in (("heldout-sup.log", "CATS1"),
                              ("heldout-gen1.log", "CATG1"),
                              ("heldout-gen2.log", "CATG2")):
                t = con.cmd("cat %s/%s" % (GUEST_DIR, name), tag,
                            timeout=300)
                save(name, body(t, tag))

            # ---- batch 2 remainder (fresh session, nohup) --------
            con.cmd("cd %s && rm -f heldout-sup2.log "
                    "heldout-gen3.log && "
                    "nohup ./bms-sup stats > heldout-sup2.log 2>&1 & "
                    "sleep 2 && echo SUP-STARTED" % GUEST_DIR,
                    "SUPR", timeout=60)
            con.cmd("cd %s && nohup ./bms-gen trials2 %d %d 16 2 "
                    "> heldout-gen3.log 2>&1 & echo GEN-STARTED"
                    % (GUEST_DIR, start_seed, remaining),
                    "GENL", timeout=60)
            expect(poll_gen(con, "heldout-gen3.log", remaining,
                            "POLLR", timeout=2400),
                   remaining, "remainder TRUTH")
            time.sleep(5)
            con.cmd("cd %s && ./bms-gen quit; sleep 2; echo Q"
                    % GUEST_DIR, "QUITR", timeout=60)
            expect(trial_count(con, "heldout-sup2.log", "TCR"),
                   remaining, "remainder TRIAL")

            # ---- phase 2: A/B (poll-based, as in resume) ---------
            con.cmd("cd %s && rm -f ab-enforce-sup.log ab-gen.log && "
                    "nohup ./bms-sup stats > ab-enforce-sup.log 2>&1 & "
                    "sleep 2 && echo SUP-STARTED" % GUEST_DIR,
                    "SUP2", timeout=60)
            con.cmd("cd %s && nohup ./bms-gen trials 40000 600 8 2 "
                    "> ab-gen.log 2>&1 & echo ABGEN-STARTED"
                    % GUEST_DIR, "ABGENL", timeout=60)
            expect(poll_gen(con, "ab-gen.log", 600, "ABPOLL"),
                   600, "A/B TRUTH")
            time.sleep(3)
            con.cmd("cd %s && ./bms-gen quit; sleep 2; echo Q"
                    % GUEST_DIR, "QUIT2", timeout=60)
            expect(trial_count(con, "ab-enforce-sup.log", "TC2"),
                   600, "A/B enforce TRIAL")

            con.cmd("cd %s && rm -f ab-monitor-sup.log "
                    "ab-gen2.log && "
                    "nohup ./bms-sup stats monitor "
                    "> ab-monitor-sup.log 2>&1 & sleep 2 && "
                    "echo SUP-STARTED" % GUEST_DIR, "SUP3", timeout=60)
            con.cmd("cd %s && nohup ./bms-gen trials 40000 600 8 2 "
                    "> ab-gen2.log 2>&1 & echo ABGEN2-STARTED"
                    % GUEST_DIR, "ABGEN2L", timeout=60)
            expect(poll_gen(con, "ab-gen2.log", 600, "ABPOLL2"),
                   600, "A/B monitor TRUTH")
            time.sleep(3)
            con.cmd("cd %s && ./bms-gen quit; sleep 2; echo Q"
                    % GUEST_DIR, "QUIT3", timeout=60)
            expect(trial_count(con, "ab-monitor-sup.log", "TC3"),
                   600, "A/B monitor TRIAL")

            for name, tag in (("heldout-sup2.log", "CATS4"),
                              ("heldout-gen3.log", "CATG5"),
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
    print("RESUME2 DRIVER DONE", flush=True)


if __name__ == "__main__":
    main()
