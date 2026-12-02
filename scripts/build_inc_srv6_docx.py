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
    "alg:inc_srv6": "1",
    "alg:failover": "2",
    "sec:intro": "1",
    "sec:related": "2",
    "sec:model": "3",
    "sec:srh_wire": "3.2",
    "sec:workflow": "4",
    "sec:stage1": "4.2",
    "sec:stage2": "4.3",
    "sec:stage3": "4.4",
    "sec:stage4": "4.5",
    "sec:analysis": "4.6",
    "sec:standards": "5",
    "sec:rfc_audit": "5.1",
    "sec:brownfield": "5.2",
    "sec:security": "5.3",
    "sec:evaluation": "6",
    "sec:ablation": "6.5",
    "sec:upper_bound": "6.6",
    "sec:sensitivity": "6.7",
    "sec:payload_overhead": "6.8",
    "sec:ns3_eval": "6.9",
    "sec:microbench": "6.10",
    "sec:conclusion": "7",
    "fig:scenario": "1",
    "fig:mechanism": "2",
    "fig:stage2": "3",
    "fig:stage4": "4",
    "fig:mobility": "5",
    "fig:faults": "6",
    "fig:overhead": "7",
    "fig:ablation": "8",
    "fig:r1_sweeps": "9",
    "fig:r1_sensitivity": "10",
    "fig:r1_dataplane": "11",
    "fig:ns3_wireless": "12",
    "tab:related": "1",
    "tab:srh_example": "2",
    "tab:rfc_compliance": "3",
    "tab:params": "4",
    "tab:scenarios": "5",
    "tab:mobility_results": "6",
    "tab:fault_results": "7",
    "tab:ablation": "8",
    "tab:payload_overhead": "9",
    "tab:ns3_wireless": "10",
    "tab:microbench": "11",
    "eq:topology": "1",
    "eq:sl_invariant": "2",
    "eq:wire_mapping": "3",
    "eq:wire_bytes": "4",
    "eq:aging": "5",
    "eq:alpha": "6",
    "eq:update": "7",
    "eq:candidates": "8",
    "eq:cloning": "9",
    "eq:forward_sl": "10",
    "eq:ack_reverse": "11",
    "eq:ack_step": "12",
    "eq:failover_norm": "13",
    "eq:margin": "14",
    "eq:thold": "15",
    "eq:lq_alpha": "16",
}


def braced(text: str, start: int) -> tuple[str, int]:
    depth=1; i=start+1
    while depth:
        if i>=len(text): raise ValueError("Unbalanced TeX group")
        if text[i] in "{}" and (i==0 or text[i-1]!="\\"):
            depth += 1 if text[i]=="{" else -1
        i+=1
    return text[start+1:i-1],i

def unwrap_table_macros(text: str) -> str:
    pattern=re.compile(r"\\(thead|lheadcell|rheadcell|multirow)\b")
    while match:=pattern.search(text):
        pos=match.end()
        args=[]
        for _ in range(3 if match.group(1)=="multirow" else 1):
            while pos<len(text) and text[pos].isspace(): pos+=1
            value,pos=braced(text,pos); args.append(value)
        replacement=args[-1].replace(r"\\"," ")
        text=text[:match.start()]+replacement+text[pos:]
    return text


def parse_bib(bib_path: Path) -> dict[str, str]:
    bib_text = bib_path.read_text(encoding="utf-8")
    entries: dict[str, str] = {}
    for m in re.finditer(r"@\w+\{([^,]+),", bib_text):
        key = m.group(1).strip()
        entry, _ = braced(bib_text, bib_text.index("{", m.start()))
        body = entry.split(",", 1)[1]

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

        author = get_field("author").replace(" and ", "; ")
        title = get_field("title")
        venue = (
            get_field("journal")
            or get_field("booktitle")
            or " ".join(x for x in [get_field("institution"), get_field("type"), get_field("number")] if x)
        )
        year = get_field("year")
        vol = get_field("volume")
        num = get_field("number") if get_field("journal") or get_field("booktitle") else ""
        pages = get_field("pages").replace("--", "–")
        doi = get_field("doi")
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
                f"https://doi.org/{doi}" if doi else "",
            ]
            if p
        ]
        entries[key] = ", ".join(parts) + "."
    return entries


def clean_latex_text(s: str, cite_num: dict[str, int], preserve_styles: bool = True) -> str:
    s = s.replace(r"\&", "«AMPERSAND»")
    # Unwrap \texorpdfstring{A}{B} -> A (may contain nested braces)
    while r"\texorpdfstring" in s:
        idx = s.index(r"\texorpdfstring")
        pos = idx + len(r"\texorpdfstring")
        while pos < len(s) and s[pos].isspace():
            pos += 1
        first, pos = braced(s, pos)
        while pos < len(s) and s[pos].isspace():
            pos += 1
        _, pos = braced(s, pos)
        s = s[:idx] + first + s[pos:]
    s = re.sub(
        r"\\begin\{cases\}([\s\S]*?)\\end\{cases\}",
        lambda m: "«LBRACE» "
        + "; ".join(
            re.sub(r",\s*$", "", row.strip().replace("&", " if "))
            for row in m.group(1).split(r"\\")
            if row.strip()
        )
        + " «RBRACE»",
        s,
    )
    s = re.sub(
        r"\\begin\{aligned\}([\s\S]*?)\\end\{aligned\}",
        lambda m: "  ".join(
            row.strip().replace("&", " ")
            for row in re.split(r"\\\\(?:\[[^\]]*\])?", m.group(1))
            if row.strip()
        ),
        s,
    )
    s = re.sub(r"\\label\{[^}]+\}", "", s)
    s = re.sub(r"\\eqref\{([^}]+)\}", lambda m: f"({LABEL_MAP.get(m.group(1), m.group(1))})", s)
    s = re.sub(r"\\ref\{([^}]+)\}", lambda m: LABEL_MAP.get(m.group(1), m.group(1)), s)

    def repl_cite(m: re.Match) -> str:
        keys = [k.strip() for k in m.group(1).split(",") if k.strip()]
        nums = [str(cite_num.get(k, k)) for k in keys]
        return "[" + ", ".join(nums) + "]"

    s = re.sub(r"\\cite\{([^}]+)\}", repl_cite, s)

    # Protect escaped set braces \{ and \}
    s = s.replace(r"\left\{", "«LBRACE»").replace(r"\right\}", "«RBRACE»")
    s = s.replace(r"\{", "«LBRACE»").replace(r"\}", "«RBRACE»")
    s = s.replace(r"\left(", "(").replace(r"\right)", ")")
    s = s.replace(r"\left[", "[").replace(r"\right]", "]")
    s = s.replace(r"\big[", "[").replace(r"\big]", "]")
    s = s.replace(r"\big(", "(").replace(r"\big)", ")")
    s = s.replace("~", " ").replace(r"\,", " ").replace(r"\;", " ").replace(r"\!", "")
    s = s.replace(r"\qquad", "    ").replace(r"\quad", "  ")

    if preserve_styles:
        for _ in range(2):
            s = re.sub(r"\\underline\{([^{}]*)\}", r"«U»\1«/U»", s)
            s = re.sub(r"\\textbf\{([^{}]*)\}", r"«B»\1«/B»", s)
            s = re.sub(r"\\mathbf\{([^{}]*)\}", r"«B»\1«/B»", s)
            s = re.sub(r"\\(?:textit|emph)\{([^{}]*)\}", r"«I»\1«/I»", s)
    else:
        for _ in range(2):
            s = re.sub(r"\\underline\{([^{}]*)\}", r"\1", s)
            s = re.sub(r"\\textbf\{([^{}]*)\}", r"\1", s)
            s = re.sub(r"\\mathbf\{([^{}]*)\}", r"\1", s)
            s = re.sub(r"\\(?:textit|emph)\{([^{}]*)\}", r"\1", s)

    s = s.replace(r"\[", "").replace(r"\]", "")

    # Repeatedly unwrap nested macros and subscripts/superscripts before \frac
    for _ in range(5):
        s = re.sub(r"\\(?:texttt|mathcal|mathbb|text|mathrm|underline|operatorname|url|widehat)\{([^{}]*)\}", r"\1", s)
        s = re.sub(r"_\{([^{}]+)\}", r"_\1", s)
        s = re.sub(r"\^\{([^{}]+)\}", r"^(\1)", s)
        s = re.sub(r"\\frac\{([^{}]+)\}\{([^{}]+)\}", r"(\1)/(\2)", s)

    replacements = {
        r"\S": "§",
        r"\gamma": "γ",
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
        r"\implies": "⇒",
        r"\forall": "∀",
        r"\in": "∈",
        r"\notin": "∉",
        r"\varnothing": "∅",
        r"\sum": "∑",
        r"\max": "max",
        r"\min": "min",
        r"\arg\max": "argmax",
        r"\exp": "exp",
        r"\ln": "ln",
        r"\log": "log",
        r"\lceil": "⌈",
        r"\rceil": "⌉",
        r"\theta": "θ",
        r"\alpha": "α",
        r"\beta": "β",
        r"\tau": "τ",
        r"\eta": "η",
        r"\epsilon": "ε",
        r"\Delta": "Δ",
        r"\mu": "μ",
        r"\star": "*",
        r"\dots": "…",
        r"\ldots": "…",
        r"\cdots": "⋯",
        r"\cdot": "·",
        r"\sigma": "σ",
        r"\middle|": "|",
        r"\|": "||",
        "---": "—",
        "--": "–",
    }
    for k, v in sorted(replacements.items(), key=lambda x: -len(x[0])):
        s = s.replace(k, v)

    s = re.sub(r"_\{([^{}]+)\}", r"_\1", s)
    s = re.sub(r"\^\{([^{}]+)\}", r"^(\1)", s)
    s = s.replace("$", "")
    s = re.sub(r"\\[a-zA-Z]+\*?", "", s)
    s = s.replace("{", "").replace("}", "").replace("\\", "")
    s = s.replace("«LBRACE»", "{").replace("«RBRACE»", "}")
    return re.sub(r"\s+", " ", s).strip().replace("«AMPERSAND»", "&")


def add_formatted_text(p, text: str) -> None:
    tokens = re.split(r"(«U»[\s\S]*?«/U»|«B»[\s\S]*?«/B»|«I»[\s\S]*?«/I»)", text)
    for tok in tokens:
        if not tok:
            continue
        ul = False
        bd = False
        it = False
        inner = tok
        while True:
            if inner.startswith("«U»") and inner.endswith("«/U»"):
                ul = True
                inner = inner[3:-4]
            elif inner.startswith("«B»") and inner.endswith("«/B»"):
                bd = True
                inner = inner[3:-4]
            elif inner.startswith("«I»") and inner.endswith("«/I»"):
                it = True
                inner = inner[3:-4]
            else:
                break
        r = p.add_run(inner)
        if bd:
            r.bold = True
        if it:
            r.italic = True
        if ul:
            r.underline = True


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
    style.paragraph_format.space_after = Pt(6)
    style.paragraph_format.line_spacing = 1.15

    title_p = doc.add_heading(
        "INC-SRv6: In-Network Route Exploration and Fast Failover Using Segment Routing Headers in Dynamic UAV Networks",
        level=0,
    )
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph("Zhiyuan Ren¹,* and Zhao Li²").alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph("¹ School of Telecommunications Engineering, Xidian University, Xi'an 710071, China; zyren@xidian.edu.cn")
    doc.add_paragraph("² Shaanxi Academy of Aerospace Technology Application Co., Ltd., No. 150 Weiqu West Street, Chang'an District, Xi'an 710100, Shaanxi, China; lizhao_829@qq.com")
    doc.add_paragraph("* Correspondence: zyren@xidian.edu.cn")

    if r"\maketitle" in tex:
        body = tex.split(r"\maketitle", 1)[1].split(r"\bibliographystyle", 1)[0]
    else:
        body = tex.split(r"\begin{document}", 1)[1]
        for end_marker in (r"\reftitle{References}", r"\externalbibliography", r"\bibliographystyle", r"\bibliography{"):
            if end_marker in body:
                body = body.split(end_marker, 1)[0]
    body = re.sub(r"\\vspace\{[^}]+\}|\\hrule|\\PublishersNote\{\}", "", body)
    body = re.sub(r"\\begin\{adjustwidth\}\{[^}]*\}\{[^}]*\}|\\end\{adjustwidth\}", "", body)
    body = re.sub(r"\\paragraph\{([^{}]+)\}", r"\\textbf{\1}", body)

    # Single-line TeX heading groups may contain nested font and math macros.
    body=re.sub(r"\\(section|subsection)(\*?)\{([^\n]*)\}", lambda m: "\\"+m.group(1)+m.group(2)+"{"+clean_latex_text(m.group(3),cite_num,False)+"}",body)

    # Extract abstract and keywords (either \begin{abstract} or MDPI \abstract{...} / \keyword{...})
    abs_m = re.search(r"\\begin\{abstract\}([\s\S]*?)\\end\{abstract\}", body)
    if abs_m:
        doc.add_heading("Abstract", level=1)
        p_abs = doc.add_paragraph()
        add_formatted_text(p_abs, clean_latex_text(abs_m.group(1), cite_num))
        body = body.replace(abs_m.group(0), "")
    else:
        mdpi_abs = re.search(r"\\abstract\{([\s\S]*?)\}\s*\\keyword\{([\s\S]*?)\}", tex)
        if mdpi_abs:
            doc.add_heading("Abstract", level=1)
            p_abs = doc.add_paragraph()
            add_formatted_text(p_abs, clean_latex_text(mdpi_abs.group(1), cite_num))
            p_kw = doc.add_paragraph()
            add_formatted_text(
                p_kw,
                clean_latex_text(r"\textbf{Keywords:} " + tex.split(r"\keyword{", 1)[1].split("\n\n", 1)[0].rstrip("}") + ".", cite_num),
            )

    # Preserve all existing MDPI declarations during Word/native conversion.
    backmatter = {"authorcontributions": "Author Contributions", "funding": "Funding",
                  "institutionalreview": "Institutional Review Board Statement",
                  "informedconsent": "Informed Consent Statement", "conflictsofinterest": "Conflicts of Interest"}
    for macro, heading in backmatter.items():
        body = re.sub(r"\\" + macro + r"\{([\s\S]*?)\}",
                      lambda m: "\\section*{" + heading + "}\n" + m.group(1), body)
    body = re.sub(
        r"\\dataavailability\{([\s\S]*?)\}",
        r"\\section*{Data Availability Statement}\n\1",
        body,
    )

    # Convert \begin{itemize}[...] / \begin{enumerate}[...] wrapper tags into clean paragraphs
    # while keeping \item markers and \begin{equation} blocks at top level
    body = re.sub(r"\\begin\{(enumerate|itemize)\}(\[[^\]]*\])?", "\n", body)
    body = re.sub(r"\\end\{(enumerate|itemize)\}", "\n", body)

    token_pattern = re.compile(
        r"(\\begin\{algorithmblock\}[\s\S]*?\\end\{algorithmblock\}|\\section\*?\{[^{}]+\}|\\subsection\{[^{}]+\}|\\begin\{figure\}[\s\S]*?\\end\{figure\}|\\begin\{table\}[\s\S]*?\\end\{table\}|\\begin\{equation\}[\s\S]*?\\end\{equation\})"
    )

    sec_idx = 0
    sub_idx = 0
    fig_idx = 0
    tab_idx = 0
    eq_idx = 0
    alg_idx = 0

    parts = token_pattern.split(body)
    for part in parts:
        part_str = part.strip()
        if not part_str:
            continue

        if part_str.startswith(r"\section*"):
            m = re.match(r"\\section\*\{([^{}]+)\}", part_str)
            if m:
                doc.add_heading(clean_latex_text(m.group(1), cite_num, preserve_styles=False), level=1)
        elif part_str.startswith(r"\section"):
            m = re.match(r"\\section\{([^{}]+)\}", part_str)
            if m:
                sec_idx += 1
                sub_idx = 0
                doc.add_heading(
                    f"{sec_idx}. {clean_latex_text(m.group(1), cite_num, preserve_styles=False)}", level=1
                )
        elif part_str.startswith(r"\subsection"):
            m = re.match(r"\\subsection\{([^{}]+)\}", part_str)
            if m:
                sub_idx += 1
                doc.add_heading(
                    f"{sec_idx}.{sub_idx} {clean_latex_text(m.group(1), cite_num, preserve_styles=False)}",
                    level=2,
                )
        elif part_str.startswith(r"\begin{algorithmblock}"):
            alg_idx += 1
            header = part_str.split("}\n",1)[0][len(r"\begin{algorithmblock}{"):]
            p_alg_title = doc.add_paragraph()
            p_alg_title.paragraph_format.keep_with_next = True
            p_alg_title.add_run(f"Algorithm {alg_idx}. " + clean_latex_text(header,cite_num,False)).bold=True
            algorithm_body=part_str.split(r"\begin{algorithmic}[1]",1)[1].split(r"\end{algorithmic}",1)[0]
            tokens=re.split(r"\\(Require|State|If|ElsIf|Else|EndIf|ForAll|EndFor)\b",algorithm_body)
            indent=0
            number=0
            for command, value in zip(tokens[1::2],tokens[2::2]):
                if command in ("ElsIf","Else","EndIf","EndFor"): indent=max(0,indent-1)
                value=value.strip()
                value=re.sub(r"\\Comment\{([^{}]*)\}",r" (\1)",value)
                value=value.replace(r"\Return","return")
                lead={"Require":"Input: ","If":"if ","ElsIf":"else if ","Else":"else", "EndIf":"end if", "ForAll":"for each ","EndFor":"end for", "State":""}[command]
                if command in ("If","ElsIf","ForAll"):
                    # Algorithmic conditions occupy a single outer brace group.
                    if value.startswith("{") and value.endswith("}"): value=value[1:-1]
                    value += " then" if command != "ForAll" else " do"
                number += command != "Require"
                para=doc.add_paragraph()
                para.paragraph_format.left_indent=Inches(.15+indent*.15)
                para.paragraph_format.space_after=Pt(1)
                prefix="" if command=="Require" else f"{number}: "
                add_formatted_text(para,prefix+lead+clean_latex_text(value,cite_num,True))
                for run in para.runs: run.font.size=Pt(9)
                if command in ("If","ElsIf","Else","ForAll"): indent+=1
            doc.add_paragraph()
        elif part_str.startswith(r"\begin{equation}"):
            eq_idx += 1
            eq_body = part_str.replace(r"\begin{equation}", "").replace(r"\end{equation}", "")
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            er = p.add_run(f"{clean_latex_text(eq_body, cite_num, preserve_styles=False)}        ({eq_idx})")
            er.italic = True
        elif part_str.startswith(r"\begin{figure}"):
            fig_idx += 1
            img_m = re.search(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", part_str)
            cap_m = re.search(r"\\caption\{([\s\S]*?)\}\s*\\label", part_str)
            if img_m:
                rel_img = img_m.group(1)
                png_path = (PAPER_DIR / rel_img).with_suffix(".png")
                if not png_path.exists():
                    raise FileNotFoundError(f"Missing figure PNG: {png_path}")
                p_img = doc.add_paragraph()
                p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                shape = p_img.add_run().add_picture(str(png_path), width=Inches(6.2))
                # Office uses the editable vector SVG; older readers retain PNG.
                svg_path = png_path.with_suffix('.svg')
                if svg_path.exists():
                    from docx.opc.part import Part
                    from docx.opc.constants import RELATIONSHIP_TYPE as RT
                    from docx.oxml import OxmlElement
                    from docx.oxml.ns import qn
                    from lxml.etree import Element
                    package = doc.part.package
                    part = Part(package.next_partname('/word/media/vector%d.svg'),
                                'image/svg+xml', svg_path.read_bytes(), package)
                    rid = doc.part.relate_to(part, RT.IMAGE)
                    blip = shape._inline.xpath('.//a:blip')[0]
                    ext_list = OxmlElement('a:extLst')
                    ext = OxmlElement('a:ext')
                    ext.set('uri', '{96DAC541-7B7A-43D3-8B79-37D633B846F1}')
                    svg = Element('{http://schemas.microsoft.com/office/drawing/2016/SVG/main}svgBlip')
                    svg.set(qn('r:embed'), rid)
                    ext.append(svg); ext_list.append(ext); blip.append(ext_list)
            if cap_m:
                p_cap = doc.add_paragraph()
                p_cap.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                r_lbl = p_cap.add_run(f"Figure {fig_idx}. ")
                r_lbl.bold = True
                add_formatted_text(p_cap, clean_latex_text(cap_m.group(1), cite_num))
        elif part_str.startswith(r"\begin{table}"):
            tab_idx += 1
            cap_m = re.search(r"\\caption\{([\s\S]*?)\}\s*\\label", part_str)
            if cap_m:
                p_tcap = doc.add_paragraph()
                r_tlbl = p_tcap.add_run(f"Table {tab_idx}. ")
                r_tlbl.bold = True
                add_formatted_text(p_tcap, clean_latex_text(cap_m.group(1), cite_num))
            tab_m = re.search(
                r"\\begin\{tabularx?\}(?:\{[^{}]*\})?\{(?:[^{}]|\{[^{}]*\})+\}([\s\S]*?)\\end\{tabularx?\}",
                part_str,
            )
            if tab_m:
                tab_body = unwrap_table_macros(tab_m.group(1))
                raw_rows = [
                    r.strip()
                    for r in tab_body.split(r"\\")
                    if r.strip() and not r.strip().startswith(r"\bottomrule")
                ]
                parsed_rows: list[list[str]] = []
                for r in raw_rows:
                    r = re.sub(r"\\(toprule|midrule|bottomrule)", "", r).strip()
                    if not r:
                        continue
                    r = re.sub(r"\\multirow\{\d+\}\{\*\}\{([^{}]*)\}", r"\1", r)
                    cols = [clean_latex_text(c, cite_num) for c in re.split(r"(?<!\\)&", r)]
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
                                p_c = t.cell(i, j).paragraphs[0]
                                add_formatted_text(p_c, val)
                                for run in p_c.runs:
                                    run.font.size = Pt(9)
                                    if i == 0:
                                        run.bold = True
                    doc.add_paragraph()
        else:
            for para in re.split(r"\n\s*\n|\\item\b", part_str):
                para = para.strip()
                if not para:
                    continue
                is_bullet = part_str.find(r"\item") != -1 and (r"\item " + para[:15]) in part_str
                p_txt = clean_latex_text(para, cite_num)
                if p_txt:
                    p = doc.add_paragraph(style="List Bullet" if is_bullet else None)
                    add_formatted_text(p, p_txt)

    doc.add_heading("References", level=1)
    for k in cite_order:
        num = cite_num[k]
        ref_str = bib_entries.get(k, k)
        rp = doc.add_paragraph()
        rp.paragraph_format.left_indent = Inches(0.25)
        rp.paragraph_format.first_line_indent = Inches(-0.25)
        rr = rp.add_run(f"[{num}] ")
        rr.bold = True
        rp.add_run(ref_str)

    # Gate checks before saving
    assert len(doc.inline_shapes) == 12, f"Expected 12 embedded figures, got {len(doc.inline_shapes)}"
    assert len(doc.tables) == 11, f"Expected 11 numbered tables, got {len(doc.tables)}"
    for p in list(doc.paragraphs) + [p for table in doc.tables for row in table.rows for cell in row.cells for p in cell.paragraphs]:
        assert "\\" not in p.text, f"Backslash residue in paragraph: {p.text}"
        for tag in ("sec:", "fig:", "tab:", "eq:", "alg:"):
            assert tag not in p.text, f"Unresolved label {tag} in paragraph: {p.text}"

    from docx.shared import RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
    for name in ("Title","Heading 1","Heading 2"):
        doc.styles[name].font.color.rgb=RGBColor(0,0,0)
    for table in doc.tables:
        table.autofit=False
        width=Inches(6.5)
        count=len(table.columns)
        for row_idx,row in enumerate(table.rows):
            for cell in row.cells:
                cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                cell.width=int(width/count)
                if row_idx==0:
                    shd=OxmlElement('w:shd'); shd.set(qn('w:fill'),'E9EEF2'); cell._tc.get_or_add_tcPr().append(shd)
                for para in cell.paragraphs:
                    para.paragraph_format.space_after=Pt(2)
                    para.paragraph_format.line_spacing=1
        header=OxmlElement('w:tblHeader'); table.rows[0]._tr.get_or_add_trPr().append(header)
    doc.save(str(OUT_DOCX))
    # Native-document synchronization consumes the same ordered content as Word.
    import json
    from docx.text.paragraph import Paragraph
    from docx.table import Table
    blocks=[]
    image_index=0
    for element in doc.element.body:
        if element.tag==qn('w:p'):
            para=Paragraph(element,doc)
            if element.xpath('.//w:drawing'):
                blocks.append({'kind':'image','image':image_index}); image_index+=1
            elif para.text:
                blocks.append({'kind':'paragraph','text':para.text,'style':para.style.name})
        elif element.tag==qn('w:tbl'):
            table=Table(element,doc)
            blocks.append({'kind':'table','rows':[[cell.text for cell in row.cells] for row in table.rows]})
    (PAPER_DIR/'sync_blocks.json').write_text(json.dumps(blocks,ensure_ascii=False),encoding='utf-8')
    print(
        f"Saved clean DOCX to {OUT_DOCX} ({OUT_DOCX.stat().st_size} bytes, "
        f"{len(doc.inline_shapes)} figures, {len(doc.tables)} tables, {eq_idx} equations)"
    )


if __name__ == "__main__":
    build_docx()

