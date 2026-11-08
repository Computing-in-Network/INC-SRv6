# INC-SRv6 Engineering Specification (`SPEC.md`)

## 1. System Overview & Pure L3 UAV Network Model

We evaluate **INC-SRv6** in a **pure Network-Layer (L3) Discrete-Event Simulator (DES)** in Python (`src/inc_srv6/`) for **Large-Scale 3D Dynamic UAV Networks**, completely decoupled from L2 MAC contention/CSMA retries:

- **3D UAV Swarm Topology**:
  - `N = 200` UAV routers in a `1500 m x 1500 m x 300 m` 3D airspace, L3 direct communication range `R = 220 m`.
  - Piecewise-linear 3D waypoint mobility generated deterministically per seed (`duration = 40.0 s`, `drain = 10.0 s`, total horizon `50.0 s`).
  - Precompute or cache exact 3D geometric link availability intervals `(u, v)` per `(seed, mobility_profile)` so L3 reachability checks are $O(1)$.
- **Pure L3 Point-to-Point Forwarding Pipe (No MAC Layer)**:
  - Each active directed link `(u -> v)` has L3 data rate `C_link = 10 Mbps`, propagation delay `dist(u, v) / 3e8`, per-hop L3 SRH processing delay `d_proc = 20 us`, and a per-interface L3 FIFO transmit queue (`max_queue_pkts = 128`).
  - **Packet Wire Size**:
    - IPv6 Base Header: `40 bytes`.
    - RFC 8754 SRH Header: `8 bytes` fixed header + `stride_bytes * populated_segment_count` (empty reserved slots are local capacity) (default `stride_bytes = 16` for standard 128-bit SIDs; also support `stride_bytes = 4` for RFC 9602 32-bit uSID compression comparison).
    - UDP/Payload: `512 bytes` for data packets (`40` concurrent CBR flows at `32 kbps` each = `8 pkts/s/flow`, staggered start in `[2.0, 4.0] s`), `0 bytes` payload for pure SRv6 control packets (`EXPLORE`, `ACK`); HELLO and baseline controls carry IPv6 plus their explicit protocol bodies. Non-SRv6 DATA uses IPv6 plus payload without an SRH.
  - **L3 Egress Link-State Check**:
    - When node `u` dequeues or transmits an L3 packet to next-hop `v` (where `IPv6.DA == SID(v)`), it checks L3 link availability `(u, v)` at current time `t` (both nodes up and distance $\le R$).
    - If `(u, v)` is down at transmission time, the L3 egress check immediately reports `L3_NEXT_HOP_UNREACHABLE(v)` to the L3 routing engine on node `u`.

---

## 2. SRv6 SRH Data Structure & Four-Stage `SL`-Pointer Workflow

Every INC-SRv6 packet carries an IPv6 header (`src`, `dst` = active `IPv6.DA`, `hop_limit`) and an **SRv6 Segment Routing Header (`SRH`)**:
- `routing_type = 4`
- `segments_left (SL)`: integer pointer into `segment_list` (`0 <= SL <= last_entry`)
- `last_entry (LE)`: `len(segment_list) - 1`
- `flags`: packet mode in `{"EXPLORE", "ACK", "DATA"}`
- `tag_gen_id`: 32-bit exploration generation ID `(origin, dest, seq)`
- `tag_split_budget`: remaining in-network branch clone budget $b \in \{0, 1, 2\}$
- `segment_list[0 .. LE]`: ordered array of node SIDs where **`segment_list[0]` is ALWAYS the final target SID** of the current direction, **`segment_list[LE]` is the origin SID**, and **`IPv6.DA` ALWAYS equals `segment_list[SL]`**.

### Stage 1: Ingress SRH Suffix Inspection & In-Packet Table Updating
Each node `i` maintains:
1. Active neighbor set $\mathcal{N}_i(t)$ refreshed by periodic L3 `HELLO` beacons (`hello_interval = 1.0 s`, `neighbor_timeout = 3.2 s`) and incoming L3 packets.
2. Normalized next-hop weight table $P_i(D, j)$ for destination $D$ and neighbor $j \in \mathcal{N}_i(t)$ ($\sum_{j \in \mathcal{N}_i} P_i(D, j) = 1$).
   - **New Neighbor Initialization**: Without a confident non-repair route, new neighbors receive exact uniform prior $1/m$ and existing weights scale proportionally by $(m-m_{\text{new}})/m$. With a confident non-repair route, cap total new share at $\min(m_{\text{new}}/m, 0.08)$ and reduce it further to preserve the $\theta+0.02$ margin where available; split that share equally and scale existing weights by one minus that share.
   - **Lazy Exponential Aging**: Before reading or updating $P_i(D, \cdot)$ at time $t$, decay weights toward uniform $1/m$ over elapsed $\Delta t = t - t_{\text{last}}(D)$:
     $$P_i(D, j) \leftarrow \frac{1}{m} + \left(P_i(D, j) - \frac{1}{m}\right)\exp\left(-\frac{\Delta t}{\tau}\right), \quad \tau = 8.0\,\text{s}$$
3. **In-Packet Suffix Learning from `segment_list[SL + 1 .. LE]`**:
   - When an `EXPLORE`, `ACK`, or `DATA` packet arrives at node `i` (where `segment_list[SL] == i`), the traversed upstream path is stored in the slice **`segment_list[SL + 1 .. LE]`**, and the immediate upstream sender is $u = \text{segment\_list}[\text{SL} + 1]$.
   - For every index $m \in [\text{SL} + 1, \text{LE}]$, let target node be $V = \text{segment\_list}[m]$ and hop distance be $h = m - \text{SL} \ge 1$.
   - Node `i` updates its weight table for target $V$ via neighbor $u$ (deduplicated per `(tag_gen_id, direction, V)`):
     $$\alpha(h) = \min\left(\alpha_0,\; \theta_{\text{floor}} + \frac{\max(0, \alpha_0 - \theta_{\text{floor}})}{h}\right), \quad \theta = 0.51,\; \theta_{\text{floor}} = 0.52,\; \alpha_0 = 0.85$$
     $$P_i(V, j) \leftarrow (1 - \alpha(h)) P_i(V, j) + \alpha(h)\mathbf{1}[j = u], \quad \forall j \in \mathcal{N}_i(t)$$
   - If $P_i(V, u) > \theta$, clear any `needs_repair[V]` flag on node `i`.

### Stage 2: Confidence-Gated Next-Hop Lookup & Bounded SRH Cloning
Let final destination of the packet be $D = \text{segment\_list}[0]$.
- **Loop-Free Candidate Filtering via SRH**: Exclude all nodes already present in the traversed suffix `segment_list[SL .. LE]` from $\mathcal{N}_i(t)$, yielding loop-free candidate set $\mathcal{C}_i(D)$.
- **Confidence Gate ($\theta = 0.51$)**:
  - Node `i` is **confident** for $D$ iff `not needs_repair[D]` and $\max_{j \in \mathcal{C}_i(D)} P_i(D, j) > \theta$.
  - **For `DATA` packets**:
    - At source `S`: if confident, send `DATA` immediately; if not confident, enqueue `DATA` in `pending_buffer[D]` and trigger an `EXPLORE` packet (subject to per-destination cooldown `50 ms`).
    - At intermediate relay `i`: select best candidate $j^* = \arg\max_{j \in \mathcal{C}_i(D)} P_i(D, j)$ to forward `DATA`; if not confident, also trigger an on-demand `EXPLORE` probe (cooldown `250 ms`). Confident DATA forwarding refreshes the destination timestamp and activity freshness.
  - **For `EXPLORE` packets**:
    - If `tag_gen_id` was already forwarded by node `i` (convergent branch), stop after Stage 1 learning (do not re-forward).
    - If node `i` is **confident** for $D$: forward a single `EXPLORE` copy to $j^* = \arg\max_{j \in \mathcal{C}_i(D)} P_i(D, j)$ **without decrementing `tag_split_budget`**.
    - If node `i` is **not confident** for $D$:
      - If `tag_split_budget > 0` and $|\mathcal{C}_i(D)| \ge 2$: select 2 distinct candidates $(v_1, v_2)$ using $\epsilon$-greedy selection ($\epsilon = 0.10$: with probability $1-\epsilon$ pick highest-weight candidate, with probability $\epsilon$ pick uniformly among remaining candidates) and **clone** the SRH packet into 2 branches, setting `tag_split_budget <- tag_split_budget - 1` on both clones.
      - Otherwise (`tag_split_budget == 0` or $|\mathcal{C}_i(D)| == 1$): forward 1 copy via $\epsilon$-greedy selection.

### Stage 3: `SL` Pointer Decrement & Dynamic SID Write / Reverse `SRH-ACK`
All forwarding operations manipulate `segment_list` and `SL`:
- **Originating `EXPLORE` or `DATA` at Source `S` (Max Hops $H_{\max} = 16$)**:
  - Allocate `segment_list` of length $H_{\max} + 1$ (`LE = H_{\max}`).
  - Set `segment_list[0] = D` (final destination) and `segment_list[LE] = S` (origin), `SL = LE`.
- **Advancing `SL` to Next Hop $v$ at Node `i` (`EXPLORE` or `DATA`)**:
  - **Case A (Direct Delivery: $v == D == \text{segment\_list}[0]$)**:
    - Compact the unused middle slots so `segment_list` holds the exact traversed path `[D, i, ..., S]`, set **`SL = 0`**, and update **`IPv6.DA = segment_list[0] = D`**. Transmit to $D$.
  - **Case B (Intermediate Relay: $v \neq D$)**:
    - If `SL <= 1`, the SRH segment stack is exhausted (drop with reason `srh_sl_exhausted`).
    - Otherwise, decrement **`SL <- SL - 1`**, write **`segment_list[SL] = v`**, and update **`IPv6.DA = segment_list[SL] = v`**. Transmit to $v$.
- **Target Endpoint Action (`SL == 0` at Destination $D$)**:
  - If `flags == "DATA"`: deliver payload to upper layer and record end-to-end latency.
  - If `flags == "EXPLORE"`: after Stage 1 learning, acknowledge only the first arriving branch of each generation; construct a reverse **`SRH-ACK`** directly from the received `segment_list = [D, v_{H-1}, ..., v_1, S]`:
    - Reverse the array into `ack_segment_list = [S, v_1, ..., v_{H-1}, D]` so `ack_segment_list[0] = S` (return destination) and `ack_segment_list[LE] = D` (`LE = H`).
    - Set **`SL = H - 1`** and **`IPv6.DA = ack_segment_list[SL] = v_{H-1}`**, `flags = "ACK"`, and transmit to $v_{H-1}$.
- **Deterministic `SL` Decrement on `SRH-ACK` (`flags == "ACK"`)**:
  - When node `i` receives `SRH-ACK` (`ack_segment_list[SL] == i`):
    - Execute Stage 1 suffix learning on `ack_segment_list[SL + 1 .. LE]` (which learns forward routes toward $D$ and all downstream relays!).
    - Release any queued `DATA` packets in `pending_buffer` whose destination now has a confident route.
    - If `SL > 0`: decrement **`SL <- SL - 1`**, set **`IPv6.DA = ack_segment_list[SL]`**, and forward to `IPv6.DA`.

### Stage 4: L3 Link-Down Fast Failover (`L3_NEXT_HOP_UNREACHABLE`)
When node `i` attempts to transmit a packet to `v = IPv6.DA` and the L3 egress check reports link `(i, v)` is down:
1. Remove `v` from active neighbor set $\mathcal{N}_i(t)$ (or clamp $P_i(\cdot, v)$ and renormalize remaining neighbors) and set `needs_repair[D] = True` for the packet's destination $D$.
2. If the packet is `DATA` or `EXPLORE`: restore `SL` to node `i`'s slot, immediately trigger an on-demand `EXPLORE` packet for $D$ (bypassing cooldown) across the remaining active neighbors $\mathcal{N}_i(t) \setminus \{v\}$, and if another candidate exists in $\mathcal{C}_i(D)$, re-attempt forwarding or buffer at source.

---

## 3. Pure L3 Comparison Baselines & Ablation Variants

Implement all protocols inside the exact same L3 simulator (`src/inc_srv6/`):
1. **`INC-SRv6` (Proposed)**: Full 4-stage SRH + `SL` workflow (`theta = 0.51`, `alpha0 = 0.85`, `B = 2`, `tau = 8.0 s`, `stride_bytes = 16`).
2. **`OSPF-SRv6` (Control-Plane SRv6 / TI-LFA Baseline)**: Periodic link-state advertisement flooding (`lsa_interval = 2.0 s`) + source-routed SRv6 shortest path with 1-hop LFA backup when primary next hop fails.
3. **`AODV-L3` (Reactive L3 Baseline)**: Broadcast RREQ flooding, unicast RREP route setup, and L3 link-down RERR notification.
4. **`OLSR-L3` (Proactive L3 Baseline)**: Periodic HELLO (`1.0 s`) and TC topology broadcast (`2.0 s`) with shortest-path forwarding table computation.
5. **`Q-Routing-L3` (Single-Hop RL Baseline)**: Online 1-hop Q-value update $Q_i(D, v) \leftarrow (1-\eta)Q_i(D,v) + \eta (d_{i,v} + \min_w Q_v(D, w))$ on every L3 packet + $\epsilon$-greedy exploration.
6. **`AntHocNet-L3` (Multi-Agent Ant Baseline)**: Reactive/proactive forward ants, backward ants updating pheromone tables, and periodic pheromone diffusion.

### Ablation & Header Variants for `INC-SRv6`:
- `INC-SRv6-OriginOnly`: Stage 1 only learns the origin `segment_list[LE]` instead of the full traversed slice `segment_list[SL+1 .. LE]`.
- `INC-SRv6-NoClone` (`B = 0`): Single-path exploration only (no SRH cloning in Stage 2).
- `INC-SRv6-SmallStep`: Uses $\alpha(h) = 0.35 / h$ (cannot cross $\theta = 0.51$ in a single feedback pass).
- `INC-SRv6-NoFastFailover`: Disables Stage 4 immediate L3 link-down re-exploration (relies only on HELLO timeout).
- `INC-SRv6-uSID`: Uses RFC 9602 32-bit compressed micro-SID (`stride_bytes = 4`) instead of 128-bit SIDs (`stride_bytes = 16`).

---

## 4. Experiment Campaign & Required Outputs

Run on `node09` with `multiprocessing` across **10 scenarios x 10 seeds (seeds `1001..1010`)**:
1. `S1_Cruise_15mps`: Normal 3D UAV cruise (`10–20 m/s`), no node failures.
2. `S2_Cruise_25mps`: Medium-high speed 3D UAV cruise (`20–30 m/s`), no node failures.
3. `S3_HighSpeed_35mps`: High-speed 3D tactical maneuver (`30–40 m/s`), no node failures.
4. `S4_Extreme_45mps`: Extreme 3D maneuver (`35–50 m/s`), no node failures.
5. `S5_SingleHubFault_10pct`: `20–30 m/s` + 10% central relay UAVs fail at `t = 15 s`.
6. `S6_SingleHubFault_20pct`: `20–30 m/s` + 20% central relay UAVs fail at `t = 15 s`.
7. `S7_SingleAreaFault_20pct`: `20–30 m/s` + 20% spatially clustered UAVs fail at `t = 15 s`.
8. `S8_RepeatedChurn_10pct`: `20–30 m/s` + 10% UAVs go down at `t = 12, 22, 32 s` for `4 s` each.
9. `S9_RepeatedChurn_20pct`: `20–30 m/s` + 20% UAVs go down at `t = 12, 22, 32 s` for `4 s` each.
10. `S10_HighSpeed_Churn_20pct`: `30–40 m/s` + 20% repeated churn at `t = 12, 22, 32 s`.

Generate the fixed flows before selecting failures. All failure victims must be non-endpoint relays; no source or destination may be selected.

### Deliverables to Commit & Push to `unicorners-compin/INC-SRv6`:
1. Clean modular Python code in `src/inc_srv6/` and unit tests in `tests/test_inc_srv6.py` verifying every `SL` pointer transition, full-prefix SRH slice learning, bounded cloning, and L3 fast failover.
2. Microbenchmark script `scripts/benchmark_srh_pipeline.py` measuring per-packet CPU execution time (ns / Mpps) of the 4-stage SRH + `SL` pipeline on `node09`.
3. Full campaign runner `scripts/run_campaign.py` and aggregated summary `results/campaign_summary.json` + human-readable engineering report `results/ANALYSIS_REPORT.md` (with tables of PDR, mean/$p_{95}$ delay, control overhead bytes/packets, post-fault recovery time, and ablation comparisons).


## 5. Engineering audit amendment (2026-11-08)

This amendment supersedes conflicting learning, flood, failure-victim and wire-size
clauses above, following the implementation audit.

- Stage 1: Ingress SRH Suffix Learning includes DATA. Reinforcement deduplicates
  by `(tag_gen_id, flags, target)`, across all upstream branches. Record hop distance
  per target/neighbor, and reject a longer detour when a strictly shorter confident
  route exists outside repair. A destination answers only the first arriving
  EXPLORE of each generation, while inspecting every branch for suffix learning.
- Stage 2: Confidence-Gated Next-Hop Selection & Bounded Cloning refreshes active
  DATA destinations. Preserve freshness during repeated forwarding within 250 ms;
  resume lazy aging after inactivity. New-neighbor priors cap total new share at
  `min(k_new/total, 0.08)` for confident non-repair destinations and preserve the
  `theta+0.02` margin where available. Otherwise use exact `1/total` new priors.
  Source discovery cooldown is 50 ms; intermediate DATA relays use 250 ms.
- Stage 3: SL Pointer Advancement & Dynamic SID Write retains the 16-hop logical
  capacity. Empty reserved slots do not consume wire bytes: SRv6 charges
  `40 + 8 + stride * populated_segment_count + payload`. Non-SRv6 DATA charges
  `40 + payload`; other L3 controls charge IPv6 plus explicit protocol body bytes.
  The in-memory SRH is a logical path representation; the model does not serialize
  or claim interoperability of an RFC wire encoder with omitted reserved slots.
- Stage 4: L3 Link-Down Fast Failover & Table Aging retains egress checks. Generate
  flows before selecting failures; all sources and destinations are protected.
  Failure cohorts contain only relays (cap the requested count if too few relays
  exist in reduced test topologies).
- HELLO, LSA/TC and RREQ use one L3 link-local multicast packet per transmission,
  one wire-size/serialization charge, and delivery to all currently connected
  neighbors with independent packet copies and propagation delays. Each sender
  has a multicast FIFO with the same rate, processing delay and bound as unicast.
  Pending LS records batch for 10 ms; every carried record byte is charged. MTU
  fragmentation is outside this model. LS trees reuse a 500 ms local graph snapshot;
  LFA distance queries share reverse trees across alternate neighbors.


## 6. Second code audit amendment (2026-11-08)

This amendment supersedes conflicting forwarding and cache clauses above.

- Failed EXPLORE branches restore the egress snapshot and retry the best remaining
  candidate with zero split budget and the same generation; they never originate
  another exploration. Only failed DATA may bypass the discovery cooldown.
- All pending queues have a per-destination limit of 64 packets with oldest-first
  overflow drops. Waits greater than 1 s expire on ticks and before release, using
  the enqueue timestamp (packet birth as fallback). This applies at relays too.
- Unconfident INC-SRv6 DATA may use only a candidate with learned hop history and
  weight strictly above the current uniform neighbor prior; otherwise it buffers
  and triggers discovery. ACK learning releases confident pending DATA.
- AODV-L3 carries scalar request origin, destination and hop count, installs a
  scalar reverse hop from the first RREQ per generation, returns RREP through
  reverse hops, and forwards DATA using only its scalar route and IP hop limit.
  Missing/down reverse hops drop replies. RERR follows upstream precursors;
  only affected sources originate rediscovery. SRH suffix filtering and source
  routing are not used by AODV-L3.
- LS graph snapshots refresh at most once per second. All forward destinations
  share one BFS tree per snapshot. Alternate repair tails share one reverse tree
  per destination excluding the repair router; select a connected alternate with
  a valid tail without separate BFS searches for each neighbor. This engineering
  repair is not the strict distance-inequality LFA admission test.


## 7. Final confidence and exploration correction (2026-11-08)

This correction supersedes the above-prior DATA backup and epsilon-greedy
EXPLORE selection clauses above.

- Stage 2: Confidence-Gated Next-Hop Selection & Bounded Cloning requires source
  DATA confidence strictly above 0.51, including SmallStep and DATA retries.
  Unconfident sources buffer and explore; no learned-backup exception applies.
- Relays forward DATA through their best loop-free candidate even without
  confidence and trigger discovery with the 250 ms cooldown (bypassed on retry).
  With no candidates, source DATA buffers; relay DATA and EXPLORE drop.
- Source EXPLORE and unconfident relay EXPLORE rank neighbors by ascending
  destination/neighbor probe count, descending weight rounded to six decimals,
  then a seeded random tie break. Select one neighbor, or two when split budget
  permits, and increment each selected neighbor's probe count. Confident relay
  EXPLORE retains one best candidate without consuming split budget.
