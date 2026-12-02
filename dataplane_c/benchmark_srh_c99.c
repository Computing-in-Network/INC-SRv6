/*
 * Native C99 Fixed-Point (Q16.16) Data-Plane Microbenchmark for INC-SRv6.
 *
 * Benchmarks the exact Four-Stage SRH + SL pointer processing pipeline
 * (identical integer logic to srh_inc_xdp.bpf.c, zero Python interpreter overhead)
 * across 7 repeats x 500,000 packet operations for:
 *   1. ack_suffix_and_pointer_128b   (Stages 1 + 3, 128-bit SIDs)
 *   2. four_stage_forward_128b       (Stages 1 - 3, 128-bit SIDs)
 *   3. four_stage_forward_csid32b    (Stages 1 - 3, RFC 9800 32-bit C-SID)
 *   4. four_stage_link_down_128b     (Stages 1 - 4 snapshot rollback + failover)
 *
 * Build & run:
 *   gcc -O3 -Wall -Wextra dataplane_c/benchmark_srh_c99.c -o dataplane_c/benchmark_srh_c99
 */

#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define H_MAX 16
#define MAX_SLOTS 17
#define MAX_NB 16
#define MAX_DESTS 256

#define Q16_ONE 65536U
#define Q16_THETA 33423U
#define Q16_THETA_FLOOR 34079U
#define Q16_ALPHA0 55706U

#define MODE_EXPLORE 1
#define MODE_ACK     2
#define MODE_DATA    3

struct in6_sid {
    uint8_t b[16];
};

struct pkt_128 {
    struct in6_sid ip6_src;
    struct in6_sid ip6_da;
    uint8_t hop_limit;
    uint8_t srh_type;
    uint8_t segments_left;
    uint8_t last_entry;
    uint8_t flags;
    uint8_t split_budget;
    uint16_t tag_gen;
    struct in6_sid segs[MAX_SLOTS];
};

struct pkt_csid32 {
    uint32_t locator_block;
    uint32_t active_usid;
    uint8_t hop_limit;
    uint8_t segments_left;
    uint8_t last_entry;
    uint8_t flags;
    uint8_t split_budget;
    uint16_t tag_gen;
    uint32_t usids[MAX_SLOTS];
};

struct dest_row {
    uint32_t w_q16[MAX_NB];
    uint8_t  hop_dist[MAX_NB];
    uint64_t last_ns;
    uint32_t seen_gen;
    uint8_t  in_repair;
};

struct router_ctx {
    uint16_t self_id;
    uint16_t num_nb;
    uint16_t nb_ids[MAX_NB];
    uint8_t  nb_alive[MAX_NB];
    uint32_t probe_cnt[MAX_DESTS][MAX_NB];
    uint64_t fast_failovers;
    uint64_t clone_ops;
    struct dest_row rows[MAX_DESTS];
};

static inline uint16_t get_sid_id(const struct in6_sid *s) {
    return ((uint16_t)s->b[14] << 8) | s->b[15];
}

static inline void set_sid_id(struct in6_sid *s, uint16_t id) {
    memset(s->b, 0, 14);
    s->b[0] = 0x20;
    s->b[1] = 0x01;
    s->b[2] = 0x0d;
    s->b[3] = 0xb8;
    s->b[14] = (uint8_t)(id >> 8);
    s->b[15] = (uint8_t)(id & 0xFF);
}

static inline uint32_t decay_q16(uint64_t elapsed_ns) {
    const uint64_t tau_ns = 8000000000ULL;
    if (elapsed_ns == 0)
        return Q16_ONE;
    if (elapsed_ns >= 32000000000ULL)
        return 1200U;
    uint64_t num = (2ULL * tau_ns > elapsed_ns) ? (2ULL * tau_ns - elapsed_ns) : 0ULL;
    uint64_t den = 2ULL * tau_ns + elapsed_ns;
    return (uint32_t)((num * Q16_ONE) / den);
}

static void init_router(struct router_ctx *r, uint16_t self_id, uint16_t num_nb) {
    memset(r, 0, sizeof(*r));
    r->self_id = self_id;
    r->num_nb = num_nb;
    for (uint16_t j = 0; j < num_nb; j++) {
        r->nb_ids[j] = (uint16_t)(10 + j);
        r->nb_alive[j] = 1;
    }
    uint32_t uni = Q16_ONE / num_nb;
    for (int d = 0; d < MAX_DESTS; d++) {
        for (uint16_t j = 0; j < num_nb; j++) {
            r->rows[d].w_q16[j] = uni;
            r->rows[d].hop_dist[j] = 16;
        }
    }
}

/* Full 4-stage pipeline for 128-bit SRH */
int __attribute__((noinline)) process_pkt_128(struct router_ctx *r, struct pkt_128 *p, uint64_t now_ns, struct pkt_128 *clone_out, int *cloned) {
    *cloned = 0;
    uint8_t sl = p->segments_left;
    uint8_t le = p->last_entry;
    if (p->srh_type != 4 || le >= MAX_SLOTS || sl > le)
        return -1;
    if (get_sid_id(&p->segs[sl]) != r->self_id)
        return -1;

    /* Stage 1: Ingress Suffix Learning */
    if (sl < le) {
        uint16_t up_id = get_sid_id(&p->segs[sl + 1]);
        int up_idx = -1;
        for (int j = 0; j < r->num_nb; j++) {
            if (r->nb_ids[j] == up_id) {
                up_idx = j;
                break;
            }
        }
        if (up_idx >= 0) {
            uint32_t uni = Q16_ONE / r->num_nb;
            for (uint8_t m = sl + 1; m <= le; m++) {
                uint16_t td = get_sid_id(&p->segs[m]) & (MAX_DESTS - 1);
                uint8_t h = m - sl;
                struct dest_row *row = &r->rows[td];
                uint32_t dec = decay_q16(now_ns > row->last_ns ? (now_ns - row->last_ns) : 0);
                uint32_t alpha = Q16_THETA_FLOOR + (Q16_ALPHA0 - Q16_THETA_FLOOR) / h;
                if (alpha > Q16_ALPHA0)
                    alpha = Q16_ALPHA0;
                for (int j = 0; j < r->num_nb; j++) {
                    uint32_t aged = uni + (uint32_t)(((int64_t)row->w_q16[j] - (int64_t)uni) * dec >> 16);
                    uint32_t nw = (uint32_t)(((uint64_t)(Q16_ONE - alpha) * aged) >> 16);
                    if (j == up_idx)
                        nw += alpha;
                    row->w_q16[j] = nw;
                }
                row->hop_dist[up_idx] = h;
                row->last_ns = now_ns;
                if (row->w_q16[up_idx] > Q16_THETA)
                    row->in_repair = 0;
            }
        }
    }

    if (sl == 0)
        return 0;

    if (p->flags == MODE_ACK) {
        if (p->hop_limit == 0)
            return -1;
        p->segments_left = sl - 1;
        p->ip6_da = p->segs[p->segments_left];
        p->hop_limit--;
        return (int)r->nb_ids[0];
    }

    /* Stage 2: Candidate Filtering & Confidence Gate */
    uint16_t d = get_sid_id(&p->segs[0]) & (MAX_DESTS - 1);
    struct dest_row *drow = &r->rows[d];
    uint32_t vis_mask = 0;
    for (uint8_t k = sl; k <= le; k++) {
        uint16_t vid = get_sid_id(&p->segs[k]);
        for (int j = 0; j < r->num_nb; j++) {
            if (r->nb_ids[j] == vid)
                vis_mask |= (1U << j);
        }
    }

    int best_j = -1, second_j = -1;
    uint32_t best_w = 0, second_w = 0;
    for (int j = 0; j < r->num_nb; j++) {
        if (!(vis_mask & (1U << j))) {
            uint32_t w = drow->w_q16[j];
            if (best_j < 0 || w > best_w) {
                second_j = best_j;
                second_w = best_w;
                best_j = j;
                best_w = w;
            } else if (second_j < 0 || w > second_w) {
                second_j = j;
                second_w = w;
            }
        }
    }

    if (best_j < 0 || sl <= 1 || p->hop_limit == 0)
        return -1;

    int confident = (!drow->in_repair) && (best_w > Q16_THETA);
    if (p->flags == MODE_EXPLORE && !confident && p->split_budget > 0 && second_j >= 0) {
        *clone_out = *p;
        p->split_budget--;
        clone_out->split_budget--;
        clone_out->segments_left = sl - 1;
        set_sid_id(&clone_out->segs[clone_out->segments_left], r->nb_ids[second_j]);
        clone_out->ip6_da = clone_out->segs[clone_out->segments_left];
        clone_out->hop_limit--;
        *cloned = 1;
        r->clone_ops++;
    }

    /* Stage 3: Save Pre-Hop Snapshot & Advance SL */
    struct in6_sid snap_seg = p->segs[sl - 1];
    struct in6_sid snap_da  = p->ip6_da;
    uint8_t snap_sl = sl;
    uint8_t snap_hl = p->hop_limit;

    p->segments_left = sl - 1;
    set_sid_id(&p->segs[p->segments_left], r->nb_ids[best_j]);
    p->ip6_da = p->segs[p->segments_left];
    p->hop_limit--;

    /* Stage 4: Local Link-Down Fast Failover & Snapshot Restoration */
    if (!r->nb_alive[best_j]) {
        r->fast_failovers++;
        drow->in_repair = 1;
        drow->w_q16[best_j] = 0;
        /* Restore exact pre-transmission header state */
        p->segs[snap_sl - 1] = snap_seg;
        p->segments_left = snap_sl;
        p->ip6_da = snap_da;
        p->hop_limit = snap_hl;

        if (second_j < 0 || !r->nb_alive[second_j])
            return -1;
        p->segments_left = snap_sl - 1;
        set_sid_id(&p->segs[p->segments_left], r->nb_ids[second_j]);
        p->ip6_da = p->segs[p->segments_left];
        p->hop_limit = snap_hl - 1;
        return (int)r->nb_ids[second_j];
    }

    return (int)r->nb_ids[best_j];
}

/* Full 4-stage pipeline for 32-bit C-SID */
int __attribute__((noinline)) process_pkt_csid32(struct router_ctx *r, struct pkt_csid32 *p, uint64_t now_ns) {
    uint8_t sl = p->segments_left;
    uint8_t le = p->last_entry;
    if (le >= MAX_SLOTS || sl > le || (p->usids[sl] & 0xFFFFU) != r->self_id)
        return -1;

    if (sl < le) {
        uint16_t up_id = (uint16_t)(p->usids[sl + 1] & 0xFFFFU);
        int up_idx = -1;
        for (int j = 0; j < r->num_nb; j++) {
            if (r->nb_ids[j] == up_id) {
                up_idx = j;
                break;
            }
        }
        if (up_idx >= 0) {
            uint32_t uni = Q16_ONE / r->num_nb;
            for (uint8_t m = sl + 1; m <= le; m++) {
                uint16_t td = (uint16_t)(p->usids[m] & (MAX_DESTS - 1));
                uint8_t h = m - sl;
                struct dest_row *row = &r->rows[td];
                uint32_t dec = decay_q16(now_ns > row->last_ns ? (now_ns - row->last_ns) : 0);
                uint32_t alpha = Q16_THETA_FLOOR + (Q16_ALPHA0 - Q16_THETA_FLOOR) / h;
                if (alpha > Q16_ALPHA0)
                    alpha = Q16_ALPHA0;
                for (int j = 0; j < r->num_nb; j++) {
                    uint32_t aged = uni + (uint32_t)(((int64_t)row->w_q16[j] - (int64_t)uni) * dec >> 16);
                    uint32_t nw = (uint32_t)(((uint64_t)(Q16_ONE - alpha) * aged) >> 16);
                    if (j == up_idx)
                        nw += alpha;
                    row->w_q16[j] = nw;
                }
                row->hop_dist[up_idx] = h;
                row->last_ns = now_ns;
            }
        }
    }

    if (sl <= 1 || p->hop_limit == 0)
        return -1;

    uint16_t d = (uint16_t)(p->usids[0] & (MAX_DESTS - 1));
    struct dest_row *drow = &r->rows[d];
    uint32_t vis_mask = 0;
    for (uint8_t k = sl; k <= le; k++) {
        uint16_t vid = (uint16_t)(p->usids[k] & 0xFFFFU);
        for (int j = 0; j < r->num_nb; j++) {
            if (r->nb_ids[j] == vid)
                vis_mask |= (1U << j);
        }
    }

    int best_j = -1;
    uint32_t best_w = 0;
    for (int j = 0; j < r->num_nb; j++) {
        if (!(vis_mask & (1U << j)) && r->nb_alive[j]) {
            if (best_j < 0 || drow->w_q16[j] > best_w) {
                best_j = j;
                best_w = drow->w_q16[j];
            }
        }
    }
    if (best_j < 0)
        return -1;

    p->segments_left = sl - 1;
    p->usids[p->segments_left] = 0xCAFE0000U | r->nb_ids[best_j];
    p->active_usid = p->usids[p->segments_left];
    p->hop_limit--;
    return (int)r->nb_ids[best_j];
}

static uint64_t cpu_time_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

static int cmp_double(const void *a, const void *b) {
    double da = *(const double *)a, db = *(const double *)b;
    return (da > db) - (da < db);
}

int main(void) {
    const int repeats = 7;
    const int iters = 500000;
    struct router_ctx *r = aligned_alloc(64, sizeof(struct router_ctx));
    if (!r)
        return 1;

    double samples[4][7];
    const char *names[4] = {
        "ack_suffix_and_pointer_128b",
        "four_stage_forward_128b",
        "four_stage_forward_csid32b",
        "four_stage_link_down_128b"
    };
    volatile int sink = 0;

    for (int mode_case = 0; mode_case < 4; mode_case++) {
        for (int rep = -1; rep < repeats; rep++) {
            init_router(r, 5, 12);
            if (mode_case == 3) {
                /* Pre-seed nb[0] as high-weight primary, then mark link down */
                for (int d = 0; d < MAX_DESTS; d++)
                    r->rows[d].w_q16[0] = 48000U;
                r->nb_alive[0] = 0;
            }

            uint64_t t0 = cpu_time_ns();
            for (int i = 0; i < iters; i++) {
                uint64_t now_ns = 1000000000ULL + (uint64_t)i * 1000ULL;
                if (mode_case == 0) {
                    struct pkt_128 p;
                    struct pkt_128 cl;
                    int cloned = 0;
                    memset(&p, 0, sizeof(p));
                    p.srh_type = 4;
                    p.flags = MODE_ACK;
                    p.hop_limit = 8;
                    p.last_entry = 4;
                    p.segments_left = 2;
                    set_sid_id(&p.segs[0], 1);
                    set_sid_id(&p.segs[1], 11);
                    set_sid_id(&p.segs[2], 5);
                    set_sid_id(&p.segs[3], 10);
                    set_sid_id(&p.segs[4], (uint16_t)(40 + (i & 63)));
                    p.ip6_da = p.segs[2];
                    sink ^= process_pkt_128(r, &p, now_ns, &cl, &cloned);
                } else if (mode_case == 1 || mode_case == 3) {
                    struct pkt_128 p;
                    struct pkt_128 cl;
                    int cloned = 0;
                    memset(&p, 0, sizeof(p));
                    p.srh_type = 4;
                    p.flags = (mode_case == 1) ? MODE_EXPLORE : MODE_DATA;
                    p.split_budget = (mode_case == 1) ? 1 : 0;
                    p.hop_limit = 12;
                    p.last_entry = 6;
                    p.segments_left = 4;
                    set_sid_id(&p.segs[0], (uint16_t)(80 + (i & 63)));
                    set_sid_id(&p.segs[4], 5);
                    set_sid_id(&p.segs[5], 12);
                    set_sid_id(&p.segs[6], 99);
                    p.ip6_da = p.segs[4];
                    if (mode_case == 3) {
                        r->rows[get_sid_id(&p.segs[0]) & (MAX_DESTS - 1)].w_q16[0] = 48000U;
                        r->nb_alive[0] = 0;
                    }
                    sink ^= process_pkt_128(r, &p, now_ns, &cl, &cloned);
                } else {
                    struct pkt_csid32 p;
                    memset(&p, 0, sizeof(p));
                    p.flags = MODE_DATA;
                    p.hop_limit = 12;
                    p.last_entry = 6;
                    p.segments_left = 4;
                    p.usids[0] = 0xCAFE0000U | (uint32_t)(80 + (i & 63));
                    p.usids[4] = 0xCAFE0005U;
                    p.usids[5] = 0xCAFE000CU;
                    p.usids[6] = 0xCAFE0063U;
                    sink ^= process_pkt_csid32(r, &p, now_ns);
                }
            }
            uint64_t dt = cpu_time_ns() - t0;
            if (rep >= 0) {
                samples[mode_case][rep] = (double)dt / (double)iters;
            }
        }
    }

    printf("{\n");
    printf("  \"state_bytes_256dest_16nb\": %zu,\n", sizeof(struct router_ctx));
    printf("  \"iterations_per_repeat\": %d,\n", iters);
    printf("  \"repeats\": %d,\n", repeats);
    printf("  \"sink_guard\": %d,\n", sink);
    printf("  \"results\": {\n");
    for (int c = 0; c < 4; c++) {
        double sorted[7];
        memcpy(sorted, samples[c], sizeof(sorted));
        qsort(sorted, repeats, sizeof(double), cmp_double);
        double med = sorted[repeats / 2];
        double mpps = 1000.0 / med;
        printf("    \"%s\": {\n", names[c]);
        printf("      \"median_ns_per_packet\": %.2f,\n", med);
        printf("      \"Mpps\": %.3f,\n", mpps);
        printf("      \"min_ns\": %.2f,\n", sorted[0]);
        printf("      \"max_ns\": %.2f\n", sorted[repeats - 1]);
        printf("    }%s\n", (c + 1 < 4) ? "," : "");
    }
    printf("  }\n}\n");
    free(r);
    return 0;
}
