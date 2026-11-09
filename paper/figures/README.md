# Publication figures

Run generation and document builds on **node09**, per `AGENTS.md`.

- `python3 scripts/plot_clean_schematics.py` generates the scenario, SRH pointer,
  confidence/cloning, and local failover diagrams. The legacy
  `plot_mechanism_and_flowchart.py` command calls the same generator.
- `python3 scripts/plot_paper_figures.py` regenerates the four evaluation figures
  from the unchanged `results/campaign_summary.json`.
- Each generator exports vector PDF, editable SVG, and a PNG fallback.
  LaTeX references PDF. `python3 scripts/build_inc_srv6_docx.py` embeds SVG for
  current Office readers alongside the PNG fallback for older readers.
- GitHub Actions: dispatch `node09-simulation.yml` on the working branch with
  `mode=plot_figures`, `slots=4`. This runs the existing tests/microbenchmark,
  both figure generators, the Word builder, and a three-pass LaTeX/BibTeX build.
  Download the run artifact for generated figures and rebuilt documents.

The scenario is a schematic, not a 200-node topology realization. Pointer rows
show arrival states; the active DA always matches the slot at SL. Clone-budget
levels show a maximum binary branching example, not an unconditional split at
every relay. Text and line styles supplement color, and long algorithm details
belong in the manuscript rather than inside the diagrams.
