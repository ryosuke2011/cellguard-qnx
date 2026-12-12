#!/usr/bin/env python3
"""CellGuard held-out evaluation + monitor/enforce A/B driver.

Implements verification/heldout-protocol.md (pre-registered,
committed before this run):

  phase 0  regression gate: guest-test.sh (canonical suite) on
           the frozen binaries; output saved for the record.
  phase 1  held-out evaluation, exactly once, enforce mode:
           1,500 classic trials (seeds 20000-21499, 8 cells) and
           1,500 condition-axis trials (seeds 30000-31499,
           16 cells), one stats-mode supervisor, 2 ms pace.
  phase 2  A/B: 600 classic trials (seeds 40000-40599, 8 cells)
           against the enforce supervisor, then the identical
           stream against the monitor supervisor.

Guest discipline: the shared guest is used only while holding
<vm-dir>/guest.lock (atomic mkdir, removed on exit). The guest
may have been stopped by another line; if the serial socket is
absent this driver starts QEMU and then waits for a *functional*
readiness probe (mkdir on the guest disk succeeds), not just a
shell prompt - a freshly booted guest answers '#' from its
boot shell before the disk is mounted, and commands sent then
fail. Every phase's TRUTH/TRIAL counts are asserted; a mismatch
aborts the driver instead of silently producing a partial log.

Raw logs land in verification/heldout-*.log and
verification/ab-*.log; aggregation is a separate step
(tools/analyze_heldout.py).
"""
import os
import re
import subprocess
import sys
import time
import socket

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTDIR = os.path.join(PROJECT, "verification")
VM_DIR = os.path.expanduser("~/workspace/hackathon-relate/qnx-env/vm")
SERIAL_SOCK = "/tmp/qnx-serial.sock"
PORT = 8912
GUEST_DIR = "/data/qnx-bms"


class Lock:
    def __init__(self, vm_dir):
        self.path = os.path.join(vm_dir, "guest.lock")

    def __enter__(self):
        try:
            os.mkdir(self.path)
        except FileExistsError:
            raise SystemExit("guest.lock held (%s); another line is "
                             "using the guest" % self.path)
        return self

    def __exit__(self, *exc):
        os.rmdir(self.path)
        return False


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
                raise TimeoutError("waiting for %r; tail: %r"
                                   % (needle, self.buf[-300:]))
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
        line = 'echo "PG-BEGIN-""%s"; %s; echo "PG-END-""%s" rc=$?\n' \
               % (tag, command, tag)
        self.s.sendall(line.encode())
        text = self.read_until("PG-END-%s" % tag, timeout)
        try:
            text += self.read_until("\n", 5)
        except TimeoutError:
            pass
        return text


def ensure_guest():
    """Start the QEMU guest if the serial socket is absent. The
    guest is left running on exit (shared infrastructure)."""
    if os.path.exists(SERIAL_SOCK):
        return
    print("serial socket absent; starting QEMU guest", flush=True)
    subprocess.Popen(
        ["qemu-system-x86_64", "-m", "1G", "-smp", "2", "-cpu", "max",
         "-kernel", "output/ifs.bin",
         "-drive", "file=output/disk-qemu.vmdk,if=ide,id=drv0",
         "-netdev", "user,id=net0,hostfwd=tcp::2222-:22",
         "-device", "virtio-net-pci,netdev=net0",
         "-object", "rng-random,filename=/dev/urandom,id=rng0",
         "-device", "virtio-rng-pci,rng=rng0",
         "-display", "none",
         "-serial", "unix:%s,server,nowait" % SERIAL_SOCK,
         "-monitor", "none", "-daemonize"],
        cwd=VM_DIR, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    for _ in range(60):
        if os.path.exists(SERIAL_SOCK):
            return
        time.sleep(1)
    raise SystemExit("QEMU serial socket did not appear")


def wait_ready(con, timeout=300):
    """Wait until the guest is functionally up: a shell prompt
    alone is not enough (the boot shell answers before the disk
    is mounted), so probe with mkdir on the guest work dir."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            con.s.sendall(b"\n")
            con.read_until("#", 10)
        except Exception:
            time.sleep(3)
            continue
        try:
            out = con.cmd("mkdir -p %s && echo CG-READY" % GUEST_DIR,
                          "RDY", timeout=30)
        except Exception:
            time.sleep(3)
            continue
        if "CG-READY" in out and "rc=0" in out:
            df = con.cmd("df -h %s" % GUEST_DIR, "DF", timeout=30)
            print("guest ready; df:\n%s" % df[-300:], flush=True)
            return
        time.sleep(5)
    raise SystemExit("guest did not become ready in %ds" % timeout)


def body(text, tag):
    t = text.split("PG-BEGIN-%s" % tag, 1)[1]
    t = t.split("PG-END-%s" % tag, 1)[0]
    return t.replace("\r\n", "\n").replace("\r", "\n")


def save(name, text):
    with open(os.path.join(OUTDIR, name), "w") as f:
        f.write(text)
    print("saved verification/%s (%d bytes)" % (name, len(text)),
          flush=True)


def grep_count(text, tag, pattern):
    """Extract the integer printed by `grep -c <pattern>` in the
    command tagged `tag` (the line right before PG-END)."""
    t = body(text, tag)
    lines = [ln.strip() for ln in t.strip().splitlines() if ln.strip()]
    nums = [ln for ln in lines if re.fullmatch(r"\d+", ln)]
    if not nums:
        raise SystemExit("no grep count in %s output: %r"
                         % (tag, t[-200:]))
    return int(nums[-1])


def expect(actual, wanted, what):
    if actual != wanted:
        raise SystemExit("COUNT MISMATCH %s: got %d, want %d - "
                         "aborting (see protocol: operational "
                         "failure, no results produced by this "
                         "phase are published)" % (what, actual, wanted))
    print("count ok: %s = %d" % (what, actual), flush=True)


def main():
    with Lock(VM_DIR):
        server = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(PORT),
             "--bind", "0.0.0.0"], cwd=PROJECT,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(1)
            ensure_guest()
            con = Console()
            wait_ready(con)

            # ---- deploy (short commands; long lines garble) ----
            for i, fn in enumerate(("build/bms-gen", "build/bms-sup",
                                    "guest-test.sh")):
                dep = con.cmd(
                    "cd %s && curl -s -O http://10.0.2.2:%d/%s"
                    % (GUEST_DIR, PORT, fn), "DEP%d" % i, timeout=60)
                if "rc=0" not in dep:
                    raise SystemExit("deploy of %s failed: %r"
                                     % (fn, dep[-200:]))
            dep = con.cmd(
                "cd %s && chmod +x bms-gen bms-sup && ls -la"
                % GUEST_DIR, "DEPCH", timeout=60)
            print(dep[-400:], flush=True)
            if "bms-sup" not in dep or "bms-gen" not in dep:
                raise SystemExit("deploy verification failed")

            # ---- phase 0: regression gate -------------------------
            out = con.cmd("cd %s && sh guest-test.sh "
                          "> guest-test-run.log 2>&1; "
                          "grep -c 'FORGE-RESULT: PASS' guest-test-run.log; "
                          "grep -c 'FORGE-RESULT: FAIL' guest-test-run.log; "
                          "echo GATE-DONE" % GUEST_DIR,
                          "GATE", timeout=900)
            print(out[-300:], flush=True)
            gt = con.cmd("cat %s/guest-test-run.log" % GUEST_DIR,
                         "CATGT", timeout=300)
            gt_body = body(gt, "CATGT")
            save("guest-test-2026-12-13.log", gt_body)
            npass = gt_body.count("FORGE-RESULT: PASS")
            nfail = gt_body.count("FORGE-RESULT: FAIL")
            print("gate: %d PASS, %d FAIL" % (npass, nfail), flush=True)
            if nfail or not npass:
                raise SystemExit("regression gate failed - evaluation "
                                 "not started")

            # ---- phase 1: held-out evaluation (once) --------------
            out = con.cmd(
                "cd %s && rm -f heldout-sup.log "
                "heldout-gen1.log heldout-gen2.log && "
                "nohup ./bms-sup stats > heldout-sup.log 2>&1 & sleep 2 && "
                "echo SUP-STARTED" % GUEST_DIR, "SUP1", timeout=60)
            print(out[-200:], flush=True)
            out = con.cmd(
                "cd %s && ./bms-gen trials 20000 1500 8 2 "
                "> heldout-gen1.log 2>&1; echo GEN1-DONE; "
                "grep -c TRUTH heldout-gen1.log" % GUEST_DIR,
                "GEN1", timeout=1500)
            expect(grep_count(out, "GEN1", "TRUTH"), 1500,
                   "heldout classic TRUTH")
            out = con.cmd(
                "cd %s && ./bms-gen trials2 30000 1500 16 2 "
                "> heldout-gen2.log 2>&1; echo GEN2-DONE; "
                "grep -c TRUTH heldout-gen2.log" % GUEST_DIR,
                "GEN2", timeout=1500)
            expect(grep_count(out, "GEN2", "TRUTH"), 1500,
                   "heldout condition TRUTH")
            out = con.cmd(
                "cd %s && ./bms-gen quit; sleep 2; "
                "grep -c TRIAL heldout-sup.log" % GUEST_DIR,
                "QUIT1", timeout=60)
            expect(grep_count(out, "QUIT1", "TRIAL"), 3000,
                   "heldout TRIAL")

            # ---- phase 2: A/B -------------------------------------
            out = con.cmd(
                "cd %s && rm -f ab-enforce-sup.log ab-gen.log && "
                "nohup ./bms-sup stats > ab-enforce-sup.log 2>&1 & "
                "sleep 2 && echo SUP-STARTED" % GUEST_DIR,
                "SUP2", timeout=60)
            print(out[-200:], flush=True)
            out = con.cmd(
                "cd %s && ./bms-gen trials 40000 600 8 2 "
                "> ab-gen.log 2>&1; echo ABGEN-DONE; "
                "grep -c TRUTH ab-gen.log" % GUEST_DIR,
                "ABGEN", timeout=900)
            expect(grep_count(out, "ABGEN", "TRUTH"), 600, "A/B TRUTH")
            out = con.cmd(
                "cd %s && ./bms-gen quit; sleep 2; "
                "grep -c TRIAL ab-enforce-sup.log" % GUEST_DIR,
                "QUIT2", timeout=60)
            expect(grep_count(out, "QUIT2", "TRIAL"), 600,
                   "A/B enforce TRIAL")
            out = con.cmd(
                "cd %s && rm -f ab-monitor-sup.log "
                "ab-gen2.log && "
                "nohup ./bms-sup stats monitor > ab-monitor-sup.log 2>&1 & "
                "sleep 2 && echo SUP-STARTED" % GUEST_DIR,
                "SUP3", timeout=60)
            print(out[-200:], flush=True)
            out = con.cmd(
                "cd %s && ./bms-gen trials 40000 600 8 2 "
                "> ab-gen2.log 2>&1; echo ABGEN2-DONE; "
                "grep -c TRUTH ab-gen2.log" % GUEST_DIR,
                "ABGEN2", timeout=900)
            expect(grep_count(out, "ABGEN2", "TRUTH"), 600,
                   "A/B monitor TRUTH")
            out = con.cmd(
                "cd %s && ./bms-gen quit; sleep 2; "
                "grep -c TRIAL ab-monitor-sup.log" % GUEST_DIR,
                "QUIT3", timeout=60)
            expect(grep_count(out, "QUIT3", "TRIAL"), 600,
                   "A/B monitor TRIAL")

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
    print("DRIVER DONE", flush=True)


if __name__ == "__main__":
    main()
