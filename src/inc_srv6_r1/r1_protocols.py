"""Extended L3 simulation and protocol suite for Electronics Round-1 Major Revision.

Covers:
- WP2: Oracle-LocalReroute upper bound, AODV-LocalRepair (salvaging + TTL-bounded repair),
       and 5-baseline hyperparameter sweeps (OLSR, OSPF-SRv6, AODV, Q-Routing, AntHocNet).
- WP3: Sensitivity sweeps (theta, tau, swarm size N), oscillation & stale mis-selection
       diagnostics, and delay/link-longevity modulated reinforcement (INC-SRv6-LQ).
- WP4: Payload-size sweep (64..1400 B), smaller/adaptive path depth (INC-SRv6-AdaptiveH),
       and strict RFC 8754 pre-allocated + RFC 9800 NEXT-C-SID carrier-aligned accounting.
- WP6: Brownfield mixed-router interoperability (legacy IPv6 transit & static SRv6 End)
       and in-band SRH security guard validation.
"""
from collections import Counter, defaultdict, deque
import heapq
import itertools
import math
import random

from inc_srv6.packet import Packet, SRH
from inc_srv6.learning import LearningTable
from inc_srv6.topology import SCENARIOS, Topology
from inc_srv6.engine import Simulation
from inc_srv6.protocols import (
    MAX_PENDING_PER_DEST,
    MAX_PENDING_WAIT_S,
    Router,
    INCRouter,
    LinkStateRouter,
    ReactiveRouter,
    QRouter,
)


class TopologyScaled(Topology):
    """3D UAV RWP topology supporting swarm-size scaling (constant density or fixed box)."""

    def __init__(self, seed, scenario, n=200, horizon=50.0, radius=220.0,
                 scale_mode="constant_density", num_flows=None):
        if n == 200 and scale_mode == "default" and num_flows in (None, 40):
            super().__init__(seed, scenario, n=n, horizon=horizon, radius=radius)
            self.box_xy = 1500.0
            return

        self.seed, self.scenario, self.n = seed, scenario, n
        self.horizon, self.radius = horizon, radius
        # Constant volumetric density scales horizontal area proportional to N/200
        scale = math.sqrt(n / 200.0) if scale_mode == "constant_density" else 1.0
        box_xy = 1500.0 * scale
        box_z = 300.0
        self.box_xy = box_xy

        rng = random.Random(seed)
        lo, hi, fraction, fault = SCENARIOS[scenario]
        self.times = [0.0]
        self.points = [[[rng.uniform(0, box_xy), rng.uniform(0, box_xy), rng.uniform(0, box_z)] for _ in range(n)]]
        self.legs = [[] for _ in range(n)]
        for u in range(n):
            t, p = 0.0, self.points[0][u]
            while t < horizon - 1e-9:
                target = [rng.uniform(0, box_xy), rng.uniform(0, box_xy), rng.uniform(0, box_z)]
                dist = math.dist(p, target)
                speed = rng.uniform(lo, hi)
                dt = min(dist / speed, horizon - t)
                if dt < 1e-9:
                    continue
                velocity = tuple((target[k] - p[k]) * speed / dist for k in range(3))
                self.legs[u].append((t, t + dt, tuple(p), velocity))
                p = [p[k] + velocity[k] * dt for k in range(3)]
                t += dt
        self.leg_starts = [[leg[0] for leg in legs] for legs in self.legs]
        self.position_cache = {}
        self.intervals, self.events = {}, []
        for u in range(n):
            for v in range(u + 1, n):
                spans = self._contacts(u, v)
                if spans:
                    self.intervals[u, v] = spans
                    for a, b in spans:
                        self.events.append((a, True, u, v))
                        self.events.append((b, False, u, v))
        self.events.sort(key=lambda e: (e[0], e[1]))

        traffic = random.Random(seed + 99991)
        flows_count = num_flows if num_flows is not None else max(10, round(40 * n / 200))
        flows_count = min(flows_count, max(1, n // 3))
        self.flows = []
        for _ in range(flows_count):
            s, d = traffic.sample(range(n), 2)
            self.flows.append((s, d, traffic.uniform(2, 4)))

        endpoints = {v for s, d, _ in self.flows for v in (s, d)}
        relays = [u for u in range(n) if u not in endpoints]
        self.failures = []
        count = min(len(relays), round(n * fraction))
        if fault == "hub":
            degree = [0] * n
            for (u, v), spans in self.intervals.items():
                if any(a <= 15 < b for a, b in spans):
                    degree[u] += 1
                    degree[v] += 1
            victims = sorted(relays, key=lambda u: (-degree[u], u))[:count]
            self.failures = [(15.0, False, u) for u in victims]
        elif fault == "area":
            center = self.position(rng.randrange(n), 15.0)
            victims = sorted(relays, key=lambda u: math.dist(self.position(u, 15.0), center))[:count]
            self.failures = [(15.0, False, u) for u in victims]
        elif fault == "churn":
            for t in (12.0, 22.0, 32.0):
                for u in rng.sample(relays, count):
                    self.failures.extend([(t, False, u), (t + 4, True, u)])


def csid_carrier_wire_bytes(packet: Packet, payload_override=None, preallocated=False) -> int:
    """RFC 9800 NEXT-C-SID 128-bit carrier-aligned wire byte size.

    Per RFC 9800 Section 4.1 (NEXT-C-SID), advancing across 128-bit containers
    copies SRH.SegmentList[SL] verbatim into IPv6.DA. Every 128-bit container
    must therefore begin with the 32-bit Locator-Block, accommodating up to
    floor((128 - 32) / 32) = 3 compressed 32-bit C-SIDs per carrier:
        N_carriers = ceil(N_slots / 3).
    """
    pld = packet.payload if payload_override is None else payload_override
    if packet.meta.get("l3_only"):
        return 40 + pld + packet.meta.get("body_bytes", 0)
    slots = len(packet.srh.segment_list) if preallocated else sum(
        v is not None for v in packet.srh.segment_list
    )
    carriers = max(1, math.ceil(slots / 3.0))
    return 40 + 8 + 16 * carriers + pld + packet.meta.get("body_bytes", 0)


def prealloc_128b_wire_bytes(packet: Packet, payload_override=None) -> int:
    """Strict RFC 8754 fixed-size pre-allocated 128-bit SRH (zero in-flight resizing)."""
    pld = packet.payload if payload_override is None else payload_override
    if packet.meta.get("l3_only"):
        return 40 + pld + packet.meta.get("body_bytes", 0)
    slots = len(packet.srh.segment_list)
    return 40 + 8 + 16 * slots + pld + packet.meta.get("body_bytes", 0)


def compute_header_overhead_table(payload_sizes=(64, 128, 256, 512, 1024, 1400),
                                  hop_counts=(3, 5, 8)):
    """Deterministic analytical overhead table across payload sizes and SRH encodings."""
    rows = []
    for hops in hop_counts:
        # Populated entries on final hop = hops + 1 (origin + relays + target)
        n_pop = hops + 1
        # Nominal Adaptive-H pre-allocates min(16, max(6, hops + 2)) + 1 slots (8 slots for 5 hops)
        n_adapt_slots = min(16, max(6, hops + 2)) + 1
        # High-churn Adaptive-H pre-allocates min(16, max(8, hops + 4)) + 1 slots (10 slots for 5 hops)
        n_adapt_highchurn_slots = min(16, max(8, hops + 4)) + 1
        # Full static H_max=16 pre-allocates 17 slots
        n_full16_slots = 17

        def csid_bytes(num_sids):
            carriers = max(1, math.ceil(num_sids / 3.0))
            return 8 + 16 * carriers

        srh_compacted_128 = 8 + 16 * n_pop
        srh_prealloc_full16 = 8 + 16 * n_full16_slots
        srh_prealloc_adapt128 = 8 + 16 * n_adapt_slots
        srh_stride_4b = 8 + 4 * n_pop
        srh_csid_adapt = csid_bytes(n_adapt_slots)
        srh_csid_highchurn = csid_bytes(n_adapt_highchurn_slots)

        for B in payload_sizes:
            base_ipv6_pkt = 40 + B  # IPv6 + UDP/Payload baseline
            rows.append({
                "hops": hops,
                "populated_sids": n_pop,
                "adaptive_slots": n_adapt_slots,
                "adaptive_highchurn_slots": n_adapt_highchurn_slots,
                "payload_bytes": B,
                "ipv6_baseline_bytes": base_ipv6_pkt,
                "srh_compacted_128_bytes": srh_compacted_128,
                "srh_compacted_128_pct": 100.0 * srh_compacted_128 / base_ipv6_pkt,
                "srh_prealloc_full16_bytes": srh_prealloc_full16,
                "srh_prealloc_full16_pct": 100.0 * srh_prealloc_full16 / base_ipv6_pkt,
                "srh_prealloc_adapt128_bytes": srh_prealloc_adapt128,
                "srh_prealloc_adapt128_pct": 100.0 * srh_prealloc_adapt128 / base_ipv6_pkt,
                "srh_stride_4b_bytes": srh_stride_4b,
                "srh_stride_4b_pct": 100.0 * srh_stride_4b / base_ipv6_pkt,
                "srh_rfc9800_csid_adapt_bytes": srh_csid_adapt,
                "srh_rfc9800_csid_adapt_pct": 100.0 * srh_csid_adapt / base_ipv6_pkt,
                "srh_rfc9800_csid_highchurn_bytes": srh_csid_highchurn,
                "srh_rfc9800_csid_highchurn_pct": 100.0 * srh_csid_highchurn / base_ipv6_pkt,
                "fits_ipv6_min_mtu_1280_adapt128": (base_ipv6_pkt + srh_prealloc_adapt128) <= 1280,
                "fits_eth_mtu_1500_adapt128": (base_ipv6_pkt + srh_prealloc_adapt128) <= 1500,
                "fits_eth_mtu_1500_csid": (base_ipv6_pkt + srh_csid_adapt) <= 1500,
            })
    return rows


class LearningTableR1(LearningTable):
    """Extended Stage-1 learning table supporting parameterized margins & LQ modulation."""

    def __init__(self, theta=0.51, theta_floor=None, alpha0=0.85, tau=8.0,
                 origin_only=False, small_step=False, lq_mode=False):
        super().__init__(theta=theta, alpha0=alpha0, tau=tau,
                         origin_only=origin_only, small_step=small_step)
        self.theta_floor = (theta + 0.01) if theta_floor is None else theta_floor
        self.lq_mode = lq_mode
        # Per-neighbor passive RSSI trend & delay observations (no GPS used)
        self.rssi_obs = {}  # v -> (last_time, last_rssi_dbm, ewma_slope_db_per_s)
        self.hop_delay_ms = {}  # v -> ewma one-hop delay in ms

    def record_phy_hint(self, v, now, rssi_dbm, one_hop_delay_ms=None):
        prev = self.rssi_obs.get(v)
        if prev is None:
            self.rssi_obs[v] = (now, rssi_dbm, 0.0)
        else:
            dt = now - prev[0]
            if dt >= 0.02:
                inst_slope = (rssi_dbm - prev[1]) / dt
                slope = 0.4 * prev[2] + 0.6 * inst_slope
                self.rssi_obs[v] = (now, rssi_dbm, slope)
        if one_hop_delay_ms is not None and one_hop_delay_ms >= 0.0:
            old_d = self.hop_delay_ms.get(v, one_hop_delay_ms)
            self.hop_delay_ms[v] = 0.5 * old_d + 0.5 * one_hop_delay_ms

    def link_stability_score(self, v, rssi_thresh_dbm=-86.85) -> float:
        """Estimate normalized link longevity factor in [0.25, 1.0] from passive RSSI."""
        obs = self.rssi_obs.get(v)
        if obs is None:
            return 0.85
        _, rssi, slope = obs
        margin_db = max(0.0, rssi - rssi_thresh_dbm)
        if slope < -0.5:
            est_rem_s = margin_db / (-slope)
        else:
            # Near-edge static margin protection even without negative slope yet
            est_rem_s = min(10.0, 0.8 * margin_db + 0.5)
        return max(0.25, min(1.0, est_rem_s / 2.5))

    def remove(self, node, now):
        super().remove(node, now)
        self.rssi_obs.pop(node, None)
        self.hop_delay_ms.pop(node, None)

    def discover_one(self, u, now):
        if u in self.neighbors:
            self.neighbors[u] = now
            return
        self.discover([u], now)

    def read(self, dest, now):
        if not self.lq_mode:
            return super().read(dest, now)
        m = len(self.neighbors)
        if dest not in self.weights:
            self.weights[dest] = {v: 1 / m for v in self.neighbors} if m else {}
            self.last[dest] = now
        w = self.weights[dest]
        if m:
            elapsed = max(0.0, now - max(self.last[dest], self.active.get(dest, -10.0) + 0.25))
            if elapsed >= 0.05:
                total = 0.0
                for v in w:
                    tau_eff = max(1.2, self.tau * self.link_stability_score(v))
                    w[v] = 1 / m + (w[v] - 1 / m) * math.exp(-elapsed / tau_eff)
                    total += w[v]
                if total > 0.0:
                    for v in w:
                        w[v] /= total
        self.last[dest] = now
        return w

    def learn(self, packet, now):
        s = packet.srh
        if s.segments_left == s.last_entry:
            return []
        upstream = s.segment_list[s.segments_left + 1]
        self.discover_one(upstream, now)
        indices = [s.last_entry] if self.origin_only else range(s.segments_left + 1, s.last_entry + 1)
        learned = []
        for m in indices:
            target, h = s.segment_list[m], m - s.segments_left
            if target is None:
                continue
            key = (s.tag_gen_id, s.flags, target)
            if key in self.seen:
                continue
            self.seen.add(key)
            if self.small_step:
                alpha = 0.35 / h
            else:
                eff_alpha0 = max(self.alpha0, self.theta_floor + 0.05)
                if self.lq_mode:
                    s_link = self.link_stability_score(upstream)
                    d_ms = self.hop_delay_ms.get(upstream, 0.5)
                    s_delay = 1.0 / (1.0 + max(0.0, d_ms - 0.5) / 8.0)
                    psi = max(0.20, min(1.0, s_link * s_delay))
                    # Modulate reinforcement headroom above theta_floor while preserving
                    # single-pass gate crossing for reachable paths
                    alpha = min(eff_alpha0, self.theta_floor + max(0.0, eff_alpha0 - self.theta_floor) * psi / h)
                else:
                    alpha = min(eff_alpha0, self.theta_floor + max(0.0, eff_alpha0 - self.theta_floor) / h)
            w = self.read(target, now)
            best = max(w, key=w.get, default=None)
            previous_hops = self.hop_dist.get((target, best), float("inf"))
            self.hop_dist[target, upstream] = h
            if (target not in self.repair and best is not None and w[best] > self.theta
                    and previous_hops < h):
                if best == upstream:
                    self.hop_dist[target, upstream] = previous_hops
                continue
            for v in w:
                w[v] = (1 - alpha) * w[v] + alpha * (v == upstream)
            if w.get(upstream, 0) > self.theta:
                self.repair.discard(target)
            learned.append(target)
        return learned

    def candidates(self, packet, now, queue_load_fn=None):
        w = self.read(packet.srh.target, now)
        visited = {v for v in packet.srh.suffix if v is not None}
        if not self.lq_mode:
            return sorted((v for v in self.neighbors if v not in visited), key=lambda v: (-w[v], v))

        def score(v):
            s_link = self.link_stability_score(v)
            q_pen = 0.0 if queue_load_fn is None else min(0.5, queue_load_fn(v))
            return -(w[v] * (0.72 + 0.28 * s_link * (1.0 - q_pen))), v

        return sorted((v for v in self.neighbors if v not in visited), key=score)


class INCRouterR1(INCRouter):
    """Configurable INC-SRv6 router with Adaptive-H, LQ, security & brownfield support."""

    def __init__(self, sim, node, variant="INC-SRv6", cfg=None):
        Router.__init__(self, sim, node)
        cfg = cfg or {}
        theta = cfg.get("theta", 0.51)
        theta_floor = cfg.get("theta_floor", None)
        alpha0 = cfg.get("alpha0", 0.85)
        tau = cfg.get("tau", 8.0)
        self.lq_mode = cfg.get("lq_mode", variant.endswith("LQ"))
        self.adaptive_h = cfg.get("adaptive_h", variant.endswith("AdaptiveH"))
        self.max_hops = cfg.get("max_hops", 16)
        self.init_explore_hops = cfg.get("init_explore_hops", 8)
        self.security_strict = cfg.get("security_strict", True)

        self.table = LearningTableR1(
            theta=theta,
            theta_floor=theta_floor,
            alpha0=alpha0,
            tau=tau,
            origin_only=variant.endswith("OriginOnly"),
            small_step=variant.endswith("SmallStep"),
            lq_mode=self.lq_mode,
        )
        self.budget = cfg.get("budget", 0 if variant.endswith("NoClone") else 2)
        self.fast = cfg.get("fast_failover", not variant.endswith("NoFastFailover"))
        self.hello_interval = cfg.get("hello_interval", 1.0)
        self.neighbor_timeout = cfg.get("neighbor_timeout", 3.2)
        self.probe_counts = defaultdict(int)
        self.forwarded = set()
        self.answered_generations = set()
        self.last_data_nhop = {}  # dest -> (nhop, timestamp)
        self.escalate_full_depth = set()
        self.inc_capable_neighbors = set()

    def beacon(self):
        p = self.control(
            self.node,
            "HELLO",
            {
                "neighbors": tuple(self.table.neighbors),
                "inc_capable": True,
                "body_bytes": 4 * len(self.table.neighbors),
            },
        )
        self.sim.multicast(self.node, p)

    def housekeeping(self):
        for v, t in list(self.table.neighbors.items()):
            if self.now - t > self.neighbor_timeout:
                self.table.remove(v, self.now)
                self.inc_capable_neighbors.discard(v)
        if self.now - self.last_hello >= self.hello_interval - 1e-9:
            self.beacon()
            self.last_hello = self.now

    def known_min_hops(self, d):
        vals = [h for (dest, v), h in self.table.hop_dist.items() if dest == d and v in self.table.neighbors]
        return min(vals) if vals else None

    def alloc_hops_for(self, d, mode="DATA") -> int:
        if not self.adaptive_h:
            return self.max_hops
        kh = self.known_min_hops(d)
        if mode == "DATA":
            if d in self.escalate_full_depth or d in self.table.repair:
                return min(self.max_hops, max(12, (kh or 8) + 6))
            if kh is not None:
                return min(self.max_hops, max(9, kh + 5))
            return min(self.max_hops, max(11, self.init_explore_hops))
        # EXPLORE
        if d in self.escalate_full_depth or d in self.table.repair:
            return self.max_hops
        if kh is not None:
            return min(self.max_hops, max(11, kh + 5))
        return min(self.max_hops, max(11, self.init_explore_hops))

    def explore(self, d, bypass=False):
        if not self.table.neighbors:
            return
        if not bypass and self.now - self.cooldown.get(d, -10) < 0.05:
            return
        if self.adaptive_h and self.pending.get(d):
            oldest = self.pending[d][0]
            if self.now - oldest.meta.get("enqueued_at", oldest.born) >= 0.15:
                self.escalate_full_depth.add(d)
        self.cooldown[d] = self.now
        self.sim.stats["explorations_originated"] += 1
        h_alloc = self.alloc_hops_for(d, "EXPLORE")
        p = Packet.originate(self.node, d, "EXPLORE", self.sim.gen(), min(2, self.budget),
                             max_hops=h_alloc, hop_limit=h_alloc)
        self.forward(p)

    def data(self, p):
        d = p.srh.target
        if self.adaptive_h and self.node == p.src:
            h_alloc = self.alloc_hops_for(d, "DATA")
            p.srh = SRH([d] + [None] * (h_alloc - 1) + [self.node], h_alloc, "DATA", p.srh.tag_gen_id, 0)
            p.hop_limit = h_alloc
        elif self.max_hops != 16 and self.node == p.src:
            p.srh = SRH([d] + [None] * (self.max_hops - 1) + [self.node], self.max_hops, "DATA", p.srh.tag_gen_id, 0)
            p.hop_limit = self.max_hops
        candidates = self._filtered_candidates(p)
        if not self.table.confident(d, candidates, self.now):
            self.enqueue(p)
            self.explore(d)
        else:
            self.escalate_full_depth.discard(d)
            self.forward(p)

    def _filtered_candidates(self, p):
        q_fn = (lambda v: len(self.sim.queues[self.node, v]) / 128.0) if self.lq_mode else None
        raw = self.table.candidates(p, self.now, queue_load_fn=q_fn)
        if getattr(self.sim, "has_legacy_routers", False):
            # Only steer dynamic SRH slots to INC-capable SRv6 endpoints (or direct target)
            target = p.srh.target
            return [v for v in raw if v == target or v in self.inc_capable_neighbors]
        return raw

    def security_verify_ingress(self, u, p) -> bool:
        """Structural parser & neighbor-binding security checks (Section VI Threat Model)."""
        s = p.srh
        if s.routing_type != 4:
            self.sim.drop(p, "sec_bad_routing_type")
            return False
        if not (0 <= s.segments_left <= s.last_entry <= self.max_hops):
            self.sim.drop(p, "sec_sl_bounds")
            return False
        if s.segment_list[s.segments_left] != self.node:
            self.sim.drop(p, "sec_da_mismatch")
            return False
        # Clamp tampered split_budget into [0, 2]
        if s.tag_split_budget > 2 or s.tag_split_budget < 0:
            if self.security_strict:
                s.tag_split_budget = max(0, min(2, s.tag_split_budget))
                self.sim.stats["sec_clamped_budget"] += 1
        # Verify immediate upstream suffix entry matches authenticated L2/link sender
        if s.segments_left < s.last_entry and not getattr(self.sim, "has_legacy_routers", False):
            recorded_prev = s.segment_list[s.segments_left + 1]
            if recorded_prev != u:
                self.sim.drop(p, "sec_spoofed_upstream_sid")
                return False
        # Reject forged duplicate SIDs in suffix (loop / suffix-stuffing injection)
        suffix_nodes = [x for x in s.segment_list[s.segments_left:] if x is not None]
        if len(suffix_nodes) != len(set(suffix_nodes)):
            self.sim.drop(p, "sec_duplicate_suffix_sid")
            return False
        return True

    def receive(self, u, p):
        if self.lq_mode:
            prev_obs = self.table.rssi_obs.get(u)
            tx_t = p.meta.get("hop_tx_at")
            if prev_obs is None or (self.now - prev_obs[0]) >= 0.05 or tx_t is not None:
                dist = max(1.0, self.sim.topology.distance(u, self.node, self.now))
                rssi_dbm = -40.0 - 20.0 * math.log10(dist)
                hop_d_ms = 1000.0 * (self.now - tx_t) if tx_t is not None else None
                self.table.record_phy_hint(u, self.now, rssi_dbm, hop_d_ms)

        if hasattr(self.table, "discover_one"):
            self.table.discover_one(u, self.now)
        else:
            Router.receive(self, u, p)
        if p.meta.get("inc_capable", True):
            self.inc_capable_neighbors.add(u)
        if p.srh.flags == "HELLO":
            return
        if not self.security_verify_ingress(u, p):
            return
        if p.srh.flags in ("EXPLORE", "ACK", "DATA"):
            self.table.learn(p, self.now)
            if self.pending:
                self.release()
        if p.srh.segments_left == 0:
            if p.srh.flags == "DATA":
                self.sim.deliver(p)
            elif p.srh.flags == "EXPLORE" and p.srh.tag_gen_id not in self.answered_generations:
                self.answered_generations.add(p.srh.tag_gen_id)
                ack = p.ack()
                ack.meta["hop_tx_at"] = self.now
                self.sim.send(self.node, ack.dst, ack)
            return
        if p.srh.flags == "ACK":
            try:
                p.ack_advance()
            except ValueError as e:
                self.sim.drop(p, str(e))
                return
            p.meta["hop_tx_at"] = self.now
            self.sim.send(self.node, p.dst, p)
        else:
            self.forward(p)

    def release(self):
        for d in list(self.pending):
            if not self.pending[d]:
                del self.pending[d]
                continue
            self.expire_pending(d)
            if not self.pending[d]:
                del self.pending[d]
                continue
            waiting, self.pending[d] = self.pending[d], []
            for p in waiting:
                c = self._filtered_candidates(p)
                if self.table.confident(d, c, self.now):
                    self.escalate_full_depth.discard(d)
                    if self.adaptive_h and self.node == p.src:
                        h_alloc = self.alloc_hops_for(d, "DATA")
                        p.srh = SRH([d] + [None] * (h_alloc - 1) + [self.node], h_alloc, "DATA", p.srh.tag_gen_id, 0)
                        p.hop_limit = h_alloc
                    self.forward(p)
                else:
                    self.pending[d].append(p)
            if not self.pending[d]:
                del self.pending[d]

    def forward(self, p, retry=False):
        mode, d = p.srh.flags, p.srh.target
        if mode == "EXPLORE" and not retry:
            if p.srh.tag_gen_id in self.forwarded:
                self.sim.stats["convergent_explorations"] += 1
                return
            self.forwarded.add(p.srh.tag_gen_id)
        candidates = self._filtered_candidates(p)
        if not candidates:
            if mode == "DATA" and self.node == p.src:
                self.enqueue(p)
            else:
                self.sim.drop(p, "no_candidate")
            return
        confident = self.table.confident(d, candidates, self.now)
        if mode == "DATA":
            if self.node == p.src and not confident:
                self.enqueue(p)
                self.explore(d, bypass=retry)
                return
            choices = candidates[:1]
            chosen = choices[0]
            prev = self.last_data_nhop.get(d)
            if prev is not None:
                prev_v, prev_t = prev
                if (prev_v != chosen and (self.now - prev_t) <= 1.0
                        and prev_v in self.table.neighbors and prev_v in candidates):
                    self.sim.stats["route_oscillations"] += 1
            self.last_data_nhop[d] = (chosen, self.now)
            if confident:
                self.table.last[d] = self.now
                self.table.active[d] = self.now
            elif retry or self.now - self.cooldown.get(d, -10) >= (0.05 if self.node == p.src else 0.25):
                self.explore(d, bypass=retry)
        elif confident and self.node != p.src:
            choices = candidates[:1]
        else:
            ranked = self.choose_explore(candidates, d)
            choices = [ranked[0]]
            if p.srh.tag_split_budget > 0 and len(ranked) >= 2:
                choices.append(ranked[1])
                self.sim.stats["clone_operations"] += 1
            for v in choices:
                self.probe_counts[d, v] += 1
        split = len(choices) == 2
        for v in choices:
            branch = p.clone() if split else p
            if split:
                branch.srh.tag_split_budget -= 1
            snapshot = (branch.srh.segment_list[:], branch.srh.segments_left, branch.dst, branch.hop_limit)
            try:
                branch.advance(v)
            except ValueError as e:
                if str(e) == "srh_sl_exhausted" and self.adaptive_h:
                    self.escalate_full_depth.add(d)
                self.sim.drop(branch, str(e))
                continue
            branch.meta["hop_tx_at"] = self.now
            self.sim.send(self.node, v, branch, snapshot)

    def unreachable(self, v, p, rollback):
        if p.srh.flags == "DATA":
            self.sim.stats["data_stale_misselections"] += 1
        if not self.fast:
            self.sim.drop(p, "next_hop_unreachable_no_fast_failover")
            return
        self.table.remove(v, self.now)
        self.inc_capable_neighbors.discard(v)
        self.table.repair.add(p.srh.target)
        self.sim.stats["fast_failovers"] += 1
        if p.srh.flags not in ("DATA", "EXPLORE") or rollback is None:
            self.sim.drop(p, "next_hop_unreachable")
            return
        segments, sl, da, hl = rollback
        p.srh.segment_list, p.srh.segments_left, p.dst, p.hop_limit = segments, sl, da, hl
        if p.srh.flags == "EXPLORE":
            p.srh.tag_split_budget = 0
            candidates = self._filtered_candidates(p)
            if not candidates:
                self.sim.drop(p, "failover_no_candidate")
                return
            snapshot = (segments[:], sl, da, hl)
            try:
                p.advance(candidates[0])
            except ValueError as e:
                self.sim.drop(p, str(e))
                return
            p.meta["hop_tx_at"] = self.now
            self.sim.send(self.node, candidates[0], p, snapshot)
        else:
            self.forward(p, retry=True)


class OracleLocalRerouteRouter(Router):
    """Ideal zero-overhead live-topology shortest-path & instantaneous local-reroute upper bound."""

    def __init__(self, sim, node):
        super().__init__(sim, node)

    def tick(self):
        # Poll every 50 ms solely to release buffered source packets when connectivity appears;
        # emits zero control frames.
        self.sim.schedule(self.now + 0.05, self.tick)
        for d in list(self.pending):
            self.expire_pending(d)
            if not self.pending[d] or not self.sim.up[self.node]:
                continue
            waiting, self.pending[d] = self.pending[d], []
            for p in waiting:
                nh = self.sim.oracle_next_hop(self.node, d, p.meta.get("visited", {self.node}))
                if nh is not None:
                    self._send_hop(p, nh)
                else:
                    self.pending[d].append(p)

    def _send_hop(self, p, v):
        if p.hop_limit <= 0:
            self.sim.drop(p, "hop_limit")
            return
        visited = set(p.meta.get("visited", {p.src}))
        visited.add(self.node)
        p.meta["visited"] = visited
        rollback = (p.dst, p.hop_limit, visited.copy())
        p.dst = v
        p.hop_limit -= 1
        self.sim.send(self.node, v, p, rollback)

    def data(self, p):
        d = p.srh.target
        visited = p.meta.setdefault("visited", {self.node})
        nh = self.sim.oracle_next_hop(self.node, d, visited)
        if nh is None:
            if self.node == p.src:
                self.enqueue(p)
            else:
                self.sim.drop(p, "oracle_partitioned")
            return
        self._send_hop(p, nh)

    def receive(self, u, p):
        if p.srh.target == self.node:
            self.sim.deliver(p)
        else:
            self.data(p)

    def unreachable(self, v, p, rollback):
        if rollback is not None:
            prev_dst, prev_hl, prev_vis = rollback
            p.dst, p.hop_limit = prev_dst, prev_hl
            p.meta["visited"] = prev_vis
        self.sim.stats["oracle_local_reroutes"] += 1
        self.data(p)


class AODVLocalRepairRouter(Router):
    """Tuned reactive router with RFC 3561 §6.12 local repair, intermediate RREP & packet salvaging."""

    def __init__(self, sim, node, cfg=None):
        super().__init__(sim, node)
        cfg = cfg or {}
        self.hello_interval = cfg.get("hello_interval", 0.5)
        self.neighbor_timeout = cfg.get("neighbor_timeout", 1.6)
        self.rreq_cooldown = cfg.get("rreq_cooldown", 0.10)
        self.route_expiry_s = cfg.get("route_expiry", 4.0)
        self.local_repair_ttl = cfg.get("local_repair_ttl", 4)

        self.routes = {}        # d -> next_hop
        self.route_hops = {}    # d -> hop_count
        self.route_expiry = {}  # d -> expiry_time
        self.backups = defaultdict(dict)  # d -> {nhop: (hops, expiry)}
        self.reverse_routes = {}  # origin -> (nhop, hops, expiry)
        self.precursors = defaultdict(set)
        self.local_destinations = set()
        self.seen = set()
        self.repair_cooldown = {}

    def housekeeping(self):
        for v, t in list(self.table.neighbors.items()):
            if self.now - t > self.neighbor_timeout:
                self._purge_neighbor(v)
        if self.now - self.last_hello >= self.hello_interval - 1e-9:
            self.beacon()
            self.last_hello = self.now

    def _purge_neighbor(self, v):
        self.table.remove(v, self.now)
        for d in list(self.routes):
            self.backups[d].pop(v, None)
            if self.routes.get(d) == v:
                self._promote_backup(d)

    def _promote_backup(self, d) -> bool:
        cur_h = self.route_hops.get(d, 16)
        valid = [
            (h, exp, nh)
            for nh, (h, exp) in list(self.backups[d].items())
            if exp > self.now and nh in self.table.neighbors and h <= cur_h + 1
        ]
        if valid:
            valid.sort()
            h, exp, nh = valid[0]
            self.routes[d] = nh
            self.route_hops[d] = h
            self.route_expiry[d] = exp
            return True
        self.routes.pop(d, None)
        self.route_hops.pop(d, None)
        self.route_expiry.pop(d, None)
        return False

    def tick(self):
        super().tick()
        if not self.sim.up[self.node]:
            return
        for d in list(self.pending):
            if self.pending[d]:
                is_source_wait = any(p.src == self.node for p in self.pending[d])
                self.request(d, max_hops=16 if is_source_wait else self.local_repair_ttl)

    def request(self, d, max_hops=16, bypass=False):
        cd_map = self.cooldown if max_hops >= 16 else self.repair_cooldown
        cd_val = self.rreq_cooldown if max_hops >= 16 else 0.05
        if not bypass and self.now - cd_map.get(d, -10.0) < cd_val:
            return
        cd_map[d] = self.now
        gen = self.sim.gen()
        meta = {"origin": self.node, "target": d, "gen": gen, "hops": 0, "max_hops": max_hops}
        self.seen.add(gen)
        body = dict(meta, body_bytes=16)
        self.sim.multicast(self.node, self.control(self.node, "RREQ", body, gen))

    def install(self, d, next_hop, hops):
        if next_hop not in self.table.neighbors or next_hop == d and hops > 1:
            pass
        exp = self.now + self.route_expiry_s
        self.backups[d][next_hop] = (hops, exp)
        cur_nh = self.routes.get(d)
        cur_exp = self.route_expiry.get(d, 0.0)
        cur_h = self.route_hops.get(d, 99)
        if cur_nh is None or cur_exp <= self.now or cur_nh not in self.table.neighbors or hops <= cur_h:
            self.routes[d] = next_hop
            self.route_hops[d] = hops
            self.route_expiry[d] = exp
        self.expire_pending(d)
        if self.routes.get(d) in self.table.neighbors and self.route_expiry.get(d, 0.0) > self.now:
            waiting, self.pending[d] = self.pending[d], []
            for pkt in waiting:
                self.data(pkt)

    def _has_fresh_route(self, d) -> bool:
        if d in self.table.neighbors:
            self.routes[d] = d
            self.route_hops[d] = 1
            self.route_expiry[d] = self.now + self.route_expiry_s
            return True
        if self.route_expiry.get(d, 0.0) > self.now and self.routes.get(d) in self.table.neighbors:
            return True
        return self._promote_backup(d)

    def data(self, p):
        d = p.srh.target
        if p.src == self.node:
            self.local_destinations.add(d)
        visited = p.meta.setdefault("visited_aodv", set())
        visited.add(self.node)
        if not self._has_fresh_route(d) or self.routes[d] in visited:
            if p.src == self.node:
                self.enqueue(p)
                self.request(d, max_hops=16)
                return
            # Transit relay: attempt local repair once before giving up
            if not p.meta.get("locally_repaired"):
                p.meta["locally_repaired"] = True
                self.sim.stats["local_repairs_initiated"] += 1
                self.enqueue(p)
                self.request(d, max_hops=self.local_repair_ttl, bypass=True)
                return
            self.notify_error(d, None, self.sim.gen())
            self.sim.drop(p, "no_route_after_repair")
            return

        v = self.routes[d]
        if p.hop_limit <= 0:
            self.sim.drop(p, "hop_limit")
            return
        rollback = (p.dst, p.hop_limit, set(visited))
        p.dst = v
        p.hop_limit -= 1
        self.sim.send(self.node, v, p, rollback)

    def receive(self, u, p):
        super().receive(u, p)
        # Direct 1-hop neighbor is always a valid 1-hop route
        self.backups[u][u] = (1, self.now + self.route_expiry_s)
        mode = p.srh.flags
        if mode == "HELLO":
            for twohop_n in p.meta.get("neighbors", ()):
                if twohop_n != self.node:
                    # 2-hop neighborhood cache for fast local salvaging
                    old = self.backups[twohop_n].get(u)
                    if old is None or old[1] <= self.now or 2 <= old[0]:
                        self.backups[twohop_n][u] = (2, self.now + self.neighbor_timeout)
            return
        if mode == "DATA":
            if p.srh.target == self.node:
                self.sim.deliver(p)
            else:
                self.precursors[p.srh.target].add(u)
                self.data(p)
        elif mode == "RREQ":
            m = p.meta
            if m["gen"] in self.seen:
                return
            self.seen.add(m["gen"])
            hops = m.get("hops", 0) + 1
            self.reverse_routes[m["origin"]] = (u, hops, self.now + self.route_expiry_s)
            self.install(m["origin"], u, hops)
            max_h = m.get("max_hops", 16)
            target = m["target"]
            if self.node == target:
                reply = self.control(u, "RREP", {"origin": m["origin"], "target": target, "hops": 0, "body_bytes": 16}, m["gen"])
                self.reply_forward(reply)
            elif self._has_fresh_route(target) and self.routes[target] != u and hops + self.route_hops[target] <= 16:
                # RFC 3561 intermediate-node RREP
                rem_h = self.route_hops[target]
                reply = self.control(u, "RREP", {"origin": m["origin"], "target": target, "hops": rem_h, "body_bytes": 16}, m["gen"])
                self.precursors[target].add(u)
                self.reply_forward(reply)
            elif hops < max_h:
                body = dict(m, hops=hops, body_bytes=16)
                self.sim.multicast(self.node, self.control(self.node, "RREQ", body, m["gen"]))
        elif mode == "RREP":
            origin = p.meta["origin"]
            p.meta["hops"] += 1
            self.install(p.meta["target"], u, p.meta["hops"])
            if origin != self.node:
                rev = self.reverse_routes.get(origin)
                back = rev[0] if rev and rev[2] > self.now else None
                if back is None or not self.sim.link(self.node, back):
                    self.sim.drop(p, "rrep_reverse_unreachable")
                    return
                self.precursors[p.meta["target"]].add(back)
                self.reply_forward(p)
        elif mode == "RERR":
            d = p.meta["target"]
            if self.routes.get(d) == u:
                if not self._promote_backup(d):
                    self.notify_error(d, u, p.meta["gen"])
                    if d in self.local_destinations:
                        self.request(d, max_hops=16)

    def reply_forward(self, p):
        if p.hop_limit <= 0:
            self.sim.drop(p, "hop_limit")
            return
        p.hop_limit -= 1
        rev = self.reverse_routes.get(p.meta["origin"])
        v = rev[0] if rev and rev[2] > self.now else None
        if v is None or not self.sim.link(self.node, v):
            self.sim.drop(p, "rrep_reverse_unreachable")
            return
        p.dst = v
        self.sim.send(self.node, v, p)

    def notify_error(self, d, exclude, gen):
        for v in sorted(self.precursors[d]):
            if v != exclude and v in self.table.neighbors:
                self.sim.send(self.node, v, self.control(v, "RERR", {"target": d, "gen": gen, "body_bytes": 12}, gen))

    def unreachable(self, v, p, rollback):
        self._purge_neighbor(v)
        if p.srh.flags != "DATA":
            self.sim.drop(p, "next_hop_unreachable")
            return
        d = p.srh.target
        if rollback is not None:
            prev_dst, prev_hl, prev_vis = rollback
            p.dst, p.hop_limit = prev_dst, prev_hl
            p.meta["visited_aodv"] = prev_vis
        visited = p.meta.get("visited_aodv", {self.node})
        # 1. Try immediate local packet salvaging via cached loop-free backup route
        if self._has_fresh_route(d) and self.routes[d] not in visited:
            self.sim.stats["local_salvages"] += 1
            self.data(p)
            return
        # 2. Buffer locally & launch TTL-bounded local repair RREQ
        if self.node == p.src:
            self.enqueue(p)
            self.request(d, max_hops=16, bypass=True)
            return
        if not p.meta.get("locally_repaired"):
            p.meta["locally_repaired"] = True
            self.sim.stats["local_repairs_initiated"] += 1
            self.enqueue(p)
            self.request(d, max_hops=self.local_repair_ttl, bypass=True)
            return
        self.notify_error(d, v, self.sim.gen())
        self.sim.drop(p, "next_hop_unreachable")


class TunableLinkStateRouter(LinkStateRouter):
    """Parameterized OSPF-SRv6 / OLSR-L3 for R1-2 hyperparameter sweeps."""

    def __init__(self, sim, node, olsr=False, cfg=None):
        super().__init__(sim, node, olsr=olsr)
        cfg = cfg or {}
        self.hello_interval = cfg.get("hello_interval", 1.0)
        self.neighbor_timeout = cfg.get("neighbor_timeout", 3.2 * self.hello_interval)
        self.lsa_interval = cfg.get("lsa_interval", 2.0)
        self.spf_cache_s = cfg.get("spf_cache_s", min(1.0, 0.5 * self.lsa_interval))
        self.ls_max_age = cfg.get("ls_max_age", 3.1 * self.lsa_interval)

    def housekeeping(self):
        for v, t in list(self.table.neighbors.items()):
            if self.now - t > self.neighbor_timeout:
                self.table.remove(v, self.now)
        if self.now - self.last_hello >= self.hello_interval - 1e-9:
            self.beacon()
            self.last_hello = self.now

    def tick(self):
        # Schedule tick at min(0.25, hello_interval/2) so sub-second timers fire accurately
        step = min(0.25, 0.5 * self.hello_interval, 0.5 * self.lsa_interval)
        self.sim.schedule(self.now + step, self.tick)
        for d in list(self.pending):
            self.expire_pending(d)
        if not self.sim.up[self.node]:
            return
        self.housekeeping()
        if self.now - self.last_lsa >= self.lsa_interval - 1e-9:
            self.last_lsa = self.now
            self.seq += 1
            meta = {"origin": self.node, "seq": self.seq, "adj": tuple(self.table.neighbors), "born": self.now}
            self.install(meta)
            self.flood_seen.add((self.node, self.seq))
            self.flood(meta, None)

    def tree(self, start, avoid=None, reverse=False):
        if self.now - self.cache_at >= self.spf_cache_s:
            self.tree_cache.clear()
            self.cache_at = self.now
            self.adjacency = {
                u: adj for u, (adj, born) in self.database.items()
                if self.now - born <= self.ls_max_age
            }
            self.adjacency[self.node] = tuple(self.table.neighbors)
            back = {}
            for u, neighbors in self.adjacency.items():
                for v in neighbors:
                    back.setdefault(v, []).append(u)
            self.reverse_adjacency = back
        key = (start, avoid, reverse)
        if key not in self.tree_cache:
            graph = self.reverse_adjacency if reverse else self.adjacency
            parent, queue = {start: None}, deque([start])
            while queue:
                u = queue.popleft()
                for v in graph.get(u, ()):
                    if v not in parent and v != avoid:
                        parent[v] = u
                        queue.append(v)
            self.tree_cache[key] = parent
            self.sim.stats["spf_tree_builds"] += 1
        return self.tree_cache[key]


class TunableReactiveRouter(ReactiveRouter):
    """Parameterized AODV-L3 / AntHocNet-L3 for R1-2 hyperparameter sweeps."""

    def __init__(self, sim, node, ant=False, cfg=None):
        super().__init__(sim, node, ant=ant)
        cfg = cfg or {}
        self.hello_interval = cfg.get("hello_interval", 1.0)
        self.neighbor_timeout = cfg.get("neighbor_timeout", 3.2 * self.hello_interval)
        self.rreq_cooldown = cfg.get("rreq_cooldown", 0.5)
        self.route_expiry_s = cfg.get("route_expiry", 8.0)
        self.proactive_interval = cfg.get("proactive_interval", 2.0)
        self.evap = cfg.get("evap", 0.9)

    def housekeeping(self):
        for v, t in list(self.table.neighbors.items()):
            if self.now - t > self.neighbor_timeout:
                self.table.remove(v, self.now)
        if self.now - self.last_hello >= self.hello_interval - 1e-9:
            self.beacon()
            self.last_hello = self.now

    def tick(self):
        step = min(0.25, max(0.05, self.rreq_cooldown))
        self.sim.schedule(self.now + step, self.tick)
        for d in list(self.pending):
            self.expire_pending(d)
        if not self.sim.up[self.node]:
            return
        self.housekeeping()
        for d in list(self.pending):
            if self.pending[d]:
                self.request(d)
        if self.ant and self.now - self.last_proactive >= self.proactive_interval:
            self.last_proactive = self.now
            for d in sorted(self.routes):
                if self.route_expiry.get(d, 0) > self.now:
                    self.request(d, proactive=True)
            for v in sorted(self.table.neighbors):
                hints = {d: max(w.values()) for d, w in self.pheromone.items() if w}
                if hints:
                    self.sim.send(self.node, v, self.control(v, "DIFFUSE", {"hints": hints, "body_bytes": 8 * len(hints)}))
            for w in self.pheromone.values():
                for v in w:
                    w[v] *= self.evap

    def request(self, d, proactive=False):
        if self.now - self.cooldown.get(d, -10) < self.rreq_cooldown:
            return
        self.cooldown[d] = self.now
        gen = self.sim.gen()
        meta = {"origin": self.node, "target": d, "gen": gen, "proactive": proactive, "hops": 0}
        if self.ant:
            meta["path"] = [self.node]
        self.seen.add(gen)
        self.flood_request(meta, None)

    def install(self, d, next_hop, hops):
        self.routes[d] = next_hop
        self.route_expiry[d] = self.now + self.route_expiry_s
        if self.ant:
            w = self.pheromone[d]
            for v in w:
                w[v] *= 0.7
            w[next_hop] = w.get(next_hop, 0) + 0.3 / max(1, hops)
        self.expire_pending(d)
        waiting, self.pending[d] = self.pending[d], []
        for data in waiting:
            self.data(data)


class TunableQRouter(QRouter):
    """Parameterized Q-Routing-L3 supporting learning rate, exploration & beacon Q-bootstrap."""

    def __init__(self, sim, node, cfg=None):
        super().__init__(sim, node)
        cfg = cfg or {}
        self.eta = cfg.get("eta", 0.3)
        self.eps = cfg.get("eps", 0.1)
        self.q_init = cfg.get("q_init", 0.01)
        self.beacon_q = cfg.get("beacon_q", False)
        self.hello_interval = cfg.get("hello_interval", 1.0)
        self.neighbor_timeout = cfg.get("neighbor_timeout", 3.2 * self.hello_interval)

    def beacon(self):
        if not self.beacon_q:
            return super().beacon()
        q_summary = {d: self.best(d) for d in self.q if self.q[d]}
        q_summary[self.node] = 0.0
        body_bytes = 4 * len(self.table.neighbors) + 6 * len(q_summary)
        p = self.control(self.node, "HELLO", {"neighbors": tuple(self.table.neighbors), "q_min": q_summary, "body_bytes": body_bytes})
        self.sim.multicast(self.node, p)

    def housekeeping(self):
        for v, t in list(self.table.neighbors.items()):
            if self.now - t > self.neighbor_timeout:
                self.table.remove(v, self.now)
                for w in self.q.values():
                    w.pop(v, None)
        if self.now - self.last_hello >= self.hello_interval - 1e-9:
            self.beacon()
            self.last_hello = self.now

    def best(self, d):
        if d == self.node:
            return 0.0
        if d in self.table.neighbors:
            return 0.0005
        if not self.table.neighbors:
            return 0.1
        return min(self.q[d].get(v, self.q_init) for v in self.table.neighbors)

    def data(self, p):
        d = p.srh.target
        c = self.table.candidates(p, self.now)
        if not c:
            self.sim.drop(p, "no_candidate")
            return
        if d in c:
            v = d
        else:
            c.sort(key=lambda x: (self.q[d].get(x, self.q_init), x))
            v = self.sim.rng.choice(c) if self.sim.rng.random() < self.eps else c[0]
        p.meta["q_sent"] = self.now
        snapshot = (p.srh.segment_list[:], p.srh.segments_left, p.dst, p.hop_limit)
        try:
            p.advance(v)
        except ValueError as e:
            self.sim.drop(p, str(e))
            return
        self.sim.send(self.node, v, p, snapshot)

    def receive(self, u, p):
        Router.receive(self, u, p)
        self.q[u][u] = 0.0005
        if p.srh.flags == "HELLO" and self.beacon_q:
            for d, est in p.meta.get("q_min", {}).items():
                if d != self.node:
                    old = self.q[d].get(u, self.q_init)
                    self.q[d][u] = (1 - self.eta) * old + self.eta * (0.0005 + est)
            return
        if p.srh.flags == "DATA":
            d = p.srh.target
            feedback = self.control(u, "QFEEDBACK", {"target": d, "estimate": self.best(d), "delay": self.now - p.meta["q_sent"], "body_bytes": 20})
            self.sim.send(self.node, u, feedback)
            if d == self.node:
                self.sim.deliver(p)
            else:
                self.data(p)
        elif p.srh.flags == "QFEEDBACK":
            d = p.meta["target"]
            old = self.q[d].get(u, self.q_init)
            self.q[d][u] = (1 - self.eta) * old + self.eta * (p.meta["delay"] + p.meta["estimate"])


class QFANETRouter(Router):
    """Q-FANET modern Q-learning+ FANET routing baseline (da Costa et al., Computer Networks 2021).

    Implements GNSS-free Q-FANET mechanisms under identical topological and link-quality
    observability as INC-SRv6:
    - Q-learning+ finite-window sample history (recent K=5 observations weighted linearly by recency)
      to discard obsolete Q-values rapidly under high-speed 3D UAV mobility;
    - Channel-quality (SINR / passive RSSI fade-margin) and one-hop delay reward shaping & filtering;
    - Periodic neighbor Q-value summary beacons (0.5 s HELLO) plus per-packet one-hop QFEEDBACK;
    - Immediate link-failure penalty and local rerouting across surviving loop-free neighbors.
    """

    def __init__(self, sim, node, cfg=None):
        super().__init__(sim, node)
        cfg = cfg or {}
        self.alpha = cfg.get("alpha", 0.60)
        self.gamma = cfg.get("gamma", 0.85)
        self.eps = cfg.get("eps", 0.05)
        self.q_init = cfg.get("q_init", 0.0)
        self.window_k = cfg.get("window_k", 5)
        self.hello_interval = cfg.get("hello_interval", 1.00)
        self.neighbor_timeout = cfg.get("neighbor_timeout", 3.2 * self.hello_interval)
        self.q_hist = defaultdict(dict)  # dest -> {neighbor: deque(maxlen=K)}
        self.q_cache = defaultdict(dict)  # dest -> {neighbor: float}
        self.sinr_margin_db = {}  # neighbor -> latest passive fade margin (dB)
        self.hop_delay_s = {}  # neighbor -> EWMA one-hop frame delay (s)
        self.active_dests = set()  # destinations observed via traffic or neighbor Q-summaries
        self.seen_pkts = {}  # (src, data_id) -> [last_nhop, tried_set, timestamp]

    def _record_link_metrics(self, u, hop_delay=None):
        dist = max(1.0, self.sim.topology.distance(u, self.node, self.now))
        rssi_dbm = -40.0 - 20.0 * math.log10(dist)
        self.sinr_margin_db[u] = max(0.0, rssi_dbm - (-86.85))
        if hop_delay is not None and hop_delay >= 0.0:
            prev_d = self.hop_delay_s.get(u, hop_delay)
            self.hop_delay_s[u] = 0.5 * prev_d + 0.5 * hop_delay

    def sinr_factor(self, v) -> float:
        margin = self.sinr_margin_db.get(v, 6.0)
        return 0.15 if margin <= 1.5 else (1.0 if margin >= 10.0 else margin * 0.1)

    def delay_factor(self, v) -> float:
        d_s = self.hop_delay_s.get(v, 0.0005)
        return 1.0 / (1.0 + d_s * 200.0)

    def q_val(self, d, v) -> float:
        if v == d:
            return 1.0
        cmap = self.q_cache.get(d)
        return cmap.get(v, self.q_init) if cmap else self.q_init

    def _push_q_sample(self, d, v, target_q: float):
        q_clamped = 0.0 if target_q <= 0.0 else (1.0 if target_q >= 1.0 else target_q)
        d_cache = self.q_cache[d]
        d_hist = self.q_hist[d]
        hist = d_hist.get(v)
        if hist is None:
            if q_clamped <= 1e-4:
                return
            hist = deque(maxlen=self.window_k)
            d_hist[v] = hist
        elif len(hist) == self.window_k and abs(q_clamped - d_cache.get(v, 0.0)) < 0.004:
            return
        hist.append(q_clamped)
        k = len(hist)
        if k == 5:
            d_cache[v] = (hist[0] + 2.0 * hist[1] + 3.0 * hist[2] + 4.0 * hist[3] + 5.0 * hist[4]) / 15.0
        elif k == 3:
            d_cache[v] = (hist[0] + 2.0 * hist[1] + 3.0 * hist[2]) / 6.0
        else:
            num = 0.0
            for idx, val in enumerate(hist, 1):
                num += idx * val
            d_cache[v] = num / (0.5 * k * (k + 1))

    def _update_q_fast(self, d, v, downstream_best: float, gamma_psi: float):
        cmap = self.q_cache.get(d)
        old_q = cmap.get(v, self.q_init) if cmap else self.q_init
        if v == d:
            sample = 1.0
        elif downstream_best <= 1e-4:
            if old_q <= 1e-4:
                return
            sample = (1.0 - self.alpha) * old_q
        else:
            sample = (1.0 - self.alpha) * old_q + self.alpha * (gamma_psi * downstream_best)
        self._push_q_sample(d, v, sample)

    def best_q(self, d) -> float:
        if d == self.node or d in self.table.neighbors:
            return 1.0
        cmap = self.q_cache.get(d)
        if not cmap:
            return 0.0
        best = 0.0
        nbs = self.table.neighbors
        for v, val in cmap.items():
            if v in nbs and val > best:
                best = val
        return best

    def _purge_neighbor(self, v):
        self.table.remove(v, self.now)
        self.sinr_margin_db.pop(v, None)
        self.hop_delay_s.pop(v, None)
        for d in list(self.q_hist):
            self.q_hist[d].pop(v, None)
            self.q_cache[d].pop(v, None)

    def beacon(self):
        q_summary = {}
        for d in list(self.active_dests):
            best = self.best_q(d)
            if best > 0.02:
                q_summary[d] = best
        if self.node in self.active_dests:
            q_summary[self.node] = 1.0
        body_bytes = 4 * len(self.table.neighbors) + 6 * len(q_summary)
        p = self.control(
            self.node,
            "HELLO",
            {"neighbors": tuple(self.table.neighbors), "q_max": q_summary, "body_bytes": body_bytes},
        )
        self.sim.multicast(self.node, p)

    def housekeeping(self):
        for v, t in list(self.table.neighbors.items()):
            if self.now - t > self.neighbor_timeout:
                self._purge_neighbor(v)
        if len(self.seen_pkts) > 512:
            cutoff = self.now - 2.0
            self.seen_pkts = {k: v for k, v in self.seen_pkts.items() if v[2] >= cutoff}
        if self.now - self.last_hello >= self.hello_interval - 1e-9:
            self.beacon()
            self.last_hello = self.now

    def data(self, p, prev_hop=None):
        d = p.srh.target
        self.active_dests.add(d)
        if p.hop_limit <= 0:
            self.sim.drop(p, "hop_limit")
            return
        pkey = (p.src, p.data_id)
        rec = self.seen_pkts.get(pkey)
        if rec is not None:
            # Multi-hop routing loop detected locally without SRH path vector: apply Q-FANET loop penalty
            last_nh, tried, _ = rec
            if last_nh is not None:
                self._push_q_sample(d, last_nh, 0.0)
            rec[2] = self.now
        else:
            tried = set()
            if prev_hop is not None:
                tried.add(prev_hop)
            rec = [None, tried, self.now]
            self.seen_pkts[pkey] = rec

        if prev_hop is not None:
            tried.add(prev_hop)
        c = [v for v in self.table.neighbors if v not in tried]
        if not c:
            # Fallback to split-horizon only if all neighbors were tried
            c = [v for v in self.table.neighbors if v != prev_hop]
            if not c:
                self.sim.drop(p, "no_candidate")
                return
        if d in self.table.neighbors:
            v = d
        else:
            cmap = self.q_cache.get(d)
            if cmap and any(cmap.get(x, 0.0) > 1e-3 for x in c):
                c.sort(
                    key=lambda x: (
                        -(cmap.get(x, 0.0) * (0.75 + 0.25 * self.sinr_factor(x) * self.delay_factor(x))),
                        x,
                    )
                )
                v = self.sim.rng.choice(c) if (len(c) > 1 and self.sim.rng.random() < self.eps) else c[0]
            else:
                # Unexplored destination: prefer high-SINR low-delay links with random tie-break
                c.sort(key=lambda x: (-(self.sinr_factor(x) * self.delay_factor(x)), self.sim.rng.random()))
                v = c[0]
        rec[0] = v
        tried.add(v)
        p.meta["q_sent"] = self.now
        p.dst = v
        p.hop_limit -= 1
        self.sim.send(self.node, v, p)

    def receive(self, u, p):
        hop_d = (self.now - p.meta["q_sent"]) if "q_sent" in p.meta else None
        self._record_link_metrics(u, hop_d)
        super().receive(u, p)
        mode = p.srh.flags
        gamma_psi = self.gamma * (0.70 + 0.30 * self.sinr_factor(u) * self.delay_factor(u))
        if mode == "HELLO":
            for twohop in p.meta.get("neighbors", ()):
                if twohop in self.active_dests and twohop != self.node:
                    self._update_q_fast(twohop, u, 1.0, gamma_psi)
            for d, est in p.meta.get("q_max", {}).items():
                if d != self.node:
                    self.active_dests.add(d)
                    self._update_q_fast(d, u, est, gamma_psi)
            return
        if mode == "DATA":
            d = p.srh.target
            self.active_dests.add(d)
            if d == self.node:
                est_d = 1.0
            else:
                est_d = self.best_q(d)
            feedback = self.control(
                u,
                "QFEEDBACK",
                {
                    "target": d,
                    "estimate": est_d,
                    "delay": hop_d if hop_d is not None else 0.0005,
                    "body_bytes": 20,
                },
            )
            feedback.meta["q_sent"] = self.now
            self.sim.send(self.node, u, feedback)
            if d == self.node:
                self.sim.deliver(p)
            else:
                self.data(p, prev_hop=u)
        elif mode == "QFEEDBACK":
            d = p.meta["target"]
            self.active_dests.add(d)
            self._record_link_metrics(u, p.meta.get("delay"))
            gamma_psi_fb = self.gamma * (0.70 + 0.30 * self.sinr_factor(u) * self.delay_factor(u))
            self._update_q_fast(d, u, p.meta["estimate"], gamma_psi_fb)

    def unreachable(self, v, p, rollback):
        self._purge_neighbor(v)
        self.sim.drop(p, "next_hop_unreachable")


class LegacySRv6EndRouter(Router):
    """Non-INC router for brownfield mixed deployment tests (Section VI Standards Compliance).

    - legacy_mode == 'ipv6_transit': plain IPv6 underlay router (forwards transparently toward
      IPv6.DA without touching SRH, per RFC 8200 §4.4 & RFC 8754 §4.2).
    - legacy_mode == 'srv6_static_end': RFC 8754 End router that does NOT advertise inc_capable;
      if mistakenly addressed at IPv6.DA with unpopulated SegmentList[SL-1] == None, drops packet
      with 'legacy_end_null_sid'.
    """

    def __init__(self, sim, node, legacy_mode="srv6_static_end"):
        super().__init__(sim, node)
        self.legacy_mode = legacy_mode

    def beacon(self):
        p = self.control(
            self.node,
            "HELLO",
            {
                "neighbors": tuple(self.table.neighbors),
                "inc_capable": False,
                "body_bytes": 4 * len(self.table.neighbors),
            },
        )
        self.sim.multicast(self.node, p)

    def receive(self, u, p):
        super().receive(u, p)
        if p.srh.flags == "HELLO":
            return
        if self.node == p.srh.target:
            if p.srh.flags == "DATA":
                self.sim.deliver(p)
            return
        if p.dst != self.node:
            # RFC 8200 §4.4: transit IPv6 node not equal to IPv6.DA never inspects Routing Header
            nh = self.sim.oracle_next_hop(self.node, p.dst, {self.node, u})
            if nh is None:
                self.sim.drop(p, "underlay_unreachable")
            else:
                p.hop_limit -= 1
                if p.hop_limit <= 0:
                    self.sim.drop(p, "hop_limit")
                else:
                    self.sim.send(self.node, nh, p)
            return
        # Addressed as active SRv6 segment endpoint (IPv6.DA == self.node)
        if p.srh.segments_left == 0:
            self.sim.drop(p, "legacy_end_sl_zero_non_target")
            return
        next_sid = p.srh.segment_list[p.srh.segments_left - 1]
        if next_sid is None:
            self.sim.drop(p, "legacy_end_null_sid")
            return
        p.srh.segments_left -= 1
        p.dst = next_sid
        p.hop_limit -= 1
        if p.hop_limit <= 0:
            self.sim.drop(p, "hop_limit")
            return
        self.sim.send(self.node, p.dst, p)


class SimulationR1(Simulation):
    """Extended L3 simulation engine supporting R1 comparators, payload sizes & wire modes."""

    def __init__(self, topology, protocol="INC-SRv6", duration=40.0, drain=10.0,
                 payload_bytes=512, wire_mode="compacted", cfg=None, legacy_nodes=None):
        self.topology, self.protocol = topology, protocol
        self.cfg = cfg or {}
        self.payload_bytes = payload_bytes
        self.wire_mode = wire_mode  # 'compacted' | 'prealloc_128' | 'csid_rfc9800'
        self.legacy_nodes = dict(legacy_nodes or {})
        self.has_legacy_routers = bool(self.legacy_nodes)

        self.n, self.duration, self.horizon = topology.n, duration, duration + drain
        self.now, self.serial, self.generation = 0.0, itertools.count(), 0
        self.events, self.graph = [], [set() for _ in range(self.n)]
        self.up = [True] * self.n
        self.queues = defaultdict(deque)
        self.rng = random.Random(topology.seed + 713)
        self.stride = 4 if protocol.endswith("uSID") else 16
        self.stats, self.drops = Counter(), Counter()
        self.generated, self.delivered, self.latencies = {}, {}, []
        self.bins = defaultdict(lambda: [0, 0])
        self._oracle_dist_cache = {}
        self._graph_epoch = 0
        self.routers = self._build_routers(protocol)

    def _build_routers(self, protocol):
        routers = []
        for u in range(self.n):
            if u in self.legacy_nodes:
                routers.append(LegacySRv6EndRouter(self, u, self.legacy_nodes[u]))
            elif protocol == "Oracle-LocalReroute":
                routers.append(OracleLocalRerouteRouter(self, u))
            elif protocol == "AODV-LocalRepair":
                routers.append(AODVLocalRepairRouter(self, u, self.cfg))
            elif protocol.startswith("INC-SRv6"):
                routers.append(INCRouterR1(self, u, protocol, self.cfg))
            elif protocol in ("OSPF-SRv6", "OLSR-L3"):
                routers.append(TunableLinkStateRouter(self, u, olsr=(protocol == "OLSR-L3"), cfg=self.cfg))
            elif protocol in ("AODV-L3", "AntHocNet-L3"):
                routers.append(TunableReactiveRouter(self, u, ant=(protocol == "AntHocNet-L3"), cfg=self.cfg))
            elif protocol == "Q-Routing-L3":
                routers.append(TunableQRouter(self, u, cfg=self.cfg))
            elif protocol == "Q-FANET":
                routers.append(QFANETRouter(self, u, cfg=self.cfg))
            else:
                raise ValueError(f"Unknown protocol: {protocol}")
        return routers

    def geometry(self, active, u, v):
        self._graph_epoch += 1
        super().geometry(active, u, v)

    def failure(self, active, u):
        self._graph_epoch += 1
        super().failure(active, u)

    def oracle_dist_map(self, target):
        key = (self._graph_epoch, target)
        cached = self._oracle_dist_cache.get(key)
        if cached is not None:
            return cached
        # Prune stale epochs to keep memory small
        if len(self._oracle_dist_cache) > 512:
            self._oracle_dist_cache.clear()
        if not self.up[target]:
            self._oracle_dist_cache[key] = {}
            return {}
        dist = {target: 0}
        q = deque([target])
        while q:
            cur = q.popleft()
            nd = dist[cur] + 1
            for nb in self.graph[cur]:
                if self.up[nb] and nb not in dist:
                    dist[nb] = nd
                    q.append(nb)
        self._oracle_dist_cache[key] = dist
        return dist

    def oracle_next_hop(self, u, target, visited):
        if not self.up[u] or not self.up[target]:
            return None
        if target in self.graph[u]:
            return target
        dmap = self.oracle_dist_map(target)
        if not dmap:
            return None
        candidates = [
            (dmap[v], v)
            for v in self.graph[u]
            if self.up[v] and v not in visited and v in dmap
        ]
        if not candidates:
            return None
        candidates.sort()
        return candidates[0][1]

    def packet_size(self, p: Packet) -> int:
        if self.wire_mode == "prealloc_128":
            return prealloc_128b_wire_bytes(p)
        if self.wire_mode == "csid_rfc9800":
            return csid_carrier_wire_bytes(p, preallocated=True)
        return p.wire_bytes(self.stride)

    def dequeue_multicast(self, u):
        q = self.queues[u, None]
        if not q:
            return
        p, _ = q[0]
        if self.up[u]:
            size = self.packet_size(p)
            self.stats["control_tx_packets"] += 1
            self.stats["control_tx_bytes"] += size
            self.stats["multicast_tx_packets"] += 1
            serial = size * 8 / 10e6
            for v in sorted(self.graph[u]):
                if self.up[v]:
                    prop = self.topology.distance(u, v, self.now) / 3e8
                    self.schedule(self.now + serial + prop, self.arrive, u, v, p.clone())
        else:
            serial = 0.0
            self.drop(p, "node_down")
        self.schedule(self.now + serial, self.complete_multicast, u)

    def dequeue(self, u, v):
        q = self.queues[u, v]
        if not q:
            return
        p, rollback = q[0]
        if not self.link(u, v):
            q.popleft()
            self.stats["egress_unreachable"] += 1
            self.routers[u].unreachable(v, p, rollback)
            if q:
                self.schedule(self.now + 20e-6, self.dequeue, u, v)
            return
        size = self.packet_size(p)
        mode = "data" if p.srh.flags == "DATA" else "control"
        self.stats[mode + "_tx_packets"] += 1
        self.stats[mode + "_tx_bytes"] += size
        if mode == "data":
            self.stats["data_tx_prealloc128_bytes"] += prealloc_128b_wire_bytes(p)
            self.stats["data_tx_csid_rfc9800_bytes"] += csid_carrier_wire_bytes(p, preallocated=True)
        else:
            self.stats["control_tx_prealloc128_bytes"] += prealloc_128b_wire_bytes(p)
            self.stats["control_tx_csid_rfc9800_bytes"] += csid_carrier_wire_bytes(p, preallocated=True)
        serial = size * 8 / 10e6
        prop = self.topology.distance(u, v, self.now) / 3e8
        self.schedule(self.now + serial + prop, self.arrive, u, v, p)
        self.schedule(self.now + serial, self.complete, u, v)

    def generate(self, s, d, ident):
        self.generated[ident] = (self.now, s, d)
        self.bins[int(self.now)][0] += 1
        if self.protocol == "Oracle-LocalReroute":
            if s in self.oracle_dist_map(d):
                self.stats["born_topologically_connected"] += 1
        p = Packet.originate(s, d, "DATA", self.gen(), payload=self.payload_bytes, data_id=ident, born=self.now)
        if self.up[s]:
            self.routers[s].data(p)
        else:
            self.drop(p, "source_down")
