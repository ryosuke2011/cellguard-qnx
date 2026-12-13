/* bms_sup: BMS safety supervisor. See DESIGN.md for the rules.
 *
 * Usage: bms_sup [stats] [monitor]
 *   Default: one scripted run; exits on the generator's END message.
 *   stats:   stays alive across many generator trials. Each END
 *            closes a trial: the supervisor prints a TRIAL line that
 *            grades the trial against the generator's own injection
 *            marker (the ground truth), then resets per-trial state.
 *            A QUIT message ends the run. FINAL prints cumulative
 *            counters in both modes.
 *   monitor: A/B variant for the enforce/monitor comparison. The
 *            rules are evaluated and graded exactly as in enforce
 *            mode, but a fault never opens the contactor. The TRIAL
 *            line additionally reports, for both modes: opened
 *            (did the contactor open during the trial), exposed
 *            (out-of-envelope samples delivered while the
 *            contactor was CLOSED) and sens_exposed_ms (sensor
 *            silence borne by a closed contactor: the gap at
 *            opening in enforce mode, the full silence in monitor
 *            mode). Enforce-mode detection behaviour is unchanged;
 *            the added fields are appended at the end of the TRIAL
 *            line so existing log parsers keep working. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <time.h>
#include <sys/neutrino.h>
#include <sys/dispatch.h>
#include "bms.h"

static double now_s(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

int main(int argc, char **argv) {
    int stats_mode = 0, monitor_mode = 0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "stats")) stats_mode = 1;
        if (!strcmp(argv[i], "monitor")) monitor_mode = 1;
    }
    name_attach_t *na = name_attach(NULL, "bms_sup", 0);
    if (!na) { perror("name_attach"); return 1; }

    /* per-trial (or whole-run) counters */
    int samples = 0, f_ov = 0, f_uv = 0, f_ot = 0, f_mm = 0, f_sens = 0;
    int in_ov = 0, in_uv = 0, in_ot = 0, in_mm = 0, in_sens = 0;
    long inj_idx = -1; int inj_code = 0; long det_lat = -1;
    long sens_lat_ms = 0; int last_ncells = 0;
    /* A/B exposure metrics (per trial; see header comment) */
    long bad_exposed = 0; int opened = 0; long sens_exposed_ms = 0;
    /* state that lives across samples */
    int contactor_closed = 0, clean_streak = 0;
    double last_rx = 0;
    /* cumulative counters for the FINAL line */
    int c_samples = 0, c_ov = 0, c_uv = 0, c_ot = 0, c_mm = 0, c_sens = 0;
    int transitions = 0, trials = 0;
    double t_end = now_s() + (stats_mode ? 3600.0 : 9.0);

    while (now_s() < t_end) {
        uint64_t to = 100ull * 1000 * 1000; /* 100 ms receive timeout */
        TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE, NULL, &to, NULL);
        bms_sample_t s;
        int rcvid = MsgReceive(na->chid, &s, sizeof s, NULL);
        if (rcvid == -1) {
            if (errno == ETIMEDOUT && samples > 0 && !in_sens) {
                double gap = now_s() - last_rx;
                if (gap > 0.250) {
                    in_sens = 1; f_sens++; c_sens++;
                    sens_lat_ms = (long)(gap * 1000);
                    if (monitor_mode) {
                        printf("bms-sup: FAULT_SENS gap=%ldms -> detected (monitor mode: contactor stays CLOSED)\n", sens_lat_ms);
                    } else {
                        printf("bms-sup: FAULT_SENS gap=%ldms -> contactor OPEN (fail-safe)\n", sens_lat_ms);
                        if (contactor_closed) { contactor_closed = 0; transitions++; opened = 1; }
                        sens_exposed_ms = sens_lat_ms;
                    }
                    clean_streak = 0;
                }
            }
            continue;
        }
        if (rcvid == 0) continue; /* a pulse, not a sample */
        MsgReply(rcvid, 0, NULL, 0);
        if (s.type == BMS_MSG_QUIT) break;
        if (s.type == BMS_MSG_END) {
            if (!stats_mode) break;
            trials++;
            int detected = 0;
            switch (inj_code) {
            case INJ_OV: detected = f_ov > 0; break;
            case INJ_UV: detected = f_uv > 0; break;
            case INJ_OT: detected = f_ot > 0; break;
            case INJ_MM: detected = f_mm > 0; break;
            case INJ_FREEZE: detected = f_sens > 0; break;
            /* Blind-spot measurement grading (codes 6/7 only;
             * the five detection rules and thresholds are
             * unchanged - see verification/blindspot-protocol.md).
             * A plausible liar can only be noticed by the pack
             * cross-check, so for DRIFT detection is FAULT_MM;
             * for STUCK any rule firing is the supervisor
             * noticing, so any firing is detection, never a
             * false positive. */
            case INJ_DRIFT: detected = f_mm > 0; break;
            case INJ_STUCK: detected = (f_ov > 0 || f_uv > 0 || f_ot > 0 ||
                                        f_mm > 0 || f_sens > 0); break;
            default: detected = 0; break;
            }
            int falsepos = 0;
            if (inj_code != INJ_OV && f_ov > 0) falsepos = 1;
            if (inj_code != INJ_UV && f_uv > 0) falsepos = 1;
            if (inj_code != INJ_OT && f_ot > 0) falsepos = 1;
            if (inj_code != INJ_MM && inj_code != INJ_DRIFT && f_mm > 0) falsepos = 1;
            if (inj_code != INJ_FREEZE && f_sens > 0) falsepos = 1;
            if (inj_code == INJ_STUCK && detected) falsepos = 0;
            printf("TRIAL cells=%d inj=%d detected=%d falsepos=%d "
                   "faults_ov=%d faults_uv=%d faults_ot=%d faults_mm=%d "
                   "faults_sens=%d det_lat_samples=%ld sens_lat_ms=%ld samples=%d "
                   "opened=%d exposed=%ld sens_exposed_ms=%ld monitor=%d\n",
                   last_ncells, inj_code, detected, falsepos,
                   f_ov, f_uv, f_ot, f_mm, f_sens, det_lat, sens_lat_ms, samples,
                   opened, bad_exposed, sens_exposed_ms, monitor_mode);
            fflush(stdout);
            samples = 0; f_ov = f_uv = f_ot = f_mm = f_sens = 0;
            in_ov = in_uv = in_ot = in_mm = in_sens = 0;
            inj_idx = -1; inj_code = 0; det_lat = -1; sens_lat_ms = 0;
            bad_exposed = 0; opened = 0; sens_exposed_ms = 0;
            contactor_closed = 0; clean_streak = 0; last_rx = 0;
            continue;
        }
        if (s.type != BMS_MSG_TYPE) continue;

        int nc = s.ncells;
        if (nc < 1) nc = 4;
        if (nc > BMS_MAX_CELLS) nc = BMS_MAX_CELLS;
        last_ncells = nc;
        samples++; c_samples++;
        { double rx_now = now_s();
          if (in_sens && monitor_mode && sens_exposed_ms == 0)
              sens_exposed_ms = (long)((rx_now - last_rx) * 1000);
          last_rx = rx_now; }
        if (in_sens) { in_sens = 0; printf("bms-sup: sensor recovered at sample %d\n", samples); }
        if (s.inj != INJ_NONE) { inj_idx = samples; inj_code = s.inj; }

        int ov = 0, uv = 0, ot = 0, mm = 0;
        float sum = 0;
        for (int c = 0; c < nc; c++) {
            sum += s.cell[c];
            if (s.cell[c] > 4.25f) ov = 1;
            if (s.cell[c] < 2.80f) uv = 1;
        }
        if (s.temp[0] > 60.0f || s.temp[1] > 60.0f) ot = 1;
        float d = sum - s.pack_v; if (d < 0) d = -d;
        if (d > 0.30f) mm = 1;

        int codes[4] = { INJ_OV, INJ_UV, INJ_OT, INJ_MM };
        int nows[4] = { ov, uv, ot, mm };
        int *ins[4] = { &in_ov, &in_uv, &in_ot, &in_mm };
        int *counts[4] = { &f_ov, &f_uv, &f_ot, &f_mm };
        int *ccounts[4] = { &c_ov, &c_uv, &c_ot, &c_mm };
        const char *names[4] = { "FAULT_OV", "FAULT_UV", "FAULT_OT", "FAULT_MM" };
        int was_closed = contactor_closed;
        int any = 0;
        for (int i = 0; i < 4; i++) {
            if (nows[i] && !*ins[i]) {
                *ins[i] = 1; (*counts[i])++; (*ccounts[i])++;
                if (monitor_mode)
                    printf("bms-sup: %s at sample %d -> detected (monitor mode: contactor stays CLOSED)\n", names[i], samples);
                else
                    printf("bms-sup: %s at sample %d -> contactor OPEN\n", names[i], samples);
                if ((inj_code == codes[i] ||
                     (inj_code == INJ_DRIFT && codes[i] == INJ_MM)) &&
                    inj_idx >= 0 && det_lat < 0)
                    det_lat = samples - inj_idx;
                if (!monitor_mode && contactor_closed) { contactor_closed = 0; transitions++; opened = 1; }
            } else if (!nows[i]) {
                *ins[i] = 0;
            }
            if (nows[i]) any = 1;
        }
        if (any && was_closed) bad_exposed++;
        if (any || in_sens) { clean_streak = 0; }
        else {
            clean_streak++;
            if (!contactor_closed && clean_streak >= 20) {
                contactor_closed = 1; transitions++;
                printf("bms-sup: contactor CLOSED at sample %d (20 clean samples)\n", samples);
            }
        }
    }
    if (stats_mode) printf("bms-sup: STATS-DONE trials=%d\n", trials);
    printf("bms-sup: FINAL samples=%d faults_ov=%d faults_uv=%d faults_ot=%d "
           "faults_mm=%d faults_sens=%d contactor=%s transitions=%d "
           "det_lat_samples=%ld sens_lat_ms=%ld\n",
           c_samples, c_ov, c_uv, c_ot, c_mm, c_sens,
           contactor_closed ? "CLOSED" : "OPEN", transitions, det_lat, sens_lat_ms);
    return 0;
}
