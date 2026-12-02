/* SPDX-License-Identifier: GPL-2.0 OR MIT */
/*
 * Verifier-friendly Linux eBPF/XDP implementation of the INC-SRv6
 * Four-Stage SRH + Segments-Left (SL) Processing Pipeline.
 *
 * Uses pure Q16.16 fixed-point arithmetic (zero floating-point instructions)
 * and bounded loops (H_MAX = 16, MAX_NB = 16) suitable for eBPF verifiers.
 *
 * Build:
 *   clang -O2 -g -target bpf -c dataplane_c/srh_inc_xdp.bpf.c -o dataplane_c/srh_inc_xdp.bpf.o
 */

#include <linux/bpf.h>
#include <linux/if_ether.h>
#include <linux/ipv6.h>
#include <stdint.h>

#define SEC(NAME) __attribute__((section(NAME), used))
#define __uint(name, val) int (*name)[val]
#define __type(name, val) typeof(val) *name

#define H_MAX 16
#define MAX_SLOTS 17
#define MAX_NB 16
#define MAX_DESTS 256

#define Q16_ONE 65536U
#define Q16_THETA 33423U       /* 0.51 * 65536 */
#define Q16_THETA_FLOOR 34079U /* 0.52 * 65536 */
#define Q16_ALPHA0 55706U      /* 0.85 * 65536 */

#define FLAG_EXPLORE 0x01
#define FLAG_ACK     0x02
#define FLAG_DATA    0x04

struct ipv6_srh_hdr {
    uint8_t  nexthdr;
    uint8_t  hdrlen;
    uint8_t  type;
    uint8_t  segments_left;
    uint8_t  last_entry;
    uint8_t  flags;
    uint16_t tag;
    struct in6_addr segments[MAX_SLOTS];
} __attribute__((packed));

struct inc_dest_row {
    uint32_t weights_q16[MAX_NB];
    uint8_t  hop_dist[MAX_NB];
    uint64_t last_ns;
    uint32_t last_gen_seen;
    uint8_t  in_repair;
    uint8_t  pad[3];
};

struct inc_router_state {
    uint16_t self_id;
    uint16_t num_nb;
    uint16_t nb_ids[MAX_NB];
    uint8_t  nb_alive[MAX_NB];
    struct inc_dest_row table[MAX_DESTS];
};

struct {
    __uint(type, BPF_MAP_TYPE_PERCPU_ARRAY);
    __uint(max_entries, 1);
    __type(key, uint32_t);
    __type(value, struct inc_router_state);
} router_state_map SEC(".maps");

static void *(*bpf_map_lookup_elem)(void *map, const void *key) = (void *)BPF_FUNC_map_lookup_elem;
static uint64_t (*bpf_ktime_get_ns)(void) = (void *)BPF_FUNC_ktime_get_ns;

/* Extract 16-bit domain router ID from the low 16 bits of a 128-bit SID */
static __inline uint16_t sid_to_node_id(const struct in6_addr *sid) {
    return ((uint16_t)sid->in6_u.u6_addr8[14] << 8) | sid->in6_u.u6_addr8[15];
}

static __inline void write_node_sid(struct in6_addr *sid, uint16_t node_id) {
    /* Preserve 112-bit airborne SRv6 locator prefix, write 16-bit node function ID */
    sid->in6_u.u6_addr8[14] = (uint8_t)(node_id >> 8);
    sid->in6_u.u6_addr8[15] = (uint8_t)(node_id & 0xFF);
}

/* Piecewise shift-add exponential decay approximation exp(-dt / 8s) in Q16.16 */
static __inline uint32_t approx_decay_q16(uint64_t elapsed_ns) {
    /* tau = 8e9 ns; 1st-order Pade / dyadic step */
    uint64_t tau_ns = 8000000000ULL;
    if (elapsed_ns == 0)
        return Q16_ONE;
    if (elapsed_ns >= 32000000000ULL)
        return 1200U;
    /* Pade (1 - x/2) / (1 + x/2) where x = elapsed / tau */
    uint64_t num = (2ULL * tau_ns > elapsed_ns) ? (2ULL * tau_ns - elapsed_ns) : 0ULL;
    uint64_t den = 2ULL * tau_ns + elapsed_ns;
    return (uint32_t)((num * Q16_ONE) / den);
}

SEC("xdp")
int inc_srv6_xdp_prog(struct xdp_md *ctx) {
    void *data     = (void *)(long)ctx->data;
    void *data_end = (void *)(long)ctx->data_end;

    struct ethhdr *eth = data;
    if ((void *)(eth + 1) > data_end)
        return XDP_PASS;
    if (eth->h_proto != __builtin_bswap16(ETH_P_IPV6))
        return XDP_PASS;

    struct ipv6hdr *ip6 = (void *)(eth + 1);
    if ((void *)(ip6 + 1) > data_end)
        return XDP_PASS;
    if (ip6->nexthdr != 43) /* IPPROTO_ROUTING */
        return XDP_PASS;

    struct ipv6_srh_hdr *srh = (void *)(ip6 + 1);
    /* Verify fixed SRH header + at least 2 segment slots */
    if ((void *)&srh->segments[2] > data_end)
        return XDP_DROP;
    if (srh->type != 4)
        return XDP_PASS;

    uint8_t sl = srh->segments_left;
    uint8_t le = srh->last_entry;
    if (le >= MAX_SLOTS || sl > le)
        return XDP_DROP;
    if ((void *)&srh->segments[MAX_SLOTS] > data_end)
        return XDP_PASS;

    uint32_t zero = 0;
    struct inc_router_state *st = bpf_map_lookup_elem(&router_state_map, &zero);
    if (!st || st->num_nb == 0 || st->num_nb > MAX_NB)
        return XDP_PASS;

    uint64_t now_ns = bpf_ktime_get_ns();
    uint8_t mode = srh->flags & 0x07;

    /* ========== Stage 1: Ingress SRH Suffix Learning ========== */
    if (sl < le) {
        uint16_t upstream_id = sid_to_node_id(&srh->segments[(sl + 1) & 0x0F]);
        int up_idx = -1;
        #pragma unroll
        for (int j = 0; j < MAX_NB; j++) {
            if (j < st->num_nb && st->nb_ids[j] == upstream_id)
                up_idx = j;
        }
        if (up_idx >= 0) {
            #pragma unroll
            for (int step = 1; step <= H_MAX; step++) {
                uint8_t m = sl + step;
                if (m <= le && m < MAX_SLOTS) {
                    uint16_t learned_d = sid_to_node_id(&srh->segments[m]) & (MAX_DESTS - 1);
                    struct inc_dest_row *row = &st->table[learned_d];
                    uint32_t decay = approx_decay_q16(now_ns > row->last_ns ? (now_ns - row->last_ns) : 0);
                    uint32_t uni = Q16_ONE / st->num_nb;
                    uint32_t alpha = Q16_THETA_FLOOR + (Q16_ALPHA0 - Q16_THETA_FLOOR) / (uint32_t)step;
                    if (alpha > Q16_ALPHA0)
                        alpha = Q16_ALPHA0;

                    #pragma unroll
                    for (int j = 0; j < MAX_NB; j++) {
                        if (j < st->num_nb) {
                            uint32_t aged = uni + (uint32_t)(((int64_t)row->weights_q16[j] - (int64_t)uni) * decay >> 16);
                            uint32_t upd  = (uint32_t)(((uint64_t)(Q16_ONE - alpha) * aged) >> 16);
                            if (j == up_idx)
                                upd += alpha;
                            row->weights_q16[j] = upd;
                        }
                    }
                    row->hop_dist[up_idx] = (uint8_t)step;
                    row->last_ns = now_ns;
                    if (row->weights_q16[up_idx] > Q16_THETA)
                        row->in_repair = 0;
                }
            }
        }
    }

    if (sl == 0)
        return XDP_PASS; /* Deliver locally to upper-layer / ACK handler */

    /* ========== Stage 3 (ACK branch): Deterministic SL Decrement ========== */
    if (mode == FLAG_ACK) {
        uint8_t next_sl = sl - 1;
        srh->segments_left = next_sl;
        ip6->daddr = srh->segments[next_sl & 0x0F];
        if (ip6->hop_limit <= 1)
            return XDP_DROP;
        ip6->hop_limit -= 1;
        return XDP_TX;
    }

    /* ========== Stage 2: Loop-Free Candidate Filtering & Gate ========== */
    uint16_t target_d = sid_to_node_id(&srh->segments[0]) & (MAX_DESTS - 1);
    struct inc_dest_row *drow = &st->table[target_d];

    /* Build visited bitmask over local neighbor list from SRH suffix */
    uint32_t visited_nb_mask = 0;
    #pragma unroll
    for (int k = 0; k < MAX_SLOTS; k++) {
        if (k >= sl && k <= le) {
            uint16_t vis_id = sid_to_node_id(&srh->segments[k]);
            #pragma unroll
            for (int j = 0; j < MAX_NB; j++) {
                if (j < st->num_nb && st->nb_ids[j] == vis_id)
                    visited_nb_mask |= (1U << j);
            }
        }
    }

    int best_j = -1;
    uint32_t best_w = 0;
    int second_j = -1;
    uint32_t second_w = 0;

    #pragma unroll
    for (int j = 0; j < MAX_NB; j++) {
        if (j < st->num_nb && !(visited_nb_mask & (1U << j))) {
            uint32_t w = drow->weights_q16[j];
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

    if (best_j < 0 || sl <= 1 || ip6->hop_limit <= 1)
        return XDP_DROP;

    /* ========== Stage 3 & Stage 4: Pre-Hop Snapshot, Dynamic Write & Failover ========== */
    uint8_t snap_sl = sl;
    uint8_t snap_hl = ip6->hop_limit;
    struct in6_addr snap_da = ip6->daddr;

    uint16_t chosen_id = st->nb_ids[best_j & 0x0F];
    uint8_t new_sl = sl - 1;
    srh->segments_left = new_sl;
    write_node_sid(&srh->segments[new_sl & 0x0F], chosen_id);
    ip6->daddr = srh->segments[new_sl & 0x0F];
    ip6->hop_limit = snap_hl - 1;

    /* Stage 4 local egress link-down check & snapshot rollback */
    if (!st->nb_alive[best_j & 0x0F]) {
        drow->in_repair = 1;
        /* Restore snapshot sigma */
        srh->segments_left = snap_sl;
        ip6->daddr = snap_da;
        ip6->hop_limit = snap_hl;
        if (second_j < 0 || !st->nb_alive[second_j & 0x0F])
            return XDP_DROP;
        uint16_t alt_id = st->nb_ids[second_j & 0x0F];
        uint8_t alt_sl = snap_sl - 1;
        srh->segments_left = alt_sl;
        write_node_sid(&srh->segments[alt_sl & 0x0F], alt_id);
        ip6->daddr = srh->segments[alt_sl & 0x0F];
        ip6->hop_limit = snap_hl - 1;
    }

    return XDP_TX;
}

char _license[] SEC("license") = "Dual MIT/GPL";
