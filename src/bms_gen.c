/* bms_gen: deterministic pack sensor source with fault injection.
 * Usage:
 *   bms_gen <scenario> [ncells]   scenario: normal|overvolt|overtemp|
 *                                 freeze|mismatch|undervolt
 *                                 Sends at 20 Hz for ~6 s.
 *                                 Injection starts at sample 40 (t=2 s).
 *   bms_gen trial <seed> <ncells> [pace_ms]
 *                                 One randomized fault-injection trial:
 *                                 80 samples (default pace 20 ms =
 *                                 50 Hz), fault type is seed % 6
 *                                 (OV/UV/OT/MM/FREEZE/NONE), cell,
 *                                 timing, style (step/ramp) and
 *                                 magnitude come from a seeded PRNG.
 *                                 Prints a TRUTH line with the ground
 *                                 truth before streaming.
 *   bms_gen trial2 <seed> <ncells> [pace_ms]
 *                                 Same, plus condition axes: ambient
 *                                 temperature, one degraded cell and
 *                                 per-sample sensor noise.
 *   bms_gen trials|trials2 <seed0> <count> <ncells> [pace_ms]
 *                                 Batch form: count consecutive seeds
 *                                 from one process.
 *   bms_gen liar <seed> <ncells> [pace_ms]
 *                                 One plausible-liar trial (blind-spot
 *                                 measurement, verification/
 *                                 blindspot-protocol.md): fault is
 *                                 seed % 3 (DRIFT/STUCK/NONE). The
 *                                 target channel reports in-envelope
 *                                 values that are wrong; pack_v is
 *                                 generated from the true cell values.
 *                                 Prints TRUTH before streaming and
 *                                 LIARDEV (realized max deviation of
 *                                 the target channel) after.
 *   bms_gen liars <seed0> <count> <ncells> [pace_ms]
 *                                 Batch form of liar.
 *   bms_gen quit                  Tell a stats-mode supervisor to exit.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <time.h>
#include <sys/neutrino.h>
#include <sys/netmgr.h>
#include <sys/dispatch.h>
#include "bms.h"

static void sleep_ms(int ms) {
    struct timespec ts = { ms / 1000, (long)(ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
}

static int open_sup(void) {
    int coid = -1;
    for (int i = 0; i < 50 && coid < 0; i++) {
        coid = name_open("bms_sup", 0);
        if (coid < 0) sleep_ms(100);
    }
    return coid;
}

static void send_end(int coid) {
    bms_sample_t e; memset(&e, 0, sizeof e); e.type = BMS_MSG_END;
    MsgSend(coid, &e, sizeof e, NULL, 0);
}

/* ---------------- scripted scenarios (original behaviour) -------- */
static int run_scripted(const char *sc, int ncells) {
    int coid = open_sup();
    if (coid < 0) { fprintf(stderr, "bms_gen: supervisor not found\n"); return 1; }
    if (ncells < 1) ncells = 4;
    if (ncells > BMS_MAX_CELLS) ncells = BMS_MAX_CELLS;

    for (int n = 0; n < 120; n++) {
        bms_sample_t s; memset(&s, 0, sizeof s);
        s.type = BMS_MSG_TYPE; s.seq = n; s.inj = INJ_NONE; s.ncells = ncells;
        float base = 3.70f + 0.01f * ((n % 3) - 1);
        for (int c = 0; c < ncells; c++) s.cell[c] = base + 0.01f * c;
        s.temp[0] = 25.0f; s.temp[1] = 26.0f;
        int active = n >= 40;
        if (active && !strcmp(sc, "overvolt")) {
            s.cell[2 % ncells] = 4.40f; if (n == 40) s.inj = INJ_OV;
        } else if (active && !strcmp(sc, "undervolt")) {
            s.cell[1 % ncells] = 2.50f; if (n == 40) s.inj = INJ_UV;
        } else if (active && !strcmp(sc, "overtemp")) {
            s.temp[1] = 75.0f; if (n == 40) s.inj = INJ_OT;
        } else if (active && !strcmp(sc, "mismatch")) {
            if (n == 40) s.inj = INJ_MM;
        }
        float sum = 0;
        for (int c = 0; c < ncells; c++) sum += s.cell[c];
        s.pack_v = sum + ((active && !strcmp(sc, "mismatch")) ? 1.0f : 0.0f);
        if (MsgSend(coid, &s, sizeof s, NULL, 0) < 0) break;
        if (active && !strcmp(sc, "freeze") && n == 40) {
            /* go silent for 1 s: supervisor must fail safe */
            sleep_ms(1000);
        }
        sleep_ms(50);
    }
    send_end(coid);
    return 0;
}

/* ---------------- randomized trial -------------------------------- */
static uint32_t rng_state;
static uint32_t rnd(void) {
    uint32_t x = rng_state;
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    rng_state = x;
    return x;
}

static const char *fname(int code) {
    switch (code) {
    case INJ_OV: return "OV";
    case INJ_UV: return "UV";
    case INJ_OT: return "OT";
    case INJ_MM: return "MM";
    case INJ_FREEZE: return "FREEZE";
    case INJ_DRIFT: return "DRIFT";
    case INJ_STUCK: return "STUCK";
    default: return "NONE";
    }
}

/* One randomized trial against an already-open supervisor channel.
 * mode2 != 0 adds the condition axes: ambient temperature, one
 * degraded (sagging) cell and per-sample sensor noise, all drawn
 * from the same seeded PRNG and reported on the TRUTH line. The
 * axes are sized to stay inside the healthy envelope on their own
 * (degraded baseline >= 3.35 V > UV threshold, worst-case noisy
 * cell < OV threshold, hottest ambient < OT threshold), so a NONE
 * trial under any condition must still grade falsepos=0. */
static int run_trial_body(int seed, int ncells, int pace_ms, int mode2, int coid) {
    if (ncells < 1) ncells = 4;
    if (ncells > BMS_MAX_CELLS) ncells = BMS_MAX_CELLS;
    rng_state = (uint32_t)seed * 2654435761u + 12345u;
    if (rng_state == 0) rng_state = 1;

    static const int codes[6] = { INJ_OV, INJ_UV, INJ_OT, INJ_MM, INJ_FREEZE, INJ_NONE };
    int code = codes[seed % 6];
    int cell = (int)(rnd() % (uint32_t)ncells);
    int inj_at = 22 + (int)(rnd() % 24u);          /* 22..45 */
    int ramp = (int)(rnd() % 2u);                  /* 0 = step, 1 = ramp */
    float mag = 0, step = 0;
    int freeze_ms = 0;
    switch (code) {
    case INJ_OV:
        if (ramp) { step = 0.02f + 0.01f * (float)(rnd() % 4u); }
        else mag = 4.32f + 0.01f * (float)(rnd() % 30u);
        break;
    case INJ_UV:
        if (ramp) { step = 0.02f + 0.01f * (float)(rnd() % 4u); }
        else mag = 2.68f - 0.01f * (float)(rnd() % 30u);
        break;
    case INJ_OT:
        if (ramp) { step = 2.0f + (float)(rnd() % 4u); }
        else mag = 66.0f + (float)(rnd() % 25u);
        break;
    case INJ_MM:
        if (ramp) { step = 0.05f + 0.01f * (float)(rnd() % 8u); }
        else mag = 0.50f + 0.01f * (float)(rnd() % 100u);
        break;
    case INJ_FREEZE:
        freeze_ms = 300 + (int)(rnd() % 500u);
        break;
    default: break;
    }
    /* condition axes (mode2 only; drawn after the fault parameters
     * so mode1 streams are unchanged for the same seed) */
    float ambient = 25.0f, deg_sag = 0.0f, noise = 0.0f;
    int deg_cell = -1;
    if (mode2) {
        static const float amb[4] = { -10.0f, 0.0f, 25.0f, 40.0f };
        ambient = amb[rnd() % 4u];
        deg_cell = (int)(rnd() % (uint32_t)ncells);
        deg_sag = 0.15f + 0.05f * (float)(rnd() % 4u);
        noise = 0.01f * (float)(rnd() % 4u);
    }
    printf("TRUTH seed=%d cells=%d fault=%s cell=%d inj_at=%d style=%s "
           "ambient=%.0f deg_cell=%d deg_sag=%.2f noise=%.2f\n",
           seed, ncells, fname(code), cell, inj_at,
           code == INJ_FREEZE ? "hold" : (ramp ? "ramp" : "step"),
           ambient, deg_cell, deg_sag, noise);
    fflush(stdout);

    const int nsamples = 80;
    for (int n = 0; n < nsamples; n++) {
        bms_sample_t s; memset(&s, 0, sizeof s);
        s.type = BMS_MSG_TYPE; s.seq = n; s.inj = INJ_NONE; s.ncells = ncells;
        float base = 3.70f + 0.01f * ((n % 3) - 1);
        for (int c = 0; c < ncells; c++) {
            float v = base + 0.01f * c;
            if (c == deg_cell) v -= deg_sag;
            if (noise > 0.0f)
                v += noise * (2.0f * ((float)(rnd() % 1000u) / 999.0f) - 1.0f);
            s.cell[c] = v;
        }
        s.temp[0] = ambient; s.temp[1] = ambient + 1.0f;
        float mm_off = 0;
        if (n >= inj_at) {
            int k = n - inj_at + 1;   /* samples since injection start */
            if (n == inj_at) s.inj = code;
            switch (code) {
            case INJ_OV:
                s.cell[cell] = ramp ? (4.18f + step * k > 4.65f ? 4.65f : 4.18f + step * k) : mag;
                break;
            case INJ_UV: {
                float lo = 2.87f - (cell == deg_cell ? deg_sag : 0.0f);
                s.cell[cell] = ramp ? (lo - step * k < 2.30f ? 2.30f : lo - step * k) : mag;
                break;
            }
            case INJ_OT:
                s.temp[1] = ramp ? (52.0f + step * k > 95.0f ? 95.0f : 52.0f + step * k) : mag;
                break;
            case INJ_MM:
                mm_off = ramp ? (0.10f + step * k > 1.60f ? 1.60f : 0.10f + step * k) : mag;
                break;
            default: break;
            }
        }
        float sum = 0;
        for (int c = 0; c < ncells; c++) sum += s.cell[c];
        s.pack_v = sum + mm_off;
        if (MsgSend(coid, &s, sizeof s, NULL, 0) < 0) break;
        if (code == INJ_FREEZE && n == inj_at) sleep_ms(freeze_ms);
        sleep_ms(pace_ms);
    }
    send_end(coid);
    return 0;
}

/* ---------------- plausible-liar trial --------------------------
 * Blind-spot measurement (verification/blindspot-protocol.md).
 * One channel reports values that stay inside the OV/UV envelope
 * but are wrong; pack_v is generated from the TRUE cell values
 * (independent pack measurement path, as in the MM design), so
 * the only supervisor rule that can notice is pack plausibility,
 * and only once the deviation exceeds its 0.30 V tolerance.
 *   DRIFT: reported = true + dir * min(cap, rate * k), clamped
 *          to [2.90, 4.20] V so no value threshold can fire.
 *   STUCK: reported frozen at the last honest reading while the
 *          true value trends away by dir * excursion (full
 *          excursion 40 samples after injection, then hold).
 * The realized max |reported - true| of the target channel is
 * printed on a LIARDEV line after the stream. */
static int run_liar_body(int seed, int ncells, int pace_ms, int coid) {
    if (ncells < 1) ncells = 4;
    if (ncells > BMS_MAX_CELLS) ncells = BMS_MAX_CELLS;
    rng_state = (uint32_t)seed * 2654435761u + 12345u;
    if (rng_state == 0) rng_state = 1;

    static const int codes[3] = { INJ_DRIFT, INJ_STUCK, INJ_NONE };
    int code = codes[seed % 3];
    int cell = (int)(rnd() % (uint32_t)ncells);
    int inj_at = 22 + (int)(rnd() % 24u);          /* 22..45 */
    float rate = 0, cap = 0, excursion = 0;
    int dir = 0;
    if (code == INJ_DRIFT) {
        static const float rates[4] = { 0.002f, 0.004f, 0.008f, 0.016f };
        static const float caps[3] = { 0.20f, 0.35f, 0.50f };
        rate = rates[rnd() % 4u];
        cap = caps[rnd() % 3u];
        dir = (rnd() % 2u) ? 1 : -1;
    } else if (code == INJ_STUCK) {
        static const float exs[3] = { 0.15f, 0.30f, 0.45f };
        excursion = exs[rnd() % 3u];
        dir = (rnd() % 2u) ? 1 : -1;
    }
    printf("TRUTH seed=%d cells=%d fault=%s cell=%d inj_at=%d "
           "style=%s rate=%.4f cap=%.2f excursion=%.2f dir=%+d\n",
           seed, ncells, fname(code), cell, inj_at,
           code == INJ_DRIFT ? "drift" : (code == INJ_STUCK ? "stuck" : "none"),
           rate, cap, excursion, dir);
    fflush(stdout);

    const int nsamples = 80;
    float frozen = 0, max_dev = 0;
    for (int n = 0; n < nsamples; n++) {
        bms_sample_t s; memset(&s, 0, sizeof s);
        s.type = BMS_MSG_TYPE; s.seq = n; s.inj = INJ_NONE; s.ncells = ncells;
        float base = 3.70f + 0.01f * ((n % 3) - 1);
        float vtrue[BMS_MAX_CELLS];
        for (int c = 0; c < ncells; c++) vtrue[c] = base + 0.01f * c;
        if (code == INJ_STUCK && n >= inj_at) {
            int k = n - inj_at + 1;
            float frac = k / 40.0f; if (frac > 1.0f) frac = 1.0f;
            vtrue[cell] += dir * excursion * frac;
        }
        for (int c = 0; c < ncells; c++) s.cell[c] = vtrue[c];
        s.temp[0] = 25.0f; s.temp[1] = 26.0f;
        if (n >= inj_at) {
            if (n == inj_at) {
                s.inj = code;
                if (code == INJ_STUCK) frozen = base + 0.01f * cell;
            }
            if (code == INJ_DRIFT) {
                int k = n - inj_at + 1;
                float dev = rate * k; if (dev > cap) dev = cap;
                float rep = vtrue[cell] + dir * dev;
                if (rep > 4.20f) rep = 4.20f;
                if (rep < 2.90f) rep = 2.90f;
                s.cell[cell] = rep;
            } else if (code == INJ_STUCK) {
                s.cell[cell] = frozen;
            }
            float d = s.cell[cell] - vtrue[cell]; if (d < 0) d = -d;
            if (d > max_dev) max_dev = d;
        }
        float sum = 0;
        for (int c = 0; c < ncells; c++) sum += vtrue[c];
        s.pack_v = sum;
        if (MsgSend(coid, &s, sizeof s, NULL, 0) < 0) break;
        sleep_ms(pace_ms);
    }
    printf("LIARDEV seed=%d max_dev=%.3f\n", seed, max_dev);
    fflush(stdout);
    send_end(coid);
    return 0;
}

static int run_liar(int seed, int ncells, int pace_ms) {
    int coid = open_sup();
    if (coid < 0) { fprintf(stderr, "bms_gen: supervisor not found\n"); return 1; }
    return run_liar_body(seed, ncells, pace_ms, coid);
}

static int run_liars(int seed0, int count, int ncells, int pace_ms) {
    int coid = open_sup();
    if (coid < 0) { fprintf(stderr, "bms_gen: supervisor not found\n"); return 1; }
    for (int i = 0; i < count; i++)
        run_liar_body(seed0 + i, ncells, pace_ms, coid);
    return 0;
}

static int run_trial(int seed, int ncells, int pace_ms, int mode2) {
    int coid = open_sup();
    if (coid < 0) { fprintf(stderr, "bms_gen: supervisor not found\n"); return 1; }
    return run_trial_body(seed, ncells, pace_ms, mode2, coid);
}

/* Batch: many trials from one process (one channel, one TRUTH and
 * one END per trial) so a multi-thousand-trial run does not pay a
 * process spawn per trial. */
static int run_trials(int seed0, int count, int ncells, int pace_ms, int mode2) {
    int coid = open_sup();
    if (coid < 0) { fprintf(stderr, "bms_gen: supervisor not found\n"); return 1; }
    for (int i = 0; i < count; i++)
        run_trial_body(seed0 + i, ncells, pace_ms, mode2, coid);
    return 0;
}

int main(int argc, char **argv) {
    const char *sc = argc > 1 ? argv[1] : "normal";
    if (!strcmp(sc, "trial") || !strcmp(sc, "trial2")) {
        int seed = argc > 2 ? atoi(argv[2]) : 1;
        int ncells = argc > 3 ? atoi(argv[3]) : 4;
        int pace = argc > 4 ? atoi(argv[4]) : 20;
        return run_trial(seed, ncells, pace, !strcmp(sc, "trial2"));
    }
    if (!strcmp(sc, "trials") || !strcmp(sc, "trials2")) {
        int seed0 = argc > 2 ? atoi(argv[2]) : 1;
        int count = argc > 3 ? atoi(argv[3]) : 100;
        int ncells = argc > 4 ? atoi(argv[4]) : 4;
        int pace = argc > 5 ? atoi(argv[5]) : 20;
        return run_trials(seed0, count, ncells, pace, !strcmp(sc, "trials2"));
    }
    if (!strcmp(sc, "liar")) {
        int seed = argc > 2 ? atoi(argv[2]) : 1;
        int ncells = argc > 3 ? atoi(argv[3]) : 4;
        int pace = argc > 4 ? atoi(argv[4]) : 20;
        return run_liar(seed, ncells, pace);
    }
    if (!strcmp(sc, "liars")) {
        int seed0 = argc > 2 ? atoi(argv[2]) : 1;
        int count = argc > 3 ? atoi(argv[3]) : 30;
        int ncells = argc > 4 ? atoi(argv[4]) : 4;
        int pace = argc > 5 ? atoi(argv[5]) : 20;
        return run_liars(seed0, count, ncells, pace);
    }
    if (!strcmp(sc, "quit")) {
        int coid = open_sup();
        if (coid < 0) { fprintf(stderr, "bms_gen: supervisor not found\n"); return 1; }
        bms_sample_t q; memset(&q, 0, sizeof q); q.type = BMS_MSG_QUIT;
        MsgSend(coid, &q, sizeof q, NULL, 0);
        return 0;
    }
    int ncells = argc > 2 ? atoi(argv[2]) : 4;
    return run_scripted(sc, ncells);
}
