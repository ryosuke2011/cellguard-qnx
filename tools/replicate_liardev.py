#!/usr/bin/env python3
"""Replicate the liar generator's deviation arithmetic on the
host (double precision) and compare against the guest LIARDEV
lines in verification/blindspot-gen.log.

Purpose: the printed LIARDEV values carry 3 decimals, which
cannot resolve which side of the supervisor's 0.30 V pack
tolerance the boundary trials (printed 0.300) actually fell
on. The generator is deterministic (xorshift32, seeded), so
the realized max deviation of every trial can be recomputed
exactly. This script asserts the replication matches every
printed LIARDEV to print precision, then prints the
full-precision values for the boundary trials.
"""
import os
import re
import struct

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VDIR = os.path.join(PROJECT, "verification")
M32 = 0xFFFFFFFF


def f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


class Rng:
    def __init__(self, seed):
        self.x = ((seed * 2654435761) + 12345) & M32
        if self.x == 0:
            self.x = 1

    def rnd(self):
        x = self.x
        x ^= (x << 13) & M32
        x ^= x >> 17
        x ^= (x << 5) & M32
        self.x = x & M32
        return self.x


def liar_max_dev(seed, ncells=8):
    rng = Rng(seed)
    code = (6, 7, 0)[seed % 3]  # INJ_DRIFT, INJ_STUCK, INJ_NONE
    cell = rng.rnd() % ncells
    inj_at = 22 + rng.rnd() % 24
    rate = cap = excursion = 0.0
    direction = 0
    if code == 6:
        rate = (0.002, 0.004, 0.008, 0.016)[rng.rnd() % 4]
        cap = (0.20, 0.35, 0.50)[rng.rnd() % 3]
        direction = 1 if rng.rnd() % 2 else -1
    elif code == 7:
        excursion = (0.15, 0.30, 0.45)[rng.rnd() % 3]
        direction = 1 if rng.rnd() % 2 else -1
    frozen = 0.0
    max_dev = 0.0
    for n in range(80):
        base = f32(3.70 + 0.01 * ((n % 3) - 1))
        vtrue = f32(base + 0.01 * cell)
        if code == 7 and n >= inj_at:
            k = n - inj_at + 1
            frac = min(1.0, k / 40.0)
            vtrue = f32(vtrue + f32(direction * excursion * frac))
        rep = vtrue
        if n >= inj_at:
            if n == inj_at and code == 7:
                frozen = f32(base + 0.01 * cell)
            if code == 6:
                dev = rate * (n - inj_at + 1)
                if dev > cap:
                    dev = cap
                rep = f32(vtrue + direction * dev)
                rep = min(rep, 4.20) if rep > 4.20 else rep
                rep = max(rep, 2.90) if rep < 2.90 else rep
            elif code == 7:
                rep = frozen
            max_dev = max(max_dev, abs(rep - vtrue))
    return max_dev


def main():
    gen = open(os.path.join(VDIR, "blindspot-gen.log")).read()
    printed = {int(m.group(1)): float(m.group(2)) for m in
               re.finditer(r"LIARDEV seed=(\d+) max_dev=([\d.]+)", gen)}
    assert len(printed) == 90
    worst = 0.0
    for seed, pv in sorted(printed.items()):
        rv = liar_max_dev(seed)
        worst = max(worst, abs(rv - pv))
        assert abs(rv - pv) < 0.0006, \
            "replication mismatch seed %d: printed %.3f vs %.6f" \
            % (seed, pv, rv)
    print("replication matches all 90 LIARDEV lines "
          "(max |diff| %.6f, within print rounding)" % worst)
    print("boundary trials (printed max_dev within 0.005 of 0.300):")
    for seed, pv in sorted(printed.items()):
        if abs(pv - 0.300) <= 0.005:
            rv = liar_max_dev(seed)
            side = ("AT the boundary (|exact - 0.30| < 1e-6; the "
                    "guest outcome is decided by float32 summation "
                    "rounding in the supervisor)"
                    if abs(rv - 0.30) < 1e-6 else
                    ("above" if rv > 0.30 else "below"))
            print("  seed %d: printed %.3f, exact %.9f -> %s"
                  % (seed, pv, rv, side))


if __name__ == "__main__":
    main()
