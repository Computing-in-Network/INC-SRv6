# Pure L3 simulator and campaign

This implementation uses only the Python standard library (Python 3.10 or newer).
Run simulation workloads on node09, as required by AGENTS.md.

```bash
rsync -az --exclude=.git --exclude=__pycache__ --exclude=.runtime --exclude=results ./ node09:/home/rzy/INC-SRv6/
ssh node09
cd /home/rzy/INC-SRv6
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 scripts/benchmark_srh_pipeline.py
python3 scripts/run_campaign.py --workers 44 --resume
python3 scripts/benchmark_link_state.py
python3 scripts/audit_results.py
```

The default campaign runs all eleven protocols for ten scenarios and ten seeds:
1,100 protocol runs. A worker owns a scenario/seed pair and shares its exact
geometric contact intervals across protocols. Routing state and random number
streams are reset for every protocol. Protocol-specific random draws subsequently
diverge; mobility, endpoints and flow timing remain identical.

`--resume` reuses a raw result only if its source fingerprint matches the current
simulator and runner. The fingerprint includes every simulator Python module and
the campaign script. Partial runs are written atomically. A failing worker makes
the campaign exit with an error rather than silently omitting results.

For a smoke campaign on node09:

```bash
python3 scripts/run_campaign.py --workers 2 --seeds 1001 --scenarios S1_Cruise_15mps --output results/smoke
```

Refresh aggregation and the analysis report from complete raw results:

```bash
python3 scripts/run_campaign.py --analyze-only
```

Copy all results back with:

```bash
rsync -az node09:/home/rzy/INC-SRv6/results/ /home/ubuntu/INC-SRv6/results/
```

The modules are:

- `packet.py`: IPv6 fields, SRH representation, allocation, compaction, dynamic
  SID writes, pointer exhaustion and reverse ACK construction.
- `learning.py`: per-node neighbor membership, normalized per-destination weights,
  batch priors, lazy aging, suffix reinforcement and learning deduplication.
- `topology.py`: deterministic 3D waypoint legs, exact quadratic contact interval
  boundaries, event lists, outage cohorts and paired traffic schedules.
- `engine.py`: event heap, active geometric adjacency sets, node availability,
  per-directed-link FIFO queues, serialization, propagation, delivery and metrics.
- `protocols.py`: all forwarding engines using the common L3 pipe.

## Four-Stage SRv6 Packet & Pointer Processing Workflow

1. Stage 1: Ingress SRH Suffix Learning.
2. Stage 2: Confidence-Gated Next-Hop Selection & Bounded Cloning.
3. Stage 3: SL Pointer Advancement & Dynamic SID Write.
4. Stage 4: L3 Link-Down Fast Failover & Table Aging.

Integer node IDs stand for SIDs. Unused reserved SRH slots are local capacity;
only populated SIDs consume wire bytes. L3 baseline DATA carries IPv6 plus payload. No global route oracle is available to a routing engine. Its use of the
current physical interface set is limited to HELLO transmission; forwarding
candidates use learned, potentially stale neighbor state. Local control-plane
computation has zero simulated time, except for the common per-transmission
20 µs processing charge. Actual Python CPU cost is reported separately.

The baseline descriptions in SPEC.md leave timers and several algorithm details
open. `results/ANALYSIS_REPORT.md` records the selected parameters and limits of
the engineering baseline implementations. In particular, the OSPF comparison
uses a connected alternate with a local LS tail excluding the repair node, rather than a full production TI-LFA stack. The uSID
variant is a wire-stride comparison rather than a compressed-SID interoperability
implementation. Q estimates are learned through charged feedback messages.

Results include per-seed records, mean metrics and seed confidence intervals,
paired differences, cohort-based fault recovery with explicit censoring, and
microbenchmark provenance. Faults affect relays only; all flow endpoints are protected.
Delivered-only latency and finite pending-buffer drain must be considered when
comparing protocols. No LaTeX paper is part of this implementation.


## Audit corrections

Stage 1 deduplicates by generation, direction and target, and records hop distance
per target and upstream neighbor. A longer branch cannot replace a confident
shorter route unless repair is active. Destinations acknowledge the first arriving
exploration of each generation. Incoming DATA also teaches its traversed suffix.
Confident DATA forwarding refreshes the route timestamp and activity timestamp;
aging pauses while activity recurs within 250 ms, then resumes lazily. New priors
are capped at 8% and preserve the 0.53 confidence margin when available. Relays
probe at most every 250 ms; sources retain the 50 ms cooldown.

HELLO, LSA/TC and RREQ use one charged L3 multicast transmission delivered to
currently connected neighbors. Each sender has a separate multicast FIFO with
the same rate, processing delay, bound and in-flight contact check as unicast.
LS advertisements pending at a router are batched for 10 ms into one multicast;
all record bytes are charged. The model has no MTU/fragmentation layer. OLSR
carries a common selected-relay set for a multicast, so every neighbor installs
the records but only selected neighbors relay. Shortest-path parent trees, including
LFA queries, share a 1 s cache snapshot. These timers are simulated control
plane delays and are included in delivery results.

The logical SRH pointer reserves 17 positions for a 16-hop limit. Wire size is
40 + 8 + stride times the number of populated positions + payload for SRv6,
while non-SRv6 DATA is 40 + payload. AODV-L3 uses scalar next hops and IP hop limits; it does not inspect or update
the logical SRH suffix. The other L3 comparison engines retain local path bookkeeping.
Controls outside EXPLORE/ACK use IPv6 plus their explicit protocol body bytes.


Run `benchmark_link_state.py` after the campaign workers exit. It measures two
full 50 s simulations without campaign contention, excluding shared topology
precomputation. The artifact audit records this timing separately from correctness
checks. `results/AUDIT_FIX_REPORT.md` maps the audit corrections to regression tests
and states whether the less-than-1.5-second runtime target was met.


## Second audit corrections

Failed EXPLORE branches retry the same generation without cloning. Only DATA
failures bypass discovery cooldown. Sources buffer DATA unless confidence is
strictly above 0.51. Relays forward DATA through the best loop-free candidate and
probe when unconfident. EXPLORE selection ranks least-probed neighbors first,
then rounded weight and seeded random ties; confident relays keep a single best
next hop. Pending queues evict oldest beyond 64 packets per destination and
expire waits greater than 1 s on ticks and before release. ACK learning releases
confident packets after checking each packet's own candidate set.

AODV-L3 requests carry no path vector. First-arriving requests install scalar
reverse hops; replies use those hops and drop if missing or down. DATA uses the
scalar next hop and IPv6 hop limit, including when it would revisit an upstream
node. Upstream precursor errors invalidate routes; only affected sources start
rediscovery. Ant forwarding retains its separate path and pheromone behavior.

Link-state trees refresh at most once per second. All forward destinations share
a tree, and failover shares one reverse tree per destination across every
alternate rather than performing separate neighbor searches.
