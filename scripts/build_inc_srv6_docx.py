#!/usr/bin/env python3
"""Convert INC-SRv6 paper/main.tex into a zero-LaTeX-residue rich Word (.docx) manuscript."""

from __future__ import annotations

import re
from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT


ROOT = Path(__file__).resolve().parents[1]
PAPER_DIR = ROOT / "paper"
FIG_DIR = PAPER_DIR / "figures"
OUT_DOCX = PAPER_DIR / "INC_SRv6_Electronics_Draft.docx"


LABEL_MAP = {
    "sec:intro": "Section 1",
    "sec:related": "Section 2",
    "sec:model": "Section 3",
    "sec:workflow": "Section 4",
    "sec:stage1": "Section 4.2",
    "sec:stage2": "Section 4.3",
    "sec:stage3": "Section 4.4",
    "sec:stage4": "Section 4.5",
    "sec:evaluation": "Section 5",
    "sec:conclusion": "Section 6",
    "fig:scenario": "1",
    "fig:mechanism": "2",
    "fig:mobility": "3",
    "fig:faults": "4",
    "fig:overhead": "5",
    "fig:ablation": "6",
    "tab:params": "1",
    "tab:scenarios": "2",
    "tab:main_results": "3",
    "tab:ablation": "4",
    "tab:microbench": "5",
    "eq:topology": "1",
    "eq:sl_invariant": "2",
    "eq:wire_bytes": "3",
    "eq:aging": "4",
    "eq:alpha": "5",
    "eq:update": "6",
    "eq:candidates": "7",
    "eq:cloning": "8",
    "eq:forward_sl": "9",
    "eq:ack_reverse": "10",
    "eq:ack_step": "11",
    "eq:failover_norm": "12",
}


def parse_bib(bib_path: Path) -> dict[str, str]:
    bib_text = bib_path.read_text(encoding="utf-8")
    entries: dict[str, str] = {}
    for m in re.finditer(r"@\w+\{([^,]+),([\s\S]*?)(?:\n\}|\}\s*\n)", bib_text + "\n"):
        key = m.group(1).strip()
        body = m.group(2)

        def get_field(f: str) -> str:
            fm = re.search(rf"{f}\s*=\s*\{{([\s\S]*?)\}}\s*(?:,|\n|$)", body, re.I)
            if not fm:
                fm = re.search(rf'{f}\s*=\s*"([\s\S]*?)"\s*(?:,|\n|$)', body, re.I)
            if not fm:
                fm = re.search(rf"{f}\s*=\s*(\d{{4}})", body, re.I)
            if not fm:
                return ""
            val = fm.group(1).replace("{", "").replace("}", "").replace("\\", "")
            return re.sub(r"\s+", " ", val).strip()

        author = get_field("author")
        title = get_field("title")
        venue = (
            get_field("journal")
            or get_field("booktitle")
            or " ".join(x for x in [get_field("institution"), get_field("type"), get_field("number")] if x)
        )
        year = get_field("year")
        vol = get_field("volume")
        num = get_field("number")
        pages = get_field("pages").replace("--", "–")
        parts = [
            p
            for p in [
                author,
                f'"{title}"' if title else "",
                venue,
                f"vol. {vol}" if vol else "",
                f"no. {num}" if num else "",
                f"pp. {pages}" if pages else "",
                year,
            ]
            if p
        ]
        entries[key] = ", ".join(parts) + "."
    return entries


def clean_latex_text(s: str, cite_num: dict[str, int]) -> str:
    s = re.sub(r"\\eqref\{([^}]+)\}", lambda m: f"({LABEL_MAP.get(m.group(1), m.group(1))})", s)
    s = re.sub(r"\\ref\{([^}]+)\}", lambda m: LABEL_MAP.get(m.group(1), m.group(1)), s)

    def repl_cite(m: re.Match) -> str:
        keys = [k.strip() for k in m.group(1).split(",") if k.strip()]
        nums = [str(cite_num.get(k, 0)) for k in keys]
        return "[" + ", ".join(nums) + "]"

    s = re.sub(r"\\cite\{([^}]+)\}", repl_cite, s)
    s = s.replace("~", " ").replace("\\,", " ").replace("\\;", " ").replace("\\!", "")
    s = s.replace("\\left", "").replace("\\right", "").replace("\\big", "")
    s = re.sub(r"\\textbf\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\textit\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\texttt\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\mathbf\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\mathcal\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\mathbb\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\text\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\mathrm\{([^{}]*)\}", r"\1", s)

    replacements = {
        r"\_": "_",
        r"\%": "%",
        r"\&": "&",
        r"\le": "≤",
        r"\ge": "≥",
        r"\neq": "≠",
        r"\approx": "≈",
        r"\times": "×",
        r"\pm": "±",
        r"\to": "→",
        r"\leftarrow": "←",
        r"\rightarrow": "→",
        r"\forall": "∀",
        r"\in": "∈",
        r"\notin": "∉",
        r"\sum": "∑",
        r"\max": "max",
        r"\min": "min",
        r"\arg\max": "argmax",
        r"\exp": "exp",
        r"\theta": "θ",
        r"\alpha": "α",
        r"\beta": "β",
        r"\tau": "τ",
        r"\eta": "η",
        r"\epsilon": "ε",
        r"\Delta": "Δ",
        r"\mu": "μ",
        r"\star": "*",
        r"\dots": "...",
        r"\middle|": "|",
        r"\|": "||",
        "---": "—",
        "--": "–",
    }
    for k, v in replacements.items():
        s = s.replace(k, v)

    s = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", s)
    s = s.replace("$", "")
    s = re.sub(r"\\[a-zA-Z]+", "", s)
    s = s.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", s).strip()


def build_docx() -> None:
    tex = (PAPER_DIR / "main.tex").read_text(encoding="utf-8")
    bib_entries = parse_bib(PAPER_DIR / "references.bib")

    cite_order: list[str] = []
    for m in re.finditer(r"\\cite\{([^}]+)\}", tex):
        for k in m.group(1).split(","):
            k = k.strip()
            if k and k not in cite_order:
                cite_order.append(k)
    cite_num = {k: i + 1 for i, k in enumerate(cite_order)}

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(11)

    title_p = doc.add_heading(
        "INC-SRv6: An In-Network Computing Mechanism for Distributed Route Exploration and Fast Failover Using Segment Routing Headers in Large-Scale Dynamic UAV Networks",
        level=0,
    )
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    body = tex.split(r"\maketitle", 1)[1].split(r"\bibliographystyle", 1)[0]

    # Extract abstract
    abs_m = re.search(r"\\begin\{abstract\}([\s\S]*?)\\end\{abstract\}", body)
    if abs_m:
        doc.add_heading("Abstract", level=1)
        doc.add_paragraph(clean_latex_text(abs_m.group(1), cite_num))
        body = body.replace(abs_m.group(0), "")

    # Process sections sequentially
    token_pattern = re.compile(
        r"(\\section\*?\{[^{}]+\}|\\subsection\{[^{}]+\}|\\begin\{figure\}[\s\S]*?\\end\{figure\}|\\begin\{table\}[\s\S]*?\\end\{table\}|\\begin\{equation\}[\s\S]*?\\end\{equation\}|\\begin\{enumerate\}[\s\S]*?\\end\{enumerate\}|\\begin\{itemize\}[\s\S]*?\\end\{itemize\})"
    )

    sec_idx = 0
    sub_idx = 0
    fig_idx = 0
    tab_idx = 0
    eq_idx = 0

    parts = token_pattern.split(body)
    for part in parts:
        part_str = part.strip()
        if not part_str:
            continue

        if part_str.startswith(r"\section*"):
            m = re.match(r"\\section\*\{([^{}]+)\}", part_str)
            if m:
                doc.add_heading(clean_latex_text(m.group(1), cite_num), level=1)
        elif part_str.startswith(r"\section"):
            m = re.match(r"\\section\{([^{}]+)\}", part_str)
            if m:
                sec_idx += 1
                sub_idx = 0
                doc.add_heading(f"{sec_idx}. {clean_latex_text(m.group(1), cite_num)}", level=1)
        elif part_str.startswith(r"\subsection"):
            m = re.match(r"\\subsection\{([^{}]+)\}", part_str)
            if m:
                sub_idx += 1
                doc.add_heading(f"{sec_idx}.{sub_idx} {clean_latex_text(m.group(1), cite_num)}", level=2)
        elif part_str.startswith(r"\begin{equation}"):
            eq_idx += 1
            eq_body = re.sub(r"\\label\{[^}]+\}", "", part_str)
            eq_body = eq_body.replace(r"\begin{equation}", "").replace(r"\end{equation}", "")
            p = doc.add_paragraph(f"{clean_latex_text(eq_body, cite_num)}    ({eq_idx})")
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif part_str.startswith(r"\begin{figure}"):
            fig_idx += 1
            img_m = re.search(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", part_str)
            cap_m = re.search(r"\\caption\{([\s\S]*?)\}\s*\\label", part_str)
            if img_m:
                rel_img = img_m.group(1)
                png_path = (PAPER_DIR / rel_img).with_suffix(".png")
                if png_path.exists():
                    p_img = doc.add_paragraph()
                    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p_img.add_run().add_picture(str(png_path), width=Inches(6.2))
            if cap_m:
                p_cap = doc.add_paragraph(f"Figure {fig_idx}. {clean_latex_text(cap_m.group(1), cite_num)}")
                p_cap.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        elif part_str.startswith(r"\begin{table}"):
            tab_idx += 1
            cap_m = re.search(r"\\caption\{([\s\S]*?)\}\s*\\label", part_str)
            if cap_m:
                doc.add_paragraph(f"Table {tab_idx}. {clean_latex_text(cap_m.group(1), cite_num)}")
            tab_m = re.search(r"\\begin\{tabular\}\{[^}]+\}([\s\S]*?)\\end\{tabular\}", part_str)
            if tab_m:
                raw_rows = [
                    r.strip()
                    for r in tab_m.group(1).split(r"\\")
                    if r.strip() and not r.strip().startswith(r"\bottomrule")
                ]
                parsed_rows: list[list[str]] = []
                for r in raw_rows:
                    r = re.sub(r"\\(toprule|midrule|bottomrule)", "", r).strip()
                    if not r:
                        continue
                    r = re.sub(r"\\multirow\{\d+\}\{\*\}\{([^{}]*)\}", r"\1", r)
                    cols = [clean_latex_text(c, cite_num) for c in r.split("&")]
                    if cols:
                        parsed_rows.append(cols)
                if parsed_rows:
                    ncols = max(len(r) for r in parsed_rows)
                    t = doc.add_table(rows=len(parsed_rows), cols=ncols)
                    t.style = "Table Grid"
                    t.alignment = WD_TABLE_ALIGNMENT.CENTER
                    for i, row_vals in enumerate(parsed_rows):
                        for j, val in enumerate(row_vals):
                            if j < ncols:
                                t.cell(i, j).text = val
                    doc.add_paragraph()
        elif part_str.startswith(r"\begin{enumerate}") or part_str.startswith(r"\begin{itemize}"):
            inner = re.sub(r"^\\begin\{(enumerate|itemize)\}(\[[^\]]*\])?", "", part_str)
            inner = re.sub(r"\\end\{(enumerate|itemize)\}$", "", inner)
            items = [it.strip() for it in re.split(r"\\item\b", inner) if it.strip()]
            for idx_it, it in enumerate(items, 1):
                prefix = f"{idx_it}. " if part_str.startswith(r"\begin{enumerate}") else "• "
                doc.add_paragraph(prefix + clean_latex_text(it, cite_num))
        else:
            cleaned_block = re.sub(r"\\label\{[^}]+\}", "", part_str)
            for para in re.split(r"\n\s*\n", cleaned_block):
                p_txt = clean_latex_text(para, cite_num)
                if p_txt:
                    doc.add_paragraph(p_txt)

    doc.add_heading("References", level=1)
    for k in cite_order:
        num = cite_num[k]
        ref_str = bib_entries.get(k, k)
        doc.add_paragraph(f"[{num}] {ref_str}")

    doc.save(str(OUT_DOCX))
    print("Saved clean DOCX to", OUT_DOCX)


if __name__ == "__main__":
    build_docx()
