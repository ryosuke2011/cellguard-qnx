#!/usr/bin/env python3
"""CellGuard real-data validation driver.

Implements verification/realdata-protocol.md (pre-registered,
committed before this run):

  phase 0  regression gate: guest-test.sh (canonical suite) on
           the rebuilt binaries; output saved for the record.
           The replay mode is additive to bms_gen and the
           supervisor is byte-identical, so the gate must pass
           exactly as before.
  phase 1  real-data campaign, exactly once: 65 replay trials
           (64 envelope trials, 8 per fault class, plus one
           full-range scope probe) against one stats-mode
           supervisor.

Guest discipline: the shared guest is used only while holding
<vm-dir>/guest.lock (atomic mkdir, removed on exit). Readiness
is probed functionally (mkdir on the guest disk), not by shell
prompt alone. TRUTH / TRIAL counts are asserted; a mismatch
aborts instead of publishing a partial log.

Raw logs land in verification/realdata-*.log; aggregation is a
separate step (tools/analyze_realdata.py).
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
PORT = 8914
GUEST_DIR = "/data/qnx-bms"
NTRIALS = 65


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
            print("guest ready", flush=True)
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


def grep_count(text, tag):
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
                         "aborting (operational failure; no results "
                         "from this phase are published)"
                         % (what, actual, wanted))
    print("count ok: %s = %d" % (what, actual), flush=True)


def deploy(con, i, remote_path, guest_name):
    dep = ""
    for attempt in range(20):
        dep = con.cmd(
            "cd %s && curl -s -o %s http://10.0.2.2:%d/%s"
            % (GUEST_DIR, guest_name, PORT, remote_path),
            "DEP%d" % i, timeout=60)
        if "rc=0" in dep:
            return
        time.sleep(5)
    raise SystemExit("deploy of %s failed: %r"
                     % (remote_path, dep[-200:]))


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

            # Deploy retries: a freshly booted guest answers the
            # shell and mounts its disk well before its network
            # can fetch (measured ~38 s vs ~16 s on this VM), so
            # a single curl attempt races guest readiness.
            deploy(con, 0, "build/bms-gen", "bms-gen")
            deploy(con, 1, "build/bms-sup", "bms-sup")
            deploy(con, 2, "guest-test.sh", "guest-test.sh")
            deploy(con, 3, "verification/realdata/pack-replay.txt",
                   "realdata.trials")
            dep = con.cmd(
                "cd %s && chmod +x bms-gen bms-sup && ls -la"
                % GUEST_DIR, "DEPCH", timeout=60)
            print(dep[-400:], flush=True)
            if "bms-sup" not in dep or "bms-gen" not in dep \
                    or "realdata.trials" not in dep:
                raise SystemExit("deploy verification failed")

            # ---- phase 0: regression gate ---------------------
            out = con.cmd("cd %s && sh guest-test.sh "
                          "> realdata-gate-run.log 2>&1; "
                          "echo GATE-DONE" % GUEST_DIR,
                          "GATE", timeout=900)
            print(out[-200:], flush=True)
            gt = con.cmd("cat %s/realdata-gate-run.log" % GUEST_DIR,
                         "CATGT", timeout=300)
            gt_body = body(gt, "CATGT")
            save("realdata-gate.log", gt_body)
            npass = gt_body.count("FORGE-RESULT: PASS")
            nfail = gt_body.count("FORGE-RESULT: FAIL")
            print("gate: %d PASS, %d FAIL" % (npass, nfail), flush=True)
            if nfail or not npass:
                raise SystemExit("regression gate failed - campaign "
                                 "not started")

            # ---- phase 1: real-data campaign (once) -----------
            out = con.cmd(
                "cd %s && rm -f realdata-sup.log realdata-gen.log && "
                "nohup ./bms-sup stats > realdata-sup.log 2>&1 & "
                "sleep 2 && echo SUP-STARTED" % GUEST_DIR,
                "SUP", timeout=60)
            print(out[-200:], flush=True)
            out = con.cmd(
                "cd %s && ./bms-gen replay realdata.trials 2 "
                "> realdata-gen.log 2>&1; echo GEN-DONE; "
                "grep -c TRUTH realdata-gen.log"
                % GUEST_DIR,
                "GEN", timeout=900)
            print(out[-200:], flush=True)
            expect(grep_count(out, "GEN"), NTRIALS, "realdata TRUTH")
            out = con.cmd(
                "cd %s && ./bms-gen quit; sleep 2; "
                "grep -c TRIAL realdata-sup.log" % GUEST_DIR,
                "QUIT", timeout=60)
            expect(grep_count(out, "QUIT"), NTRIALS, "realdata TRIAL")

            for name, tag in (("realdata-sup.log", "CATS"),
                              ("realdata-gen.log", "CATG")):
                t = con.cmd("cat %s/%s" % (GUEST_DIR, name), tag,
                            timeout=300)
                save(name, body(t, tag))
            con.s.close()
        finally:
            server.terminate()
    print("DRIVER DONE", flush=True)


if __name__ == "__main__":
    main()
