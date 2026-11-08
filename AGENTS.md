# INC-SRv6 Repository Guidelines

1. **Scope & Terminology**:
   - This repository implements **INC-SRv6** (*In-Network Computing for SRv6 Distributed Route Exploration*), an engineering routing workflow built directly on RFC 8754 SRv6 Segment Routing Headers (SRH) and `Segments Left (SL)` pointer operations.
   - **Strict Terminology Rule**: Do NOT use biological terms (`Spore`, `SporeNet`) and do NOT use theoretical numbering like `Rule 1–5` or `Proposition 1–3`. Frame everything as a **Four-Stage SRv6 Packet & Pointer Processing Workflow** (`Stage 1: Ingress SRH Suffix Learning`, `Stage 2: Confidence-Gated Next-Hop Selection & Bounded Cloning`, `Stage 3: SL Pointer Advancement & Dynamic SID Write`, `Stage 4: L3 Link-Down Fast Failover & Table Aging`).
   - Do NOT read files outside `/home/ubuntu/INC-SRv6`. Everything you need is in `SPEC.md`.

2. **Compute & Execution Policy**:
   - Keep this AWS host (`2 vCPU / 1.9 GB RAM`) lightweight: write code and scripts locally, or run tiny sub-second syntax checks, but execute the unit test suite and parallel simulation campaign on `node09` (`ssh node09`, working directory `/home/rzy/INC-SRv6`, 44+ CPU cores).
   - Current task phase: **Implement the simulator, unit tests, and run the simulation campaign + engineering result analysis ONLY. Do NOT write the LaTeX paper yet.**
