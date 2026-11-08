# INC-SRv6 pure-L3 engineering analysis

## Execution and reproducibility

Host: `SCIserver`; Python 3.10.13; workers: 44; source SHA-256: `da12d21122c9a38c21ea59a4fd63fbf9fa354ff53ad5d9e5bb62c64851ccbf6c`.
Completed 1100 protocol runs across 10 scenarios and seeds [1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 1009, 1010]. Campaign wall time: 3087.2 s.

The experiment models 200 UAVs in 1500 × 1500 × 300 m, 220 m contacts, exact quadratic contact boundaries on piecewise-linear waypoint legs, 40 s offered traffic and a 10 s drain. Forty fixed endpoint CBR flows emit 512-byte payloads at 8 packets/s, starting uniformly in [2,4] s. Each directed interface has a 10 Mbps FIFO with a capacity of 128 packets (including an in-service packet), 20 µs processing per transmission and geometric propagation. Both enqueue and dequeue check L3 reachability; an in-flight packet also needs an active contact at arrival. There is no MAC, radio interference, retransmission or transport feedback.

All protocols use identical geometry, failures, flow pairs and start times for a given seed. Routing has no access to future contacts or global connectivity. HELLO, LSA/TC and RREQ use one charged link-local multicast transmission per sender, delivered to all current connected L3 neighbors. Failure victims are selected only from non-endpoint relays; all flow endpoints remain up. PDR still includes disconnected flow pairs and is not conditional on instantaneous reachability.

## Four-Stage SRv6 Packet & Pointer Processing Workflow

1. Stage 1: Ingress SRH Suffix Learning — normalized per-neighbor priors, lazy 8 s aging, per-generation/direction/target deduplication, hop-distance protection against longer detours, DATA suffix learning and full traversed suffix reinforcement. New priors preserve confident routes; active DATA forwarding refreshes freshness with a 250 ms activity window.
2. Stage 2: Confidence-Gated Next-Hop Selection & Bounded Cloning — strict 0.51 gate, source buffering, relay probes, 50 ms source and 250 ms relay destination cooldowns, and at most two binary splits along a branch (at most four descendant leaves per generation).
3. Stage 3: SL Pointer Advancement & Dynamic SID Write — 17-slot source allocation, decrement/write at relays, exact direct-delivery compaction and one first-arrival reverse-array ACK per generation with deterministic pointer decrements.
4. Stage 4: L3 Link-Down Fast Failover & Table Aging — immediate neighbor invalidation, repair flag, pre-transmission pointer restoration, bypass-cooldown probe and alternate forwarding. The NoFastFailover variant retains stale membership until HELLO timeout.

## Baseline implementation choices

The specification names baseline mechanisms without prescribing complete protocol standards. These are pure-L3 engineering implementations, not standards-conformance implementations or calibrated production stacks:

- OSPF-SRv6 originates neighbor LSAs every 2 s, batches pending flood records for 10 ms into multicast packets with every record byte charged, caches shortest-path trees for 500 ms, suppresses sequence duplicates and uses a local distributed LS database to form shortest source routes. On link failure a single-neighbor LFA is admitted by the strict distance inequality and a locally computed remaining SRH is installed. This is an LFA approximation; it does not implement a complete TI-LFA repair-list computation.
- OLSR-L3 sends 1 s HELLOs and 2 s TC advertisements, computes greedy two-hop MPR relays and forwards data by local shortest paths. TC carries the advertising node’s adjacency list; this is broader than standard selector-only TC contents.
- AODV-L3 floods duplicate-suppressed RREQs, returns source-routed RREPs to install next hops, uses 8 s route expiry, 500 ms discovery cooldown and sends RERR to neighbors when data encounters an unreachable next hop. Destination sequence freshness and expanding-ring timers are simplified.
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
| INC-SRv6 | 93.59 | 74.54 | 83.92 | 355636 | 61885425 | 2.00 (0/30) |
| OSPF-SRv6 | 48.28 | 2.29 | 5.17 | 43578 | 76327655 | 5.88 (14/30) |
| AODV-L3 | 91.35 | 50.28 | 79.43 | 429785 | 31454950 | 2.00 (0/30) |
| OLSR-L3 | 26.35 | 1.13 | 2.36 | 37471 | 57263952 | 3.85 (10/30) |
| Q-Routing-L3 | 16.80 | 2.02 | 5.73 | 91011 | 5906188 | 3.95 (9/30) |
| AntHocNet-L3 | 82.24 | 541.62 | 3153.01 | 2554298 | 234339830 | 2.00 (0/30) |
| INC-SRv6-OriginOnly | 89.67 | 144.54 | 627.63 | 449266 | 79478947 | 2.03 (0/30) |
| INC-SRv6-NoClone | 88.43 | 139.93 | 471.93 | 234903 | 47509628 | 2.00 (0/30) |
| INC-SRv6-SmallStep | 94.42 | 1217.26 | 7572.66 | 677237 | 113828471 | 2.00 (1/30) |
| INC-SRv6-NoFastFailover | 40.52 | 4102.10 | 18173.46 | 54373 | 7031389 | 3.04 (3/30) |
| INC-SRv6-uSID | 93.32 | 63.56 | 81.59 | 353750 | 28574130 | 2.00 (0/30) |

### S1_Cruise_15mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 95.36 | 128.02 | 39.03 | 129446 | 21833090 | — (0/0) |
| OSPF-SRv6 | 86.68 | 2.65 | 5.44 | 45396 | 78638662 | — (0/0) |
| AODV-L3 | 96.17 | 51.69 | 3.94 | 229583 | 17062339 | — (0/0) |
| OLSR-L3 | 61.96 | 1.74 | 3.42 | 38107 | 59410216 | — (0/0) |
| Q-Routing-L3 | 30.60 | 2.50 | 6.15 | 120672 | 7675375 | — (0/0) |
| AntHocNet-L3 | 88.16 | 644.88 | 4566.85 | 1841201 | 170363100 | — (0/0) |
| INC-SRv6-OriginOnly | 91.98 | 406.66 | 2793.84 | 181932 | 31495604 | — (0/0) |
| INC-SRv6-NoClone | 90.15 | 272.07 | 785.38 | 98956 | 19466203 | — (0/0) |
| INC-SRv6-SmallStep | 96.01 | 915.87 | 6004.03 | 330109 | 54982955 | — (0/0) |
| INC-SRv6-NoFastFailover | 47.78 | 1181.50 | 7232.23 | 59497 | 8733774 | — (0/0) |
| INC-SRv6-uSID | 95.34 | 131.39 | 21.33 | 124582 | 10192498 | — (0/0) |

### S2_Cruise_25mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 94.56 | 109.90 | 123.36 | 248886 | 43153872 | — (0/0) |
| OSPF-SRv6 | 66.45 | 2.48 | 5.44 | 45648 | 84557537 | — (0/0) |
| AODV-L3 | 93.51 | 58.61 | 17.77 | 360050 | 26386211 | — (0/0) |
| OLSR-L3 | 39.57 | 1.37 | 2.87 | 39128 | 63240058 | — (0/0) |
| Q-Routing-L3 | 23.14 | 2.30 | 6.01 | 106018 | 6842365 | — (0/0) |
| AntHocNet-L3 | 84.91 | 571.32 | 3652.53 | 2294289 | 210656342 | — (0/0) |
| INC-SRv6-OriginOnly | 91.22 | 204.17 | 1157.48 | 326311 | 57544872 | — (0/0) |
| INC-SRv6-NoClone | 88.45 | 200.52 | 738.44 | 165637 | 33278719 | — (0/0) |
| INC-SRv6-SmallStep | 94.76 | 1113.97 | 7261.07 | 530013 | 89427263 | — (0/0) |
| INC-SRv6-NoFastFailover | 42.40 | 2455.89 | 13584.72 | 60113 | 8298091 | — (0/0) |
| INC-SRv6-uSID | 94.39 | 122.05 | 195.34 | 244938 | 19932357 | — (0/0) |

### S3_HighSpeed_35mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 93.79 | 56.87 | 21.48 | 359474 | 62864747 | — (0/0) |
| OSPF-SRv6 | 50.57 | 2.32 | 5.17 | 45794 | 88042505 | — (0/0) |
| AODV-L3 | 91.39 | 33.80 | 41.90 | 456872 | 33423302 | — (0/0) |
| OLSR-L3 | 27.25 | 1.15 | 2.36 | 39741 | 66724499 | — (0/0) |
| Q-Routing-L3 | 17.29 | 2.04 | 5.68 | 93126 | 6091889 | — (0/0) |
| AntHocNet-L3 | 82.63 | 471.53 | 2709.76 | 2678219 | 245959814 | — (0/0) |
| INC-SRv6-OriginOnly | 89.76 | 120.87 | 410.50 | 455152 | 80835011 | — (0/0) |
| INC-SRv6-NoClone | 87.85 | 124.49 | 418.66 | 231256 | 46843962 | — (0/0) |
| INC-SRv6-SmallStep | 94.33 | 1204.73 | 7538.43 | 699141 | 118064954 | — (0/0) |
| INC-SRv6-NoFastFailover | 40.50 | 4154.84 | 17929.86 | 57822 | 7527245 | — (0/0) |
| INC-SRv6-uSID | 93.62 | 52.00 | 33.91 | 356443 | 28907747 | — (0/0) |

### S4_Extreme_45mps

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 92.15 | 63.07 | 9.52 | 464680 | 82189172 | — (0/0) |
| OSPF-SRv6 | 42.00 | 2.12 | 4.96 | 46015 | 90865906 | — (0/0) |
| AODV-L3 | 89.96 | 45.27 | 111.64 | 524243 | 38500952 | — (0/0) |
| OLSR-L3 | 22.13 | 0.98 | 1.94 | 40157 | 68862306 | — (0/0) |
| Q-Routing-L3 | 15.88 | 1.79 | 5.31 | 83018 | 5510582 | — (0/0) |
| AntHocNet-L3 | 79.88 | 640.63 | 3849.41 | 2925154 | 270062321 | — (0/0) |
| INC-SRv6-OriginOnly | 87.87 | 110.78 | 371.64 | 569348 | 102061072 | — (0/0) |
| INC-SRv6-NoClone | 86.66 | 140.87 | 571.49 | 292153 | 59539561 | — (0/0) |
| INC-SRv6-SmallStep | 93.47 | 1304.67 | 8203.25 | 837450 | 142815980 | — (0/0) |
| INC-SRv6-NoFastFailover | 42.15 | 5523.81 | 22408.00 | 53292 | 6774934 | — (0/0) |
| INC-SRv6-uSID | 92.33 | 64.44 | 20.80 | 447904 | 36387432 | — (0/0) |

### S5_SingleHubFault_10pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 94.23 | 110.69 | 53.00 | 230838 | 39744164 | 2.00 (0/10) |
| OSPF-SRv6 | 66.35 | 2.48 | 5.45 | 42862 | 66585657 | 5.90 (0/10) |
| AODV-L3 | 93.61 | 66.70 | 29.45 | 330030 | 24248565 | 2.00 (0/10) |
| OLSR-L3 | 39.47 | 1.38 | 2.91 | 36237 | 49172498 | 4.17 (4/10) |
| Q-Routing-L3 | 24.11 | 2.28 | 5.92 | 104886 | 6667771 | 5.11 (1/10) |
| AntHocNet-L3 | 85.25 | 540.25 | 3490.12 | 2129489 | 194606863 | 2.00 (0/10) |
| INC-SRv6-OriginOnly | 91.13 | 216.42 | 1218.57 | 301363 | 52907119 | 2.00 (0/10) |
| INC-SRv6-NoClone | 89.05 | 185.64 | 868.92 | 159751 | 32001072 | 2.00 (0/10) |
| INC-SRv6-SmallStep | 94.95 | 1075.04 | 7186.89 | 491378 | 82515371 | 2.00 (0/10) |
| INC-SRv6-NoFastFailover | 41.27 | 2441.48 | 13919.90 | 59000 | 8016679 | 3.56 (1/10) |
| INC-SRv6-uSID | 93.96 | 126.57 | 193.77 | 231073 | 18704385 | 2.00 (0/10) |

### S6_SingleHubFault_20pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 94.07 | 125.69 | 122.59 | 215652 | 37022097 | 2.00 (0/10) |
| OSPF-SRv6 | 66.66 | 2.51 | 5.47 | 39819 | 52705259 | 5.80 (0/10) |
| AODV-L3 | 93.73 | 75.30 | 44.86 | 301391 | 22200916 | 2.00 (0/10) |
| OLSR-L3 | 40.12 | 1.41 | 2.91 | 33250 | 38392732 | 5.12 (2/10) |
| Q-Routing-L3 | 25.38 | 2.36 | 6.05 | 104814 | 6576641 | 5.78 (1/10) |
| AntHocNet-L3 | 85.02 | 521.61 | 3335.70 | 1971898 | 179529250 | 2.00 (0/10) |
| INC-SRv6-OriginOnly | 90.69 | 209.09 | 1215.75 | 277969 | 48550353 | 2.00 (0/10) |
| INC-SRv6-NoClone | 89.27 | 199.96 | 887.90 | 153262 | 30608610 | 2.00 (0/10) |
| INC-SRv6-SmallStep | 94.56 | 1071.79 | 6967.29 | 449403 | 75351484 | 2.00 (0/10) |
| INC-SRv6-NoFastFailover | 43.30 | 2335.14 | 13315.50 | 56780 | 7678775 | 3.60 (0/10) |
| INC-SRv6-uSID | 93.66 | 113.18 | 137.90 | 214248 | 17239302 | 2.00 (0/10) |

### S7_SingleAreaFault_20pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 93.71 | 186.76 | 352.16 | 224494 | 38477490 | 2.10 (0/10) |
| OSPF-SRv6 | 64.76 | 2.47 | 5.45 | 39512 | 54963870 | 4.71 (3/10) |
| AODV-L3 | 93.77 | 137.21 | 81.84 | 304909 | 22410913 | 2.00 (0/10) |
| OLSR-L3 | 39.83 | 1.40 | 2.87 | 33043 | 39815202 | 5.17 (4/10) |
| Q-Routing-L3 | 24.26 | 2.26 | 5.87 | 103373 | 6518016 | 5.75 (2/10) |
| AntHocNet-L3 | 84.48 | 610.60 | 3973.52 | 1952339 | 177660300 | 2.20 (0/10) |
| INC-SRv6-OriginOnly | 90.44 | 281.33 | 1721.90 | 288968 | 50379256 | 2.10 (0/10) |
| INC-SRv6-NoClone | 89.05 | 300.02 | 1453.93 | 153573 | 30642837 | 2.00 (0/10) |
| INC-SRv6-SmallStep | 93.93 | 1141.35 | 7440.05 | 457220 | 76433494 | 2.00 (0/10) |
| INC-SRv6-NoFastFailover | 41.30 | 2640.04 | 14687.11 | 57577 | 7800196 | 2.78 (1/10) |
| INC-SRv6-uSID | 93.78 | 176.62 | 429.10 | 217796 | 17520608 | 2.10 (0/10) |

### S8_RepeatedChurn_10pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 94.29 | 109.72 | 112.04 | 253580 | 43767268 | 2.07 (0/30) |
| OSPF-SRv6 | 65.13 | 2.45 | 5.36 | 44613 | 78687750 | 4.86 (9/30) |
| AODV-L3 | 93.41 | 63.15 | 29.19 | 350891 | 25716302 | 2.00 (0/30) |
| OLSR-L3 | 39.02 | 1.37 | 2.87 | 37961 | 58545164 | 4.38 (9/30) |
| Q-Routing-L3 | 22.73 | 2.26 | 6.01 | 104065 | 6696528 | 3.19 (4/30) |
| AntHocNet-L3 | 84.29 | 652.61 | 3825.92 | 2220469 | 203419128 | 2.00 (0/30) |
| INC-SRv6-OriginOnly | 91.24 | 207.61 | 1122.01 | 328276 | 57790846 | 2.00 (0/30) |
| INC-SRv6-NoClone | 89.24 | 214.63 | 854.33 | 169859 | 34141927 | 2.00 (0/30) |
| INC-SRv6-SmallStep | 94.40 | 1052.46 | 6772.83 | 535184 | 90232001 | 2.00 (1/30) |
| INC-SRv6-NoFastFailover | 41.64 | 2419.68 | 13156.60 | 58928 | 8081653 | 3.89 (3/30) |
| INC-SRv6-uSID | 94.38 | 115.22 | 162.95 | 247064 | 20041715 | 2.00 (0/30) |

### S9_RepeatedChurn_20pct

| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |
|---|---:|---:|---:|---:|---:|---:|
| INC-SRv6 | 94.55 | 112.63 | 155.72 | 259831 | 44868104 | 2.13 (0/30) |
| OSPF-SRv6 | 63.60 | 2.44 | 5.39 | 43604 | 73379825 | 5.95 (11/30) |
| AODV-L3 | 93.35 | 65.90 | 67.23 | 340649 | 24995749 | 2.00 (0/30) |
| OLSR-L3 | 38.47 | 1.37 | 2.87 | 36857 | 54350741 | 5.29 (9/30) |
| Q-Routing-L3 | 22.56 | 2.23 | 6.01 | 101506 | 6515253 | 4.65 (4/30) |
| AntHocNet-L3 | 85.08 | 567.76 | 3412.98 | 2192131 | 200600859 | 2.03 (0/30) |
| INC-SRv6-OriginOnly | 91.16 | 210.98 | 1226.15 | 340446 | 59726446 | 2.20 (0/30) |
| INC-SRv6-NoClone | 89.85 | 219.78 | 983.88 | 175798 | 35284122 | 2.00 (0/30) |
| INC-SRv6-SmallStep | 94.19 | 1079.25 | 6794.63 | 526896 | 88539913 | 2.03 (1/30) |
| INC-SRv6-NoFastFailover | 41.68 | 2491.82 | 12988.98 | 58638 | 8013759 | 3.97 (1/30) |
| INC-SRv6-uSID | 94.30 | 123.16 | 202.18 | 253093 | 20454794 | 2.20 (0/30) |

## Paired ablation comparisons

Positive ΔPDR favors full INC-SRv6. Negative Δcontrol means full INC-SRv6 sent fewer control bytes. Intervals span the ten paired seeds.

| Scenario | Comparator | ΔPDR percentage points ±95% CI | Δcontrol bytes |
|---|---|---:|---:|
| S10_HighSpeed_Churn_20pct | INC-SRv6-OriginOnly | 3.92 ± 0.62 | -17593522 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-NoClone | 5.16 ± 0.59 | 14375797 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-SmallStep | -0.83 ± 0.67 | -51943046 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-NoFastFailover | 53.07 ± 1.83 | 54854036 |
| S10_HighSpeed_Churn_20pct | INC-SRv6-uSID | 0.26 ± 0.42 | 33311294 |
| S1_Cruise_15mps | INC-SRv6-OriginOnly | 3.37 ± 0.86 | -9662514 |
| S1_Cruise_15mps | INC-SRv6-NoClone | 5.20 ± 1.04 | 2366886 |
| S1_Cruise_15mps | INC-SRv6-SmallStep | -0.65 ± 1.26 | -33149866 |
| S1_Cruise_15mps | INC-SRv6-NoFastFailover | 47.58 ± 2.36 | 13099316 |
| S1_Cruise_15mps | INC-SRv6-uSID | 0.02 ± 0.85 | 11640591 |
| S2_Cruise_25mps | INC-SRv6-OriginOnly | 3.34 ± 0.87 | -14391000 |
| S2_Cruise_25mps | INC-SRv6-NoClone | 6.10 ± 1.03 | 9875153 |
| S2_Cruise_25mps | INC-SRv6-SmallStep | -0.20 ± 0.81 | -46273392 |
| S2_Cruise_25mps | INC-SRv6-NoFastFailover | 52.16 ± 1.88 | 34855780 |
| S2_Cruise_25mps | INC-SRv6-uSID | 0.16 ± 0.67 | 23221514 |
| S3_HighSpeed_35mps | INC-SRv6-OriginOnly | 4.03 ± 0.61 | -17970264 |
| S3_HighSpeed_35mps | INC-SRv6-NoClone | 5.94 ± 0.74 | 16020786 |
| S3_HighSpeed_35mps | INC-SRv6-SmallStep | -0.54 ± 0.86 | -55200207 |
| S3_HighSpeed_35mps | INC-SRv6-NoFastFailover | 53.28 ± 2.11 | 55337502 |
| S3_HighSpeed_35mps | INC-SRv6-uSID | 0.17 ± 0.45 | 33957000 |
| S4_Extreme_45mps | INC-SRv6-OriginOnly | 4.28 ± 0.80 | -19871901 |
| S4_Extreme_45mps | INC-SRv6-NoClone | 5.49 ± 0.55 | 22649611 |
| S4_Extreme_45mps | INC-SRv6-SmallStep | -1.32 ± 0.74 | -60626808 |
| S4_Extreme_45mps | INC-SRv6-NoFastFailover | 49.99 ± 1.96 | 75414237 |
| S4_Extreme_45mps | INC-SRv6-uSID | -0.18 ± 0.57 | 45801740 |
| S5_SingleHubFault_10pct | INC-SRv6-OriginOnly | 3.10 ± 0.46 | -13162955 |
| S5_SingleHubFault_10pct | INC-SRv6-NoClone | 5.18 ± 1.11 | 7743092 |
| S5_SingleHubFault_10pct | INC-SRv6-SmallStep | -0.72 ± 0.70 | -42771207 |
| S5_SingleHubFault_10pct | INC-SRv6-NoFastFailover | 52.97 ± 1.86 | 31727485 |
| S5_SingleHubFault_10pct | INC-SRv6-uSID | 0.27 ± 0.49 | 21039779 |
| S6_SingleHubFault_20pct | INC-SRv6-OriginOnly | 3.38 ± 0.85 | -11528256 |
| S6_SingleHubFault_20pct | INC-SRv6-NoClone | 4.80 ± 0.86 | 6413488 |
| S6_SingleHubFault_20pct | INC-SRv6-SmallStep | -0.49 ± 0.79 | -38329387 |
| S6_SingleHubFault_20pct | INC-SRv6-NoFastFailover | 50.77 ± 1.86 | 29343322 |
| S6_SingleHubFault_20pct | INC-SRv6-uSID | 0.41 ± 0.64 | 19782795 |
| S7_SingleAreaFault_20pct | INC-SRv6-OriginOnly | 3.28 ± 0.67 | -11901766 |
| S7_SingleAreaFault_20pct | INC-SRv6-NoClone | 4.66 ± 0.88 | 7834653 |
| S7_SingleAreaFault_20pct | INC-SRv6-SmallStep | -0.22 ± 0.58 | -37956004 |
| S7_SingleAreaFault_20pct | INC-SRv6-NoFastFailover | 52.42 ± 2.81 | 30677294 |
| S7_SingleAreaFault_20pct | INC-SRv6-uSID | -0.06 ± 0.66 | 20956882 |
| S8_RepeatedChurn_10pct | INC-SRv6-OriginOnly | 3.04 ± 0.74 | -14023578 |
| S8_RepeatedChurn_10pct | INC-SRv6-NoClone | 5.04 ± 1.20 | 9625341 |
| S8_RepeatedChurn_10pct | INC-SRv6-SmallStep | -0.12 ± 0.55 | -46464733 |
| S8_RepeatedChurn_10pct | INC-SRv6-NoFastFailover | 52.65 ± 2.54 | 35685615 |
| S8_RepeatedChurn_10pct | INC-SRv6-uSID | -0.10 ± 0.42 | 23725553 |
| S9_RepeatedChurn_20pct | INC-SRv6-OriginOnly | 3.40 ± 0.78 | -14858343 |
| S9_RepeatedChurn_20pct | INC-SRv6-NoClone | 4.71 ± 0.63 | 9583982 |
| S9_RepeatedChurn_20pct | INC-SRv6-SmallStep | 0.37 ± 0.74 | -43671810 |
| S9_RepeatedChurn_20pct | INC-SRv6-NoFastFailover | 52.87 ± 2.18 | 36854344 |
| S9_RepeatedChurn_20pct | INC-SRv6-uSID | 0.25 ± 0.30 | 24413310 |

## Evidence-based findings

- S10_HighSpeed_Churn_20pct: INC-SRv6 PDR 93.59%; highest mean PDR is INC-SRv6-SmallStep (94.42%). Mean geometric degree is 14.88.
- S1_Cruise_15mps: INC-SRv6 PDR 95.36%; highest mean PDR is AODV-L3 (96.17%). Mean geometric degree is 15.09.
- S2_Cruise_25mps: INC-SRv6 PDR 94.56%; highest mean PDR is INC-SRv6-SmallStep (94.76%). Mean geometric degree is 15.21.
- S3_HighSpeed_35mps: INC-SRv6 PDR 93.79%; highest mean PDR is INC-SRv6-SmallStep (94.33%). Mean geometric degree is 14.88.
- S4_Extreme_45mps: INC-SRv6 PDR 92.15%; highest mean PDR is INC-SRv6-SmallStep (93.47%). Mean geometric degree is 14.79.
- S5_SingleHubFault_10pct: INC-SRv6 PDR 94.23%; highest mean PDR is INC-SRv6-SmallStep (94.95%). Mean geometric degree is 15.21.
- S6_SingleHubFault_20pct: INC-SRv6 PDR 94.07%; highest mean PDR is INC-SRv6-SmallStep (94.56%). Mean geometric degree is 15.21.
- S7_SingleAreaFault_20pct: INC-SRv6 PDR 93.71%; highest mean PDR is INC-SRv6-SmallStep (93.93%). Mean geometric degree is 15.21.
- S8_RepeatedChurn_10pct: INC-SRv6 PDR 94.29%; highest mean PDR is INC-SRv6-SmallStep (94.40%). Mean geometric degree is 15.21.
- S9_RepeatedChurn_20pct: INC-SRv6 PDR 94.55%; highest mean PDR is INC-SRv6 (94.55%). Mean geometric degree is 15.21.

INC-SRv6 scenario mean PDR ranges from 92.15% to 95.36%. The measured ranking is specific to this sparse, mobile, relay-fault workload. It does not establish universal protocol superiority.

## CPU microbenchmark

Host `SCIserver`, Python 3.10.13, 20000 iterations per repeat, 7 measured repeats after one warm-up. Clock: process CPU time.

| Pipeline case | ns/packet (median) | Mpps |
|---|---:|---:|
| four_stage_forward | 31205.0 | 0.03205 |
| four_stage_link_down | 85506.2 | 0.01170 |
| ack_suffix_and_pointer | 11239.4 | 0.08897 |

The microbenchmark includes Python object copying and table operations, and excludes DES event scheduling, NIC I/O and real hardware SRH processing. Mpps is only the reciprocal of measured CPU time and is not network forwarding capacity.

## Limitations and interpretation

SRv6 wire sizes charge only populated SRH SIDs (16-byte SID or 4-byte uSID stride); reserved empty slots are local capacity. Non-SRv6 DATA charges 40-byte IPv6 plus 512-byte payload. HELLO and other baseline controls charge IPv6 plus explicit protocol body bytes. Multicast uses a sender FIFO, one serialization charge, independent receiver copies and current-link delivery checks. LSA/TC batching models no MTU fragmentation. The 16-hop stack bounds exploration; disconnected flows, stale neighbors and early convergence suppression can keep source packets pending until the horizon. The 10 s drain is finite and remaining pending payloads count as undelivered. A source without a confident route retries discovery on a 250 ms maintenance tick as well as on new arrivals. A relay without candidates drops a payload. Generation IDs are collision-free 32-bit counters within each simulated run, mapped to the originating request metadata rather than bit-packing three unbounded node/sequence fields.

No MAC contention, radio interference, energy, heterogeneous capacity, packet corruption, hardware acceleration, production control-plane implementation cost or security behavior is modeled. Mobility is deterministic seeded random waypoint with continuous leg boundaries; failure victims exclude every flow endpoint; central faults select highest-degree relays at t=15 s, area victims are nearest a seeded router position, and churn cohorts are independently seeded samples per outage. These choices must accompany reuse of the results.

Raw per-seed records under results/runs/ permit auditing overhead, delivery cohorts, censoring and failure diagnostics. results/campaign_summary.json contains provenance, aggregation and paired confidence intervals. No LaTeX manuscript is produced.
