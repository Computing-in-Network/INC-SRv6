# INC-SRv6 pure-L3 engineering analysis

## Execution and reproducibility

Host: `SCIserver`; Python 3.10.13; workers: 44; source SHA-256: `ee090b853c4ec2e3a71ed17264b65454b18487db4468fb4452df3ca44ebb801d`.
Completed 1100 protocol runs across 10 scenarios and seeds [1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 1009, 1010]. Campaign wall time: 2410.7 s.

The experiment models 200 UAVs in 1500 × 1500 × 300 m, 220 m contacts, exact quadratic contact boundaries on piecewise-linear waypoint legs, 40 s offered traffic and a 10 s drain. Forty fixed endpoint CBR flows emit 512-byte payloads at 8 packets/s, starting uniformly in [2,4] s. Each directed interface has a 10 Mbps FIFO with a capacity of 128 packets (including an in-service packet), 20 µs processing per transmission and geometric propagation. Both enqueue and dequeue check L3 reachability; an in-flight packet also needs an active contact at arrival. There is no MAC, radio interference, retransmission or transport feedback.

All protocols use identical geometry, failures, flow pairs and start times for a given seed. Routing has no access to future contacts or global connectivity. HELLO, LSA/TC and RREQ use one charged link-local multicast transmission per sender, delivered to all current connected L3 neighbors. Failure victims are selected only from non-endpoint relays; all flow endpoints remain up. PDR still includes disconnected flow pairs and is not conditional on instantaneous reachability.

## Four-Stage SRv6 Packet & Pointer Processing Workflow

1. Stage 1: Ingress SRH Suffix Learning — normalized per-neighbor priors, lazy 8 s aging, per-generation/direction/target deduplication, hop-distance protection against longer detours, DATA suffix learning and full traversed suffix reinforcement. New priors preserve confident routes; active DATA forwarding refreshes freshness with a 250 ms activity window.
2. Stage 2: Confidence-Gated Next-Hop Selection & Bounded Cloning — strict 0.51 gate, source/relay buffering without a learned above-prior backup, relay probes, 50 ms source and 250 ms relay destination cooldowns, and at most two binary splits along a branch (at most four descendant leaves per generation).
3. Stage 3: SL Pointer Advancement & Dynamic SID Write — 17-slot source allocation, decrement/write at relays, exact direct-delivery compaction and one first-arrival reverse-array ACK per generation with deterministic pointer decrements.
4. Stage 4: L3 Link-Down Fast Failover & Table Aging — immediate neighbor invalidation, repair flag, pre-transmission pointer restoration, DATA-only bypass-cooldown probe and learned alternate forwarding; failed EXPLORE branches retry the same generation without cloning. The NoFastFailover variant retains stale membership until HELLO timeout.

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
| INC-SRv6 | 83.57 | 39.46 | 290.80 | 114955 | 19821202 | 2.27 (0/30) |
| OSPF-SRv6 | 39.28 | 2.19 | 5.33 | 43597 | 76425548 | 5.05 (11/30) |
| AODV-L3 | 89.12 | 16.02 | 121.26 | 247062 | 14396649 | 2.07 (0/30) |
| OLSR-L3 | 20.32 | 0.98 | 1.94 | 37515 | 57625775 | 3.95 (9/30) |
| Q-Routing-L3 | 16.80 | 2.02 | 5.73 | 91011 | 5906188 | 3.95 (9/30) |
| AntHocNet-L3 | 74.72 | 40.98 | 284.32 | 2426164 | 222771654 | 2.17 (0/30) |
| INC-SRv6-OriginOnly | 62.20 | 74.08 | 592.34 | 178988 | 31460462 | 2.79 (1/30) |
| INC-SRv6-NoClone | 73.11 | 55.07 | 456.05 | 104523 | 20330982 | 2.37 (0/30) |
| INC-SRv6-SmallStep | 83.83 | 16.69 | 8.81 | 466897 | 78124588 | 2.33 (0/30) |
| INC-SRv6-NoFastFailover | 20.11 | 127.47 | 758.59 | 48838 | 6301916 | 3.58 (4/30) |
| INC-SRv6-uSID | 83.22 | 38.67 | 276.02 | 113447 | 9391353 | 2.63 (0/30) |

### S1_Cruise_15mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 85.97 | 22.05 | 11.32 | 65998 | 10975363 | — (0/0) |
| OSPF-SRv6 | 79.67 | 2.74 | 5.85 | 45404 | 78610009 | — (0/0) |
| AODV-L3 | 94.63 | 4.86 | 3.68 | 134072 | 8016463 | — (0/0) |
| OLSR-L3 | 49.14 | 1.57 | 3.24 | 38148 | 59495231 | — (0/0) |
| Q-Routing-L3 | 30.60 | 2.50 | 6.15 | 120672 | 7675375 | — (0/0) |
| AntHocNet-L3 | 81.25 | 19.19 | 13.58 | 1723589 | 159687767 | — (0/0) |
| INC-SRv6-OriginOnly | 64.22 | 40.76 | 313.87 | 128164 | 22076124 | — (0/0) |
| INC-SRv6-NoClone | 76.49 | 30.28 | 112.44 | 65736 | 12525728 | — (0/0) |
| INC-SRv6-SmallStep | 90.16 | 9.21 | 8.14 | 302194 | 50822890 | — (0/0) |
| INC-SRv6-NoFastFailover | 38.94 | 56.26 | 501.86 | 47620 | 6871357 | — (0/0) |
| INC-SRv6-uSID | 85.72 | 21.16 | 8.40 | 65894 | 5549081 | — (0/0) |

### S2_Cruise_25mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 83.44 | 29.85 | 137.64 | 94460 | 16136442 | — (0/0) |
| OSPF-SRv6 | 56.99 | 2.45 | 5.61 | 45625 | 84606001 | — (0/0) |
| AODV-L3 | 91.50 | 9.78 | 4.14 | 205932 | 12110770 | — (0/0) |
| OLSR-L3 | 30.25 | 1.18 | 2.59 | 39087 | 63387875 | — (0/0) |
| Q-Routing-L3 | 23.14 | 2.30 | 6.01 | 106018 | 6842365 | — (0/0) |
| AntHocNet-L3 | 76.98 | 29.37 | 168.19 | 2142046 | 196944081 | — (0/0) |
| INC-SRv6-OriginOnly | 61.95 | 57.95 | 488.47 | 162722 | 28516278 | — (0/0) |
| INC-SRv6-NoClone | 73.38 | 44.56 | 355.54 | 88335 | 17142342 | — (0/0) |
| INC-SRv6-SmallStep | 86.57 | 12.53 | 8.46 | 404848 | 68333364 | — (0/0) |
| INC-SRv6-NoFastFailover | 27.81 | 87.94 | 671.41 | 51750 | 7094479 | — (0/0) |
| INC-SRv6-uSID | 83.38 | 28.94 | 127.99 | 94456 | 7897879 | — (0/0) |

### S3_HighSpeed_35mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 83.09 | 37.72 | 268.31 | 117359 | 20471818 | — (0/0) |
| OSPF-SRv6 | 41.42 | 2.24 | 5.36 | 45799 | 88145039 | — (0/0) |
| AODV-L3 | 89.59 | 14.47 | 113.07 | 260248 | 15194992 | — (0/0) |
| OLSR-L3 | 21.22 | 1.00 | 1.94 | 39808 | 67051139 | — (0/0) |
| Q-Routing-L3 | 17.29 | 2.04 | 5.68 | 93126 | 6091889 | — (0/0) |
| AntHocNet-L3 | 74.31 | 39.74 | 263.81 | 2509042 | 230871633 | — (0/0) |
| INC-SRv6-OriginOnly | 60.98 | 75.48 | 596.14 | 185169 | 32738530 | — (0/0) |
| INC-SRv6-NoClone | 72.38 | 57.11 | 484.40 | 105808 | 20675390 | — (0/0) |
| INC-SRv6-SmallStep | 84.89 | 15.96 | 8.86 | 484235 | 81674413 | — (0/0) |
| INC-SRv6-NoFastFailover | 20.64 | 121.98 | 753.04 | 50244 | 6531644 | — (0/0) |
| INC-SRv6-uSID | 83.24 | 36.94 | 256.18 | 115407 | 9629561 | — (0/0) |

### S4_Extreme_45mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 81.33 | 45.55 | 371.66 | 132824 | 23223573 | — (0/0) |
| OSPF-SRv6 | 34.51 | 2.05 | 5.20 | 45997 | 91011115 | — (0/0) |
| AODV-L3 | 87.81 | 18.79 | 129.37 | 298515 | 17373889 | — (0/0) |
| OLSR-L3 | 17.39 | 0.86 | 1.71 | 40236 | 69132989 | — (0/0) |
| Q-Routing-L3 | 15.88 | 1.79 | 5.31 | 83018 | 5510582 | — (0/0) |
| AntHocNet-L3 | 71.95 | 46.36 | 328.47 | 2784461 | 257341957 | — (0/0) |
| INC-SRv6-OriginOnly | 58.12 | 85.65 | 635.83 | 205202 | 36318818 | — (0/0) |
| INC-SRv6-NoClone | 71.42 | 66.97 | 536.55 | 118016 | 23139373 | — (0/0) |
| INC-SRv6-SmallStep | 81.44 | 18.20 | 9.22 | 533016 | 90458629 | — (0/0) |
| INC-SRv6-NoFastFailover | 18.33 | 130.53 | 764.66 | 48607 | 6150422 | — (0/0) |
| INC-SRv6-uSID | 81.35 | 43.63 | 350.40 | 133720 | 11151300 | — (0/0) |

### S5_SingleHubFault_10pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 83.69 | 30.22 | 138.22 | 91436 | 15557405 | 2.00 (0/10) |
| OSPF-SRv6 | 56.99 | 2.48 | 5.63 | 42837 | 66626476 | 5.00 (1/10) |
| AODV-L3 | 91.36 | 9.99 | 4.19 | 191546 | 11191265 | 2.00 (0/10) |
| OLSR-L3 | 29.85 | 1.18 | 2.54 | 36270 | 49261544 | 4.33 (1/10) |
| Q-Routing-L3 | 24.11 | 2.28 | 5.92 | 104886 | 6667771 | 5.11 (1/10) |
| AntHocNet-L3 | 76.56 | 29.88 | 169.78 | 1967499 | 180153984 | 2.20 (0/10) |
| INC-SRv6-OriginOnly | 62.27 | 57.71 | 488.71 | 156790 | 27314156 | 2.30 (0/10) |
| INC-SRv6-NoClone | 73.66 | 42.67 | 341.60 | 86853 | 16789835 | 2.30 (0/10) |
| INC-SRv6-SmallStep | 86.34 | 13.02 | 8.42 | 388659 | 65346814 | 2.30 (0/10) |
| INC-SRv6-NoFastFailover | 27.70 | 89.95 | 684.33 | 51023 | 6911457 | 4.67 (1/10) |
| INC-SRv6-uSID | 83.17 | 29.97 | 147.07 | 92155 | 7604647 | 2.00 (0/10) |

### S6_SingleHubFault_20pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 83.65 | 29.37 | 141.23 | 89817 | 15150310 | 2.00 (0/10) |
| OSPF-SRv6 | 56.72 | 2.50 | 5.71 | 39811 | 52747826 | 5.56 (1/10) |
| AODV-L3 | 91.25 | 10.44 | 4.22 | 177524 | 10311148 | 2.10 (0/10) |
| OLSR-L3 | 29.91 | 1.20 | 2.54 | 33317 | 38573097 | 5.00 (1/10) |
| Q-Routing-L3 | 25.38 | 2.36 | 6.05 | 104814 | 6576641 | 5.78 (1/10) |
| AntHocNet-L3 | 76.97 | 30.75 | 185.38 | 1827881 | 166433092 | 2.40 (0/10) |
| INC-SRv6-OriginOnly | 63.68 | 56.91 | 494.61 | 149367 | 25946149 | 3.00 (0/10) |
| INC-SRv6-NoClone | 73.67 | 42.24 | 331.02 | 84130 | 16187514 | 2.50 (0/10) |
| INC-SRv6-SmallStep | 85.57 | 13.40 | 8.46 | 376414 | 63170487 | 2.40 (0/10) |
| INC-SRv6-NoFastFailover | 28.91 | 90.57 | 689.20 | 48227 | 6477235 | 4.44 (1/10) |
| INC-SRv6-uSID | 83.77 | 30.06 | 145.30 | 89326 | 7288063 | 2.30 (0/10) |

### S7_SingleAreaFault_20pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 82.48 | 31.17 | 150.69 | 90531 | 15269088 | 2.90 (0/10) |
| OSPF-SRv6 | 55.67 | 2.46 | 5.62 | 39512 | 54996824 | 5.00 (1/10) |
| AODV-L3 | 90.25 | 11.32 | 4.35 | 179885 | 10471406 | 2.30 (0/10) |
| OLSR-L3 | 30.01 | 1.20 | 2.59 | 33100 | 39919978 | 3.57 (3/10) |
| Q-Routing-L3 | 24.26 | 2.26 | 5.87 | 103373 | 6518016 | 5.75 (2/10) |
| AntHocNet-L3 | 75.64 | 32.93 | 208.07 | 1799634 | 163930622 | 3.70 (0/10) |
| INC-SRv6-OriginOnly | 63.41 | 57.76 | 487.94 | 148608 | 25694601 | 2.40 (0/10) |
| INC-SRv6-NoClone | 73.50 | 43.64 | 346.94 | 84082 | 16203341 | 2.50 (0/10) |
| INC-SRv6-SmallStep | 84.16 | 14.01 | 8.45 | 368002 | 61554990 | 3.00 (0/10) |
| INC-SRv6-NoFastFailover | 27.91 | 89.27 | 671.31 | 48829 | 6568552 | 4.50 (2/10) |
| INC-SRv6-uSID | 82.30 | 30.49 | 153.76 | 90687 | 7413862 | 2.40 (0/10) |

### S8_RepeatedChurn_10pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 83.37 | 29.84 | 139.01 | 94618 | 16131591 | 2.03 (0/30) |
| OSPF-SRv6 | 55.63 | 2.43 | 5.53 | 44624 | 78726397 | 5.26 (7/30) |
| AODV-L3 | 91.26 | 10.35 | 4.31 | 202303 | 11880390 | 2.00 (0/30) |
| OLSR-L3 | 29.48 | 1.17 | 2.54 | 37994 | 58718819 | 4.20 (5/30) |
| Q-Routing-L3 | 22.73 | 2.26 | 6.01 | 104065 | 6696528 | 3.19 (4/30) |
| AntHocNet-L3 | 76.37 | 30.96 | 187.10 | 2064261 | 189681930 | 2.00 (0/30) |
| INC-SRv6-OriginOnly | 62.59 | 58.30 | 500.19 | 160189 | 27928227 | 2.22 (3/30) |
| INC-SRv6-NoClone | 73.89 | 44.16 | 357.54 | 88282 | 17078128 | 2.27 (0/30) |
| INC-SRv6-SmallStep | 86.30 | 13.34 | 8.46 | 406499 | 68526264 | 2.07 (0/30) |
| INC-SRv6-NoFastFailover | 27.73 | 94.17 | 703.21 | 51630 | 7039127 | 4.12 (4/30) |
| INC-SRv6-uSID | 83.37 | 30.77 | 159.07 | 94204 | 7837577 | 2.03 (0/30) |

### S9_RepeatedChurn_20pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 83.38 | 31.39 | 170.30 | 95295 | 16157550 | 2.13 (0/30) |
| OSPF-SRv6 | 54.50 | 2.44 | 5.64 | 43612 | 73427622 | 6.14 (9/30) |
| AODV-L3 | 91.04 | 11.06 | 4.58 | 197592 | 11589192 | 2.23 (0/30) |
| OLSR-L3 | 29.01 | 1.17 | 2.54 | 36865 | 54477301 | 4.82 (8/30) |
| Q-Routing-L3 | 22.56 | 2.23 | 6.01 | 101506 | 6515253 | 4.65 (4/30) |
| AntHocNet-L3 | 76.64 | 31.79 | 198.49 | 2046678 | 187763164 | 2.20 (0/30) |
| INC-SRv6-OriginOnly | 62.29 | 62.74 | 526.11 | 160881 | 28054370 | 2.43 (2/30) |
| INC-SRv6-NoClone | 74.43 | 45.58 | 370.19 | 87467 | 16910098 | 2.20 (0/30) |
| INC-SRv6-SmallStep | 85.61 | 13.80 | 8.45 | 401733 | 67447350 | 2.50 (0/30) |
| INC-SRv6-NoFastFailover | 26.96 | 94.28 | 696.80 | 49958 | 6771192 | 4.29 (2/30) |
| INC-SRv6-uSID | 83.16 | 31.73 | 181.64 | 95987 | 7951632 | 2.37 (0/30) |

## Paired ablation comparisons

Positive ΔPDR favors full INC-SRv6. Negative Δcontrol means full INC-SRv6 sent fewer control bytes. Intervals span the ten paired seeds.

| Scenario | Comparator | ΔPDR percentage points ±95% CI | Δcontrol bytes |
|---|---|---:|---:|
| S10_HighSpeed_Churn_20pct | INC-SRv6-OriginOnly | 21.37 ± 2.43 | -11639260 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-NoClone | 10.46 ± 1.25 | -509780 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-SmallStep | -0.26 ± 0.51 | -58303386 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-NoFastFailover | 63.46 ± 1.61 | 13519286 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-uSID | 0.35 ± 0.83 | 10429849 |
| S1_Cruise_15mps | INC-SRv6-OriginOnly | 21.75 ± 3.03 | -11100762 |
| S1_Cruise_15mps | INC-SRv6-NoClone | 9.48 ± 1.10 | -1550365 |
| S1_Cruise_15mps | INC-SRv6-SmallStep | -4.19 ± 1.02 | -39847528 |
| S1_Cruise_15mps | INC-SRv6-NoFastFailover | 47.03 ± 1.25 | 4104006 |
| S1_Cruise_15mps | INC-SRv6-uSID | 0.25 ± 0.94 | 5426282 |
| S2_Cruise_25mps | INC-SRv6-OriginOnly | 21.48 ± 3.13 | -12379836 |
| S2_Cruise_25mps | INC-SRv6-NoClone | 10.05 ± 1.19 | -1005901 |
| S2_Cruise_25mps | INC-SRv6-SmallStep | -3.13 ± 1.04 | -52196923 |
| S2_Cruise_25mps | INC-SRv6-NoFastFailover | 55.62 ± 2.03 | 9041963 |
| S2_Cruise_25mps | INC-SRv6-uSID | 0.05 ± 0.78 | 8238563 |
| S3_HighSpeed_35mps | INC-SRv6-OriginOnly | 22.11 ± 1.56 | -12266712 |
| S3_HighSpeed_35mps | INC-SRv6-NoClone | 10.70 ± 0.82 | -203571 |
| S3_HighSpeed_35mps | INC-SRv6-SmallStep | -1.80 ± 0.85 | -61202595 |
| S3_HighSpeed_35mps | INC-SRv6-NoFastFailover | 62.45 ± 1.18 | 13940174 |
| S3_HighSpeed_35mps | INC-SRv6-uSID | -0.15 ± 0.92 | 10842258 |
| S4_Extreme_45mps | INC-SRv6-OriginOnly | 23.22 ± 2.58 | -13095245 |
| S4_Extreme_45mps | INC-SRv6-NoClone | 9.91 ± 1.37 | 84200 |
| S4_Extreme_45mps | INC-SRv6-SmallStep | -0.11 ± 0.83 | -67235056 |
| S4_Extreme_45mps | INC-SRv6-NoFastFailover | 63.00 ± 1.82 | 17073152 |
| S4_Extreme_45mps | INC-SRv6-uSID | -0.02 ± 1.24 | 12072273 |
| S5_SingleHubFault_10pct | INC-SRv6-OriginOnly | 21.42 ± 3.21 | -11756751 |
| S5_SingleHubFault_10pct | INC-SRv6-NoClone | 10.03 ± 0.83 | -1232430 |
| S5_SingleHubFault_10pct | INC-SRv6-SmallStep | -2.65 ± 0.70 | -49789409 |
| S5_SingleHubFault_10pct | INC-SRv6-NoFastFailover | 56.00 ± 1.92 | 8645948 |
| S5_SingleHubFault_10pct | INC-SRv6-uSID | 0.52 ± 1.01 | 7952758 |
| S6_SingleHubFault_20pct | INC-SRv6-OriginOnly | 19.97 ± 2.49 | -10795839 |
| S6_SingleHubFault_20pct | INC-SRv6-NoClone | 9.97 ± 1.22 | -1037204 |
| S6_SingleHubFault_20pct | INC-SRv6-SmallStep | -1.92 ± 0.85 | -48020177 |
| S6_SingleHubFault_20pct | INC-SRv6-NoFastFailover | 54.73 ± 2.04 | 8673075 |
| S6_SingleHubFault_20pct | INC-SRv6-uSID | -0.12 ± 0.77 | 7862247 |
| S7_SingleAreaFault_20pct | INC-SRv6-OriginOnly | 19.07 ± 2.35 | -10425513 |
| S7_SingleAreaFault_20pct | INC-SRv6-NoClone | 8.98 ± 1.13 | -934252 |
| S7_SingleAreaFault_20pct | INC-SRv6-SmallStep | -1.68 ± 1.11 | -46285902 |
| S7_SingleAreaFault_20pct | INC-SRv6-NoFastFailover | 54.57 ± 1.95 | 8700536 |
| S7_SingleAreaFault_20pct | INC-SRv6-uSID | 0.18 ± 1.04 | 7855226 |
| S8_RepeatedChurn_10pct | INC-SRv6-OriginOnly | 20.79 ± 3.52 | -11796636 |
| S8_RepeatedChurn_10pct | INC-SRv6-NoClone | 9.49 ± 1.16 | -946537 |
| S8_RepeatedChurn_10pct | INC-SRv6-SmallStep | -2.93 ± 0.91 | -52394673 |
| S8_RepeatedChurn_10pct | INC-SRv6-NoFastFailover | 55.64 ± 2.07 | 9092464 |
| S8_RepeatedChurn_10pct | INC-SRv6-uSID | 0.01 ± 0.73 | 8294014 |
| S9_RepeatedChurn_20pct | INC-SRv6-OriginOnly | 21.09 ± 2.89 | -11896820 |
| S9_RepeatedChurn_20pct | INC-SRv6-NoClone | 8.95 ± 1.06 | -752548 |
| S9_RepeatedChurn_20pct | INC-SRv6-SmallStep | -2.23 ± 0.89 | -51289801 |
| S9_RepeatedChurn_20pct | INC-SRv6-NoFastFailover | 56.42 ± 1.81 | 9386357 |
| S9_RepeatedChurn_20pct | INC-SRv6-uSID | 0.22 ± 0.70 | 8205917 |

## Evidence-based findings

- S10_HighSpeed_Churn_20pct: INC-SRv6 PDR 83.57%; highest mean PDR is AODV-L3 (89.12%). Mean geometric degree is 14.88.
- S1_Cruise_15mps: INC-SRv6 PDR 85.97%; highest mean PDR is AODV-L3 (94.63%). Mean geometric degree is 15.09.
- S2_Cruise_25mps: INC-SRv6 PDR 83.44%; highest mean PDR is AODV-L3 (91.50%). Mean geometric degree is 15.21.
- S3_HighSpeed_35mps: INC-SRv6 PDR 83.09%; highest mean PDR is AODV-L3 (89.59%). Mean geometric degree is 14.88.
- S4_Extreme_45mps: INC-SRv6 PDR 81.33%; highest mean PDR is AODV-L3 (87.81%). Mean geometric degree is 14.79.
- S5_SingleHubFault_10pct: INC-SRv6 PDR 83.69%; highest mean PDR is AODV-L3 (91.36%). Mean geometric degree is 15.21.
- S6_SingleHubFault_20pct: INC-SRv6 PDR 83.65%; highest mean PDR is AODV-L3 (91.25%). Mean geometric degree is 15.21.
- S7_SingleAreaFault_20pct: INC-SRv6 PDR 82.48%; highest mean PDR is AODV-L3 (90.25%). Mean geometric degree is 15.21.
- S8_RepeatedChurn_10pct: INC-SRv6 PDR 83.37%; highest mean PDR is AODV-L3 (91.26%). Mean geometric degree is 15.21.
- S9_RepeatedChurn_20pct: INC-SRv6 PDR 83.38%; highest mean PDR is AODV-L3 (91.04%). Mean geometric degree is 15.21.

INC-SRv6 scenario mean PDR ranges from 81.33% to 85.97%. The measured ranking is specific to this sparse, mobile, relay-fault workload. It does not establish universal protocol superiority.

## CPU microbenchmark

Host `SCIserver`, Python 3.10.13, 20000 iterations per repeat, 7 measured repeats after one warm-up. Clock: process CPU time.

| Pipeline case | ns/packet (median) | Mpps |
|---|---:|---:|
| four_stage_forward | 30048.9 | 0.03328 |
| four_stage_link_down | 51943.2 | 0.01925 |
| ack_suffix_and_pointer | 10792.5 | 0.09266 |

The microbenchmark includes Python object copying and table operations, and excludes DES event scheduling, NIC I/O and real hardware SRH processing. Mpps is only the reciprocal of measured CPU time and is not network forwarding capacity.

## Limitations and interpretation

SRv6 wire sizes charge only populated SRH SIDs (16-byte SID or 4-byte uSID stride); reserved empty slots are local capacity. Non-SRv6 DATA charges 40-byte IPv6 plus 512-byte payload. HELLO and other baseline controls charge IPv6 plus explicit protocol body bytes. Multicast uses a sender FIFO, one serialization charge, independent receiver copies and current-link delivery checks. LSA/TC batching models no MTU fragmentation. The 16-hop stack bounds exploration; disconnected flows, stale neighbors and early convergence suppression can prevent delivery. Pending queues hold at most 64 payloads per destination per router, evict oldest on overflow, and expire waits greater than 1 s on maintenance ticks and before release. The 10 s drain is finite and remaining pending payloads count as undelivered. A source without a confident route retries discovery on a 250 ms maintenance tick as well as on new arrivals. INC-SRv6 relays without a confident route or learned above-prior backup buffer DATA and probe rather than walking unlearned neighbors. Generation IDs are collision-free 32-bit counters within each simulated run, mapped to the originating request metadata rather than bit-packing three unbounded node/sequence fields.

No MAC contention, radio interference, energy, heterogeneous capacity, packet corruption, hardware acceleration, production control-plane implementation cost or security behavior is modeled. Mobility is deterministic seeded random waypoint with continuous leg boundaries; failure victims exclude every flow endpoint; central faults select highest-degree relays at t=15 s, area victims are nearest a seeded router position, and churn cohorts are independently seeded samples per outage. These choices must accompany reuse of the results.

Raw per-seed records under results/runs/ permit auditing overhead, delivery cohorts, censoring and failure diagnostics. results/campaign_summary.json contains provenance, aggregation and paired confidence intervals. No LaTeX manuscript is produced.
