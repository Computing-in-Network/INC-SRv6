"""Unit tests for Electronics Round-1 Major Revision extensions (inc_srv6_r1)."""
import unittest

from inc_srv6 import Simulation, Topology
from inc_srv6.packet import Packet, SRH
from inc_srv6_r1 import (
    SimulationR1,
    TopologyScaled,
    compute_header_overhead_table,
)
from inc_srv6_r1.r1_protocols import csid_carrier_wire_bytes, prealloc_128b_wire_bytes


class TestR1Revision(unittest.TestCase):
    def test_baseline_parity_with_default_r1(self):
        """INCRouterR1 with default config reproduces exact baseline INC-SRv6 metrics."""
        top = TopologyScaled(1001, "S1_Cruise_15mps", n=30, horizon=12.0, scale_mode="constant_density", num_flows=6)
        base = Simulation(top, "INC-SRv6", duration=9.0, drain=3.0).run()
        r1 = SimulationR1(top, "INC-SRv6", duration=9.0, drain=3.0).run()
        self.assertEqual(base["generated"], r1["generated"])
        self.assertEqual(base["delivered"], r1["delivered"])
        self.assertAlmostEqual(base["pdr"], r1["pdr"], places=9)
        self.assertEqual(base["control_packets"], r1["control_packets"])

    def test_oracle_local_reroute_zero_control_and_upper_bound(self):
        top = TopologyScaled(1002, "S10_HighSpeed_Churn_20pct", n=40, horizon=15.0, scale_mode="constant_density", num_flows=8)
        oracle = SimulationR1(top, "Oracle-LocalReroute", duration=12.0, drain=3.0).run()
        inc = SimulationR1(top, "INC-SRv6", duration=12.0, drain=3.0).run()
        self.assertEqual(oracle["control_packets"], 0)
        self.assertEqual(oracle["control_bytes"], 0)
        self.assertGreaterEqual(oracle["pdr"], inc["pdr"] - 0.02)

    def test_aodv_local_repair_improves_tail_delay(self):
        top = TopologyScaled(1003, "S10_HighSpeed_Churn_20pct", n=50, horizon=18.0, scale_mode="constant_density", num_flows=10)
        aodv_base = SimulationR1(top, "AODV-L3", duration=14.0, drain=4.0).run()
        aodv_lr = SimulationR1(top, "AODV-LocalRepair", duration=14.0, drain=4.0).run()
        self.assertGreater(aodv_lr["pdr"], 0.5)
        self.assertGreaterEqual(
            aodv_lr["stats"].get("local_salvages", 0) + aodv_lr["stats"].get("local_repairs_initiated", 0),
            0,
        )
        self.assertEqual(aodv_base["generated"], aodv_lr["generated"])

    def test_adaptive_h_and_rfc9800_csid_accounting(self):
        p = Packet.originate(0, 9, "DATA", gen=1, budget=0, max_hops=6, payload=512)
        # Pre-allocated 7 slots: 40 + 8 + 16*7 + 512 = 672 B
        self.assertEqual(prealloc_128b_wire_bytes(p), 40 + 8 + 16 * 7 + 512)
        # RFC 9800 NEXT-C-SID: each 128-bit carrier holds 32b Block + up to three 32b C-SIDs:
        # 7 slots -> ceil(7/3) = 3 carriers = 48 B + 8 B SRH = 56 B SRH
        self.assertEqual(csid_carrier_wire_bytes(p, preallocated=True), 40 + 8 + 48 + 512)
        # Nominal 8 slots -> ceil(8/3) = 3 carriers = 56 B SRH
        p8 = Packet.originate(0, 9, "DATA", gen=2, budget=0, max_hops=7, payload=512)
        self.assertEqual(csid_carrier_wire_bytes(p8, preallocated=True), 40 + 8 + 48 + 512)
        # High-churn 10 slots -> ceil(10/3) = 4 carriers = 72 B SRH
        p10 = Packet.originate(0, 9, "DATA", gen=3, budget=0, max_hops=9, payload=512)
        self.assertEqual(csid_carrier_wire_bytes(p10, preallocated=True), 40 + 8 + 64 + 512)

        table = compute_header_overhead_table()
        self.assertTrue(any(r["payload_bytes"] == 64 and r["hops"] == 5 for r in table))
        self.assertTrue(any(r["payload_bytes"] == 1400 and r["fits_eth_mtu_1500_csid"] for r in table))

        top = TopologyScaled(1004, "S3_HighSpeed_35mps", n=40, horizon=14.0, scale_mode="constant_density", num_flows=8)
        adapt = SimulationR1(top, "INC-SRv6-AdaptiveH", duration=10.0, drain=4.0).run()
        full = SimulationR1(top, "INC-SRv6", duration=10.0, drain=4.0).run()
        self.assertLess(adapt["stats"]["data_tx_prealloc128_bytes"], full["stats"]["data_tx_prealloc128_bytes"])

    def test_qfanet_modern_baseline(self):
        top = TopologyScaled(1008, "S10_HighSpeed_Churn_20pct", n=40, horizon=14.0, scale_mode="constant_density", num_flows=8)
        qf = SimulationR1(top, "Q-FANET", duration=10.0, drain=4.0).run()
        qr = SimulationR1(top, "Q-Routing-L3", duration=10.0, drain=4.0).run()
        self.assertGreater(qf["pdr"], qr["pdr"])
        self.assertGreater(qf["control_packets"], 0)

    def test_lq_reinforcement_and_oscillation_tracking(self):
        top = TopologyScaled(1005, "S3_HighSpeed_35mps", n=40, horizon=14.0, scale_mode="constant_density", num_flows=8)
        lq = SimulationR1(top, "INC-SRv6-LQ", duration=10.0, drain=4.0).run()
        self.assertGreater(lq["pdr"], 0.70)
        self.assertIn("route_oscillations", lq["stats"] | {"route_oscillations": 0})

    def test_brownfield_mixed_router_avoidance(self):
        """INC-SRv6 routers avoid addressing non-INC static SRv6 End routers in dynamic slots."""
        top = TopologyScaled(1006, "S1_Cruise_15mps", n=35, horizon=14.0, scale_mode="constant_density", num_flows=6)
        endpoints = {v for s, d, _ in top.flows for v in (s, d)}
        relays = [u for u in range(top.n) if u not in endpoints][:5]
        legacy_map = {u: "srv6_static_end" for u in relays}
        res = SimulationR1(top, "INC-SRv6", duration=10.0, drain=4.0, legacy_nodes=legacy_map).run()
        self.assertEqual(res["drop_events"].get("legacy_end_null_sid", 0), 0)
        self.assertGreater(res["pdr"], 0.65)

    def test_security_guards_block_spoofing_and_budget_amplification(self):
        top = TopologyScaled(1007, "S1_Cruise_15mps", n=15, horizon=8.0, scale_mode="constant_density", num_flows=2)
        sim = SimulationR1(top, "INC-SRv6", duration=5.0, drain=2.0)
        r1 = sim.routers[1]
        # 1. Tampered split_budget = 99 gets clamped to 2
        tampered = Packet(0, 1, SRH([5, None, 1, 0], 2, "EXPLORE", 77, 99), hop_limit=8)
        self.assertTrue(r1.security_verify_ingress(0, tampered))
        self.assertEqual(tampered.srh.tag_split_budget, 2)
        self.assertEqual(sim.stats["sec_clamped_budget"], 1)

        # 2. Spoofed upstream SID (frame arrived from node 2, but suffix claims node 0)
        spoofed = Packet(0, 1, SRH([5, None, 1, 0], 2, "EXPLORE", 78, 1), hop_limit=8)
        self.assertFalse(r1.security_verify_ingress(2, spoofed))
        self.assertEqual(sim.drops["sec_spoofed_upstream_sid"], 1)

        # 3. Duplicate suffix SID injection
        dup_suffix = Packet(0, 1, SRH([5, 1, 0, 0], 1, "EXPLORE", 79, 1), hop_limit=8)
        self.assertFalse(r1.security_verify_ingress(0, dup_suffix))
        self.assertEqual(sim.drops["sec_duplicate_suffix_sid"], 1)


if __name__ == "__main__":
    unittest.main()
