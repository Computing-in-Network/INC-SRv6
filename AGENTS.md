# INC-SRv6 Repository Guidelines

1. **Scope & Terminology**:
   - This repository implements **INC-SRv6** (*In-Network Computing for SRv6 Distributed Route Exploration*), an engineering routing workflow built directly on RFC 8754 SRv6 Segment Routing Headers (SRH) and `Segments Left (SL)` pointer operations.
   - **Strict Terminology Rule**: Do NOT use biological terms (`Spore`, `SporeNet`) and do NOT use theoretical numbering like `Rule 1–5` or `Proposition 1–3`. Frame everything as a **Four-Stage SRv6 Packet & Pointer Processing Workflow** (`Stage 1: Ingress SRH Suffix Learning`, `Stage 2: Confidence-Gated Next-Hop Selection & Bounded Cloning`, `Stage 3: SL Pointer Advancement & Dynamic SID Write`, `Stage 4: L3 Link-Down Fast Failover & Table Aging`).
   - Do NOT read files outside the repository root (`/home/antigravity/unicorners-compin/INC-SRv6`). Everything you need is in `SPEC.md`.

2. **Compute & Execution Policy**:
   - Keep this AWS host (`2 vCPU / 1.9 GB RAM`) lightweight: write code and scripts locally, or run tiny sub-second syntax checks, but execute the unit test suite, plotting, LaTeX/DOCX builds, and parallel simulation campaign on `node09` (`ssh node09`, working directory `/home/rzy/INC-SRv6`, 44+ CPU cores, or via the self-hosted GitHub Actions runner `node09-sciserver`).

3. **Canonical Google Docs Draft (Source of Truth for Manuscript Draft)**:
   - **Title**: `INC_SRv6_Electronics_Draft`
   - **Permanent `document_id`**: `1n0NClkQbO6Q5MMkiKOUh70A4NxE1EEDx4onBiuayxVM`
   - **URL**: `https://docs.google.com/document/d/1n0NClkQbO6Q5MMkiKOUh70A4NxE1EEDx4onBiuayxVM/edit`
   - **In-Place Update Policy**: Never create duplicate `Draft_vX` Google Docs. Perform all subsequent manuscript draft updates in-place on `1n0NClkQbO6Q5MMkiKOUh70A4NxE1EEDx4onBiuayxVM` and use Google Docs / Drive native Version History (`gdrive readonly revisions 1n0NClkQbO6Q5MMkiKOUh70A4NxE1EEDx4onBiuayxVM`) for version rollback, keeping `paper/main.tex` and `paper/INC_SRv6_Electronics_Draft.docx` synchronized.

4. **Antigravity (`agy`) & Codex (`codex`) Collaboration & Supervision Policy**:
   - **Persistent Restore**: Run `bash ~/.gemini/persistent/restore.sh` in new VMs to restore persistent `codex` CLI and credentials (`~/.gemini/persistent/codex/auth.json`).
   - **Division of Labor**: Antigravity (`agy`) is responsible for global memory, context management, planning, supervision, and verification. `codex` assists with code implementation and manuscript drafting/editing.
   - **Distilled Prompting Only (No Context Dumping)**: Strictly forbid feeding full conversation context or uncurated dumps to `codex`. Always give `codex` concise, accurate, self-contained instructions with clear file scope and invariants.
   - **Strict Review & Correction**: Antigravity MUST rigorously audit all `codex` code and manuscript outputs (`git diff`, tests, mathematical/terminology checks). Any error or deviation must be strictly rejected and corrected until verified.

