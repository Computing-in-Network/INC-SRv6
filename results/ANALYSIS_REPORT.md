# INC-SRv6 pure-L3 engineering analysis

## Execution and reproducibility

Host: `SCIserver`; Python 3.10.13; workers: 44; source SHA-256: `eddfbaba3876af417eb8af6c0d53fb98689665f08ae6a62a5f452b5adf582331`.
Completed 1100 protocol runs across 10 scenarios and seeds [1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 1009, 1010]. Campaign wall time: 2693.4 s.

The experiment models 200 UAVs in 1500 × 1500 × 300 m, 220 m contacts, exact quadratic contact boundaries on piecewise-linear waypoint legs, 40 s offered traffic and a 10 s drain. Forty fixed endpoint CBR flows emit 512-byte payloads at 8 packets/s, starting uniformly in [2,4] s. Each directed interface has a 10 Mbps FIFO with a capacity of 128 packets (including an in-service packet), 20 µs processing per transmission and geometric propagation. Both enqueue and dequeue check L3 reachability; an in-flight packet also needs an active contact at arrival. There is no MAC, radio interference, retransmission or transport feedback.

All protocols use identical geometry, failures, flow pairs and start times for a given seed. Routing has no access to future contacts or global connectivity. HELLO, LSA/TC and RREQ use one charged link-local multicast transmission per sender, delivered to all current connected L3 neighbors. Failure victims are selected only from non-endpoint relays; all flow endpoints remain up. PDR still includes disconnected flow pairs and is not conditional on instantaneous reachability.

## Four-Stage SRv6 Packet & Pointer Processing Workflow

1. Stage 1: Ingress SRH Suffix Learning — normalized per-neighbor priors, lazy 8 s aging, per-generation/direction/target deduplication, hop-distance protection against longer detours, DATA suffix learning and full traversed suffix reinforcement. New priors preserve confident routes; active DATA forwarding refreshes freshness with a 250 ms activity window.
2. Stage 2: Confidence-Gated Next-Hop Selection & Bounded Cloning — strict 0.51 gate, strict source buffering below confidence, best-effort relay forwarding, least-probed exploration with weight and seeded-random tie breaks, relay probes, 50 ms source and 250 ms relay destination cooldowns, and at most two binary splits along a branch (at most four descendant leaves per generation).
3. Stage 3: SL Pointer Advancement & Dynamic SID Write — 17-slot source allocation, decrement/write at relays, exact direct-delivery compaction and one first-arrival reverse-array ACK per generation with deterministic pointer decrements.
4. Stage 4: L3 Link-Down Fast Failover & Table Aging — immediate neighbor invalidation, repair flag, pre-transmission pointer restoration, DATA-only bypass-cooldown probe and best-candidate relay forwarding; failed EXPLORE branches retry the same generation without cloning. The NoFastFailover variant retains stale membership until HELLO timeout.

## Baseline implementation choices

The specification names baseline mechanisms without prescribing complete protocol standards. These are pure-L3 engineering implementations, not standards-conformance implementations or calibrated production stacks:

- OSPF-SRv6 originates neighbor LSAs every 2 s, batches pending flood records for 10 ms into multicast packets with every record byte charged, caches shortest-path trees for 1 s, suppresses sequence duplicates and uses a local distributed LS database to form shortest source routes. On link failure a connected alternate with a local LS route excluding the repair node installs a remaining SRH; one shared reverse search supplies all alternate tails. This is an LFA approximation; it does not implement a complete TI-LFA repair-list computation.
- OLSR-L3 sends 1 s HELLOs and 2 s TC advertisements, computes greedy two-hop MPR relays and forwards data by local shortest paths. TC carries the advertising node’s adjacency list; this is broader than standard selector-only TC contents.
- AODV-L3 floods duplicate-suppressed RREQs, installs scalar reverse hops on first-arriving RREQs and returns hop-by-hop RREPs to install next hops, uses 8 s route expiry, 500 ms discovery cooldown and sends RERR to upstream precursors when data encounters an unreachable next hop; only affected sources rediscover. Destination sequence freshness and expanding-ring timers are simplified.
- Q-Routing-L3 uses η=0.3, ε=0.1 and a 10 ms unlearned estimate; each received data hop returns a charged L3 feedback packet containing measured hop delay and the receiver’s minimum estimate. HELLO and feedback do not recursively generate Q feedback.
- AntHocNet-L3 uses reactive forward ants with at most two successors per relay, single-path proactive ants every 2 s for active destinations, reverse-path backward ants, hop-weighted pheromone reinforcement, 0.9 periodic evaporation and charged neighbor diffusion. These are explicit engineering parameters rather than a full reproduction of one AntHocNet implementation.

All control transmissions, including flooded copies, replies, HELLOs, Q feedback and pheromone diffusion, incur the same queue and serialization costs. Control metadata has explicitly charged wire bytes in addition to IPv6 and the modeled SRH. Integer node identifiers represent SIDs; the uSID comparison changes stride accounting to 4 bytes and does not emulate an interoperable compressed-SID endpoint behavior.

## Metrics and uncertainty

PDR is unique delivered payloads / generated payloads. Delay includes source pending time and all queues and is reported only for delivered payloads. Each table cell is the arithmetic mean of per-seed metrics; p95 is the nearest-rank per-seed p95, then averaged (not a pooled percentile). The JSON includes per-metric 95% seed confidence intervals and paired proposed-minus-comparator differences; ten-seed intervals use Student t(9)=2.262. Control overhead counts actual on-wire hop transmissions during the whole 50 s horizon. Drop counters are packet-event diagnostics and can include control copies or rebuffered attempts; they are not unique payload loss counts.

Recovery is an operational cohort metric: for each down event compare eventual PDR of one-second generation cohorts with 90% of the preceding four-second cohort PDR. Report the completion time of the first two consecutive qualifying cohorts within ten seconds. Zero pre-fault delivery or no qualifying pair is censored (null). This is not a per-route convergence timer, and continued disconnection may cause permanent censoring. A nonzero minimum of 2 s comes from the two-cohort definition. Recovery confidence intervals do not treat repeated faults within a seed as independent evidence; observed means are descriptive.

## Scenario results

### S10_HighSpeed_Churn_20pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 92.12 | 10.57 | 8.84 | 158619 | 26868700 | 2.17 (0/30) |
| OSPF-SRv6 | 39.28 | 2.19 | 5.33 | 43597 | 76425548 | 5.05 (11/30) |
| AODV-L3 | 89.12 | 16.02 | 121.26 | 247062 | 14396649 | 2.07 (0/30) |
| OLSR-L3 | 20.32 | 0.98 | 1.94 | 37515 | 57625775 | 3.95 (9/30) |
| Q-Routing-L3 | 16.80 | 2.02 | 5.73 | 91011 | 5906188 | 3.95 (9/30) |
| AntHocNet-L3 | 74.72 | 40.98 | 284.32 | 2426164 | 222771654 | 2.17 (0/30) |
| INC-SRv6-OriginOnly | 85.72 | 16.65 | 9.62 | 237348 | 41362422 | 2.03 (0/30) |
| INC-SRv6-NoClone | 87.64 | 15.12 | 9.64 | 120290 | 23482133 | 2.13 (0/30) |
| INC-SRv6-SmallStep | 29.16 | 89.81 | 675.39 | 353524 | 60499154 | 2.81 (3/30) |
| INC-SRv6-NoFastFailover | 25.80 | 80.19 | 627.01 | 44708 | 6000394 | 3.80 (5/30) |
| INC-SRv6-uSID | 91.78 | 9.88 | 7.46 | 154342 | 12509233 | 2.30 (0/30) |

### S1_Cruise_15mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 94.40 | 8.11 | 8.68 | 81930 | 13535057 | — (0/0) |
| OSPF-SRv6 | 79.67 | 2.74 | 5.85 | 45404 | 78610009 | — (0/0) |
| AODV-L3 | 94.63 | 4.86 | 3.68 | 134072 | 8016463 | — (0/0) |
| OLSR-L3 | 49.14 | 1.57 | 3.24 | 38148 | 59495231 | — (0/0) |
| Q-Routing-L3 | 30.60 | 2.50 | 6.15 | 120672 | 7675375 | — (0/0) |
| AntHocNet-L3 | 81.25 | 19.19 | 13.58 | 1723589 | 159687767 | — (0/0) |
| INC-SRv6-OriginOnly | 88.68 | 13.57 | 9.45 | 124013 | 21336966 | — (0/0) |
| INC-SRv6-NoClone | 90.75 | 10.52 | 9.15 | 61739 | 11576032 | — (0/0) |
| INC-SRv6-SmallStep | 31.55 | 54.23 | 513.10 | 333461 | 58098894 | — (0/0) |
| INC-SRv6-NoFastFailover | 45.05 | 22.35 | 32.77 | 43929 | 6638820 | — (0/0) |
| INC-SRv6-uSID | 94.70 | 7.47 | 7.29 | 77856 | 6440844 | — (0/0) |

### S2_Cruise_25mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 92.96 | 9.26 | 8.76 | 126234 | 21388578 | — (0/0) |
| OSPF-SRv6 | 56.99 | 2.45 | 5.61 | 45625 | 84606001 | — (0/0) |
| AODV-L3 | 91.50 | 9.78 | 4.14 | 205932 | 12110770 | — (0/0) |
| OLSR-L3 | 30.25 | 1.18 | 2.59 | 39087 | 63387875 | — (0/0) |
| Q-Routing-L3 | 23.14 | 2.30 | 6.01 | 106018 | 6842365 | — (0/0) |
| AntHocNet-L3 | 76.98 | 29.37 | 168.19 | 2142046 | 196944081 | — (0/0) |
| INC-SRv6-OriginOnly | 86.90 | 15.08 | 9.37 | 189090 | 32994059 | — (0/0) |
| INC-SRv6-NoClone | 88.42 | 12.90 | 9.44 | 94288 | 18266403 | — (0/0) |
| INC-SRv6-SmallStep | 29.22 | 75.29 | 633.60 | 347651 | 60123446 | — (0/0) |
| INC-SRv6-NoFastFailover | 33.91 | 43.85 | 377.65 | 46715 | 6699554 | — (0/0) |
| INC-SRv6-uSID | 92.71 | 9.10 | 7.40 | 122932 | 10075168 | — (0/0) |

### S3_HighSpeed_35mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 92.28 | 9.89 | 8.85 | 162155 | 27613628 | — (0/0) |
| OSPF-SRv6 | 41.42 | 2.24 | 5.36 | 45799 | 88145039 | — (0/0) |
| AODV-L3 | 89.59 | 14.47 | 113.07 | 260248 | 15194992 | — (0/0) |
| OLSR-L3 | 21.22 | 1.00 | 1.94 | 39808 | 67051139 | — (0/0) |
| Q-Routing-L3 | 17.29 | 2.04 | 5.68 | 93126 | 6091889 | — (0/0) |
| AntHocNet-L3 | 74.31 | 39.74 | 263.81 | 2509042 | 230871633 | — (0/0) |
| INC-SRv6-OriginOnly | 85.75 | 16.04 | 9.63 | 241199 | 42249901 | — (0/0) |
| INC-SRv6-NoClone | 87.53 | 14.17 | 9.58 | 120362 | 23525336 | — (0/0) |
| INC-SRv6-SmallStep | 27.26 | 86.49 | 655.25 | 358426 | 61803552 | — (0/0) |
| INC-SRv6-NoFastFailover | 26.25 | 74.21 | 605.31 | 45819 | 6194239 | — (0/0) |
| INC-SRv6-uSID | 92.33 | 9.17 | 7.49 | 153329 | 12505267 | — (0/0) |

### S4_Extreme_45mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 90.63 | 11.55 | 9.08 | 191806 | 33070488 | — (0/0) |
| OSPF-SRv6 | 34.51 | 2.05 | 5.20 | 45997 | 91011115 | — (0/0) |
| AODV-L3 | 87.81 | 18.79 | 129.37 | 298515 | 17373889 | — (0/0) |
| OLSR-L3 | 17.39 | 0.86 | 1.71 | 40236 | 69132989 | — (0/0) |
| Q-Routing-L3 | 15.88 | 1.79 | 5.31 | 83018 | 5510582 | — (0/0) |
| AntHocNet-L3 | 71.95 | 46.36 | 328.47 | 2784461 | 257341957 | — (0/0) |
| INC-SRv6-OriginOnly | 83.59 | 19.72 | 10.07 | 277376 | 48852959 | — (0/0) |
| INC-SRv6-NoClone | 85.75 | 17.10 | 9.77 | 142531 | 28104180 | — (0/0) |
| INC-SRv6-SmallStep | 27.96 | 95.13 | 694.39 | 366028 | 63088122 | — (0/0) |
| INC-SRv6-NoFastFailover | 23.96 | 92.82 | 668.53 | 46678 | 6133800 | — (0/0) |
| INC-SRv6-uSID | 90.39 | 11.19 | 7.59 | 189864 | 15493217 | — (0/0) |

### S5_SingleHubFault_10pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 92.90 | 9.38 | 8.88 | 120764 | 20258458 | 2.00 (0/10) |
| OSPF-SRv6 | 56.99 | 2.48 | 5.63 | 42837 | 66626476 | 5.00 (1/10) |
| AODV-L3 | 91.36 | 9.99 | 4.19 | 191546 | 11191265 | 2.00 (0/10) |
| OLSR-L3 | 29.85 | 1.18 | 2.54 | 36270 | 49261544 | 4.33 (1/10) |
| Q-Routing-L3 | 24.11 | 2.28 | 5.92 | 104886 | 6667771 | 5.11 (1/10) |
| AntHocNet-L3 | 76.56 | 29.88 | 169.78 | 1967499 | 180153984 | 2.20 (0/10) |
| INC-SRv6-OriginOnly | 87.00 | 15.18 | 9.35 | 181181 | 31387425 | 2.20 (0/10) |
| INC-SRv6-NoClone | 88.68 | 12.80 | 9.27 | 90592 | 17455241 | 2.00 (0/10) |
| INC-SRv6-SmallStep | 30.28 | 74.91 | 621.71 | 339929 | 58410101 | 2.80 (0/10) |
| INC-SRv6-NoFastFailover | 34.01 | 45.65 | 396.31 | 45074 | 6399074 | 3.89 (1/10) |
| INC-SRv6-uSID | 92.53 | 9.12 | 7.36 | 119555 | 9700820 | 2.00 (0/10) |

### S6_SingleHubFault_20pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 92.37 | 9.60 | 8.80 | 116707 | 19505881 | 2.30 (0/10) |
| OSPF-SRv6 | 56.72 | 2.50 | 5.71 | 39811 | 52747826 | 5.56 (1/10) |
| AODV-L3 | 91.25 | 10.44 | 4.22 | 177524 | 10311148 | 2.10 (0/10) |
| OLSR-L3 | 29.91 | 1.20 | 2.54 | 33317 | 38573097 | 5.00 (1/10) |
| Q-Routing-L3 | 25.38 | 2.36 | 6.05 | 104814 | 6576641 | 5.78 (1/10) |
| AntHocNet-L3 | 76.97 | 30.75 | 185.38 | 1827881 | 166433092 | 2.40 (0/10) |
| INC-SRv6-OriginOnly | 87.27 | 15.18 | 9.46 | 170027 | 29222785 | 2.00 (0/10) |
| INC-SRv6-NoClone | 88.78 | 12.55 | 9.21 | 86601 | 16598590 | 2.00 (0/10) |
| INC-SRv6-SmallStep | 31.79 | 75.47 | 629.43 | 322930 | 55111050 | 2.80 (0/10) |
| INC-SRv6-NoFastFailover | 34.20 | 45.64 | 391.85 | 42922 | 6035222 | 4.00 (1/10) |
| INC-SRv6-uSID | 92.31 | 9.38 | 7.28 | 115671 | 9299404 | 2.00 (0/10) |

### S7_SingleAreaFault_20pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 91.55 | 10.24 | 8.84 | 121127 | 20274405 | 2.20 (0/10) |
| OSPF-SRv6 | 55.67 | 2.46 | 5.62 | 39512 | 54996824 | 5.00 (1/10) |
| AODV-L3 | 90.25 | 11.32 | 4.35 | 179885 | 10471406 | 2.30 (0/10) |
| OLSR-L3 | 30.01 | 1.20 | 2.59 | 33100 | 39919978 | 3.57 (3/10) |
| Q-Routing-L3 | 24.26 | 2.26 | 5.87 | 103373 | 6518016 | 5.75 (2/10) |
| AntHocNet-L3 | 75.64 | 32.93 | 208.07 | 1799634 | 163930622 | 3.70 (0/10) |
| INC-SRv6-OriginOnly | 85.74 | 16.33 | 9.53 | 175813 | 30227488 | 2.40 (0/10) |
| INC-SRv6-NoClone | 87.39 | 13.32 | 9.39 | 89047 | 17119237 | 2.40 (0/10) |
| INC-SRv6-SmallStep | 32.89 | 72.92 | 617.53 | 325849 | 55464559 | 2.40 (0/10) |
| INC-SRv6-NoFastFailover | 33.36 | 45.74 | 390.20 | 43796 | 6172312 | 4.56 (1/10) |
| INC-SRv6-uSID | 91.21 | 9.90 | 7.30 | 120354 | 9689464 | 2.40 (0/10) |

### S8_RepeatedChurn_10pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 92.79 | 9.71 | 8.81 | 128132 | 21637680 | 2.00 (0/30) |
| OSPF-SRv6 | 55.63 | 2.43 | 5.53 | 44624 | 78726397 | 5.26 (7/30) |
| AODV-L3 | 91.26 | 10.35 | 4.31 | 202303 | 11880390 | 2.00 (0/30) |
| OLSR-L3 | 29.48 | 1.17 | 2.54 | 37994 | 58718819 | 4.20 (5/30) |
| Q-Routing-L3 | 22.73 | 2.26 | 6.01 | 104065 | 6696528 | 3.19 (4/30) |
| AntHocNet-L3 | 76.37 | 30.96 | 187.10 | 2064261 | 189681930 | 2.00 (0/30) |
| INC-SRv6-OriginOnly | 87.03 | 15.41 | 9.63 | 189239 | 32889225 | 2.03 (0/30) |
| INC-SRv6-NoClone | 88.58 | 12.79 | 9.35 | 94760 | 18360272 | 2.10 (0/30) |
| INC-SRv6-SmallStep | 30.39 | 73.87 | 613.49 | 348067 | 60013237 | 2.43 (2/30) |
| INC-SRv6-NoFastFailover | 32.79 | 46.84 | 392.42 | 45447 | 6476071 | 3.44 (5/30) |
| INC-SRv6-uSID | 92.75 | 9.36 | 7.37 | 125188 | 10223839 | 2.10 (0/30) |

### S9_RepeatedChurn_20pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 92.74 | 10.27 | 8.81 | 130402 | 22023688 | 2.20 (0/30) |
| OSPF-SRv6 | 54.50 | 2.44 | 5.64 | 43612 | 73427622 | 6.14 (9/30) |
| AODV-L3 | 91.04 | 11.06 | 4.58 | 197592 | 11589192 | 2.23 (0/30) |
| OLSR-L3 | 29.01 | 1.17 | 2.54 | 36865 | 54477301 | 4.82 (8/30) |
| Q-Routing-L3 | 22.56 | 2.23 | 6.01 | 101506 | 6515253 | 4.65 (4/30) |
| AntHocNet-L3 | 76.64 | 31.79 | 198.49 | 2046678 | 187763164 | 2.20 (0/30) |
| INC-SRv6-OriginOnly | 86.51 | 16.18 | 9.51 | 190375 | 32986564 | 2.40 (0/30) |
| INC-SRv6-NoClone | 88.55 | 13.64 | 9.43 | 95509 | 18450516 | 2.17 (0/30) |
| INC-SRv6-SmallStep | 31.36 | 73.63 | 624.14 | 343389 | 58942450 | 2.04 (2/30) |
| INC-SRv6-NoFastFailover | 33.00 | 52.24 | 461.23 | 44365 | 6279217 | 4.04 (2/30) |
| INC-SRv6-uSID | 92.36 | 9.86 | 7.45 | 125717 | 10240143 | 2.33 (0/30) |

## Paired ablation comparisons

Positive ΔPDR favors full INC-SRv6. Negative Δcontrol means full INC-SRv6 sent fewer control bytes. Intervals span the ten paired seeds.

| Scenario | Comparator | ΔPDR percentage points ±95% CI | Δcontrol bytes |
|---|---|---:|---:|
| S10_HighSpeed_Churn_20pct | INC-SRv6-OriginOnly | 6.40 ± 0.82 | -14493722 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-NoClone | 4.48 ± 0.46 | 3386568 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-SmallStep | 62.95 ± 2.28 | -33630453 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-NoFastFailover | 66.32 ± 1.35 | 20868306 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-uSID | 0.33 ± 0.30 | 14359467 |
| S1_Cruise_15mps | INC-SRv6-OriginOnly | 5.72 ± 0.67 | -7801909 |
| S1_Cruise_15mps | INC-SRv6-NoClone | 3.65 ± 0.74 | 1959026 |
| S1_Cruise_15mps | INC-SRv6-SmallStep | 62.85 ± 3.18 | -44563836 |
| S1_Cruise_15mps | INC-SRv6-NoFastFailover | 49.36 ± 1.03 | 6896237 |
| S1_Cruise_15mps | INC-SRv6-uSID | -0.30 ± 0.81 | 7094213 |
| S2_Cruise_25mps | INC-SRv6-OriginOnly | 6.07 ± 0.97 | -11605481 |
| S2_Cruise_25mps | INC-SRv6-NoClone | 4.54 ± 0.42 | 3122175 |
| S2_Cruise_25mps | INC-SRv6-SmallStep | 63.75 ± 2.96 | -38734868 |
| S2_Cruise_25mps | INC-SRv6-NoFastFailover | 59.06 ± 1.85 | 14689024 |
| S2_Cruise_25mps | INC-SRv6-uSID | 0.25 ± 0.54 | 11313410 |
| S3_HighSpeed_35mps | INC-SRv6-OriginOnly | 6.53 ± 0.60 | -14636273 |
| S3_HighSpeed_35mps | INC-SRv6-NoClone | 4.75 ± 0.39 | 4088292 |
| S3_HighSpeed_35mps | INC-SRv6-SmallStep | 65.02 ± 2.44 | -34189924 |
| S3_HighSpeed_35mps | INC-SRv6-NoFastFailover | 66.03 ± 1.20 | 21419389 |
| S3_HighSpeed_35mps | INC-SRv6-uSID | -0.05 ± 0.45 | 15108361 |
| S4_Extreme_45mps | INC-SRv6-OriginOnly | 7.04 ± 0.67 | -15782471 |
| S4_Extreme_45mps | INC-SRv6-NoClone | 4.88 ± 0.68 | 4966308 |
| S4_Extreme_45mps | INC-SRv6-SmallStep | 62.66 ± 2.58 | -30017633 |
| S4_Extreme_45mps | INC-SRv6-NoFastFailover | 66.67 ± 1.00 | 26936688 |
| S4_Extreme_45mps | INC-SRv6-uSID | 0.24 ± 0.52 | 17577271 |
| S5_SingleHubFault_10pct | INC-SRv6-OriginOnly | 5.90 ± 0.85 | -11128967 |
| S5_SingleHubFault_10pct | INC-SRv6-NoClone | 4.22 ± 0.44 | 2803218 |
| S5_SingleHubFault_10pct | INC-SRv6-SmallStep | 62.63 ± 2.99 | -38151642 |
| S5_SingleHubFault_10pct | INC-SRv6-NoFastFailover | 58.89 ± 1.69 | 13859384 |
| S5_SingleHubFault_10pct | INC-SRv6-uSID | 0.38 ± 0.46 | 10557638 |
| S6_SingleHubFault_20pct | INC-SRv6-OriginOnly | 5.10 ± 0.96 | -9716904 |
| S6_SingleHubFault_20pct | INC-SRv6-NoClone | 3.59 ± 0.57 | 2907292 |
| S6_SingleHubFault_20pct | INC-SRv6-SmallStep | 60.58 ± 3.10 | -35605169 |
| S6_SingleHubFault_20pct | INC-SRv6-NoFastFailover | 58.17 ± 1.93 | 13470660 |
| S6_SingleHubFault_20pct | INC-SRv6-uSID | 0.06 ± 0.65 | 10206477 |
| S7_SingleAreaFault_20pct | INC-SRv6-OriginOnly | 5.81 ± 0.84 | -9953083 |
| S7_SingleAreaFault_20pct | INC-SRv6-NoClone | 4.16 ± 0.53 | 3155168 |
| S7_SingleAreaFault_20pct | INC-SRv6-SmallStep | 58.66 ± 2.83 | -35190154 |
| S7_SingleAreaFault_20pct | INC-SRv6-NoFastFailover | 58.19 ± 2.08 | 14102093 |
| S7_SingleAreaFault_20pct | INC-SRv6-uSID | 0.34 ± 0.50 | 10584941 |
| S8_RepeatedChurn_10pct | INC-SRv6-OriginOnly | 5.76 ± 1.00 | -11251546 |
| S8_RepeatedChurn_10pct | INC-SRv6-NoClone | 4.21 ± 0.46 | 3277407 |
| S8_RepeatedChurn_10pct | INC-SRv6-SmallStep | 62.40 ± 2.97 | -38375558 |
| S8_RepeatedChurn_10pct | INC-SRv6-NoFastFailover | 60.01 ± 1.61 | 15161608 |
| S8_RepeatedChurn_10pct | INC-SRv6-uSID | 0.04 ± 0.66 | 11413841 |
| S9_RepeatedChurn_20pct | INC-SRv6-OriginOnly | 6.23 ± 0.88 | -10962876 |
| S9_RepeatedChurn_20pct | INC-SRv6-NoClone | 4.19 ± 0.60 | 3573172 |
| S9_RepeatedChurn_20pct | INC-SRv6-SmallStep | 61.38 ± 2.86 | -36918762 |
| S9_RepeatedChurn_20pct | INC-SRv6-NoFastFailover | 59.74 ± 1.77 | 15744471 |
| S9_RepeatedChurn_20pct | INC-SRv6-uSID | 0.38 ± 0.61 | 11783545 |

## Evidence-based findings

- S10_HighSpeed_Churn_20pct: INC-SRv6 PDR 92.12%; highest mean PDR is INC-SRv6 (92.12%). Mean geometric degree is 14.88.
- S1_Cruise_15mps: INC-SRv6 PDR 94.40%; highest mean PDR is INC-SRv6-uSID (94.70%). Mean geometric degree is 15.09.
- S2_Cruise_25mps: INC-SRv6 PDR 92.96%; highest mean PDR is INC-SRv6 (92.96%). Mean geometric degree is 15.21.
- S3_HighSpeed_35mps: INC-SRv6 PDR 92.28%; highest mean PDR is INC-SRv6-uSID (92.33%). Mean geometric degree is 14.88.
- S4_Extreme_45mps: INC-SRv6 PDR 90.63%; highest mean PDR is INC-SRv6 (90.63%). Mean geometric degree is 14.79.
- S5_SingleHubFault_10pct: INC-SRv6 PDR 92.90%; highest mean PDR is INC-SRv6 (92.90%). Mean geometric degree is 15.21.
- S6_SingleHubFault_20pct: INC-SRv6 PDR 92.37%; highest mean PDR is INC-SRv6 (92.37%). Mean geometric degree is 15.21.
- S7_SingleAreaFault_20pct: INC-SRv6 PDR 91.55%; highest mean PDR is INC-SRv6 (91.55%). Mean geometric degree is 15.21.
- S8_RepeatedChurn_10pct: INC-SRv6 PDR 92.79%; highest mean PDR is INC-SRv6 (92.79%). Mean geometric degree is 15.21.
- S9_RepeatedChurn_20pct: INC-SRv6 PDR 92.74%; highest mean PDR is INC-SRv6 (92.74%). Mean geometric degree is 15.21.

INC-SRv6 scenario mean PDR ranges from 90.63% to 94.40%. The measured ranking is specific to this sparse, mobile, relay-fault workload. It does not establish universal protocol superiority.

## CPU microbenchmark

Host `SCIserver`, Python 3.10.13, 20000 iterations per repeat, 7 measured repeats after one warm-up. Clock: process CPU time.

| Pipeline case | ns/packet (median) | Mpps |
|---|---:|---:|
| four_stage_forward | 33870.9 | 0.02952 |
| four_stage_link_down | 52242.3 | 0.01914 |
| ack_suffix_and_pointer | 10839.4 | 0.09226 |

The microbenchmark includes Python object copying and table operations, and excludes DES event scheduling, NIC I/O and real hardware SRH processing. Mpps is only the reciprocal of measured CPU time and is not network forwarding capacity.

## Limitations and interpretation

SRv6 wire sizes charge only populated SRH SIDs (16-byte SID or 4-byte uSID stride); reserved empty slots are local capacity. Non-SRv6 DATA charges 40-byte IPv6 plus 512-byte payload. HELLO and other baseline controls charge IPv6 plus explicit protocol body bytes. Multicast uses a sender FIFO, one serialization charge, independent receiver copies and current-link delivery checks. LSA/TC batching models no MTU fragmentation. The 16-hop stack bounds exploration; disconnected flows, stale neighbors and early convergence suppression can prevent delivery. Pending queues hold at most 64 payloads per destination per router, evict oldest on overflow, and expire waits greater than 1 s on maintenance ticks and before release. The 10 s drain is finite and remaining pending payloads count as undelivered. A source without a confident route retries discovery on a 250 ms maintenance tick as well as on new arrivals. INC-SRv6 sources require confidence strictly above 0.51; relays forward through their best loop-free candidate and probe when unconfident. Source EXPLORE packets use least-probed neighbor ranking even when confident; confident relay EXPLORE packets retain one best next hop. Generation IDs are collision-free 32-bit counters within each simulated run, mapped to the originating request metadata rather than bit-packing three unbounded node/sequence fields.

No MAC contention, radio interference, energy, heterogeneous capacity, packet corruption, hardware acceleration, production control-plane implementation cost or security behavior is modeled. Mobility is deterministic seeded random waypoint with continuous leg boundaries; failure victims exclude every flow endpoint; central faults select highest-degree relays at t=15 s, area victims are nearest a seeded router position, and churn cohorts are independently seeded samples per outage. These choices must accompany reuse of the results.

Raw per-seed records under results/runs/ permit auditing overhead, delivery cohorts, censoring and failure diagnostics. results/campaign_summary.json contains provenance, aggregation and paired confidence intervals. No LaTeX manuscript is produced.
