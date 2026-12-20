"""Prepare the working paper for XeLaTeX using only the reviewed Markdown and SVGs.

Requires pandoc and rsvg-convert on PATH. This optional typesetting step does not
read the archive, run any submitted code or change the source documents.
"""

import argparse
import re
import subprocess
from pathlib import Path
from urllib.parse import urljoin

DOCS = Path(__file__).resolve().parents[1] / "docs"
HEADER = DOCS / "evidence/protocol-v2/typeset/head.tex"
TAG = "v3.0.1"
RELEASE = f"https://github.com/Vege114/EconSpec/tree/{TAG}"
BASE = f"https://github.com/Vege114/EconSpec/blob/{TAG}/docs/"
TABLE = re.compile(
    r"\{\\def\\LTcaptype\{none\}.*?\n\\begin\{longtable\}\[\]\{@\{\}([lrc]+)@\{\}\}\n"
    r"\\toprule.*?\n([^\n]+)\n\\midrule.*?\\endlastfoot\n(.*?)\\end\{longtable\}\n\}",
    re.DOTALL,
)
ART = re.compile(r"^!\[([^]\n]*)\]\(([^ )]+\.svg)\)$", re.MULTILINE)


def link(match):
    label, url = match.groups()
    url = urljoin(BASE, url)
    if url.startswith(BASE) and url.endswith("/"):
        url = url.replace("/blob/", "/tree/", 1)
    return f"[{label}]({url})"


def latex(text):
    text = re.sub(r"(?<!!)\[([^]\n]*)\]\(([^)\n ]+)\)", link, text)
    return subprocess.check_output(
        ["pandoc", "-f", "gfm+tex_math_dollars-raw_html", "-t", "latex", "--wrap=none"],
        encoding="utf-8",
        input=text,
    ).strip()


def table(match):
    columns, title, rows = match.groups()
    headings = title.strip().removesuffix(r"\\").split(" & ")
    if len(headings) != len(columns):
        raise ValueError("Check the Pandoc column format")
    return "\n".join(
        [
            r"\par\smallskip\noindent\begin{minipage}{\linewidth}",
            r"\sffamily\fontsize{9.15pt}{12.5pt}\selectfont\setlength{\tabcolsep}{2pt}",
            r"\renewcommand{\arraystretch}{1.17}\arrayrulecolor{Hairline}",
            r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}" + columns + r"@{}}\toprule",
            r"\rowcolor{Mist}"
            + " & ".join(r"\tablehead{" + t.strip() + "}" for t in headings)
            + r" \\\midrule",
            rows + r"\bottomrule",
            r"\end{tabular*}\end{minipage}\par\smallskip",
        ]
    )


def body(markdown, out):
    # Pandoc handles prose, references and math. Keep each plot next to its caption.
    figures = []

    def figure(match):
        caption, name = match.groups()
        path = (DOCS / name).resolve()
        if not path.is_relative_to(DOCS) or path.suffix != ".svg":
            raise ValueError("Only local figures from docs are allowed")
        n = len(figures) + 1
        chart = f"plot-{n}.pdf"
        subprocess.run(["rsvg-convert", "-f", "pdf", "-o", out / chart, path], check=True)
        figures.append(r"\fig{" + chart + "}{" + str(n) + "}{" + latex(caption) + "}")
        return f"VISUALELEMENT{n}"

    text = latex(ART.sub(figure, markdown))
    for i, chart in enumerate(figures, 1):
        text = text.replace(f"VISUALELEMENT{i}", chart)
    text = TABLE.sub(table, text)
    if r"\begin{longtable}" in text:
        raise ValueError("Unsupported Pandoc table format. Use the documented version")
    text = text.replace(r"\subsubsection{", r"\SUBHEAD{")
    text = text.replace(r"\subsection{", r"\Needspace{7\baselineskip}\section{")
    for title in ("从首次提交到通过指标", "两条解释未随卷送达"):
        text = text.replace(r"\SUBHEAD{" + title, r"\clearpage\subsection{" + title)
    text = text.replace(r"\SUBHEAD{", r"\Needspace{4\baselineskip}\subsection{")
    for section in ("三、", "五、", "六、", "七、", "附录一"):
        text = text.replace(
            r"\Needspace{7\baselineskip}\section{" + section, r"\clearpage\section{" + section
        )
    return text


def prepare(out):
    out.mkdir(exist_ok=False)
    paper = (DOCS / "methods-paper.md").read_text(encoding="utf-8")
    title, tag, abstract, rest = [x.strip() for x in re.split(r"\n\n", paper, maxsplit=3)]
    if abstract != "## 摘要" or not title.startswith("# "):
        raise ValueError("Missing paper front matter")
    title = title.removeprefix("# ")
    abstract, text = rest.split("\n## ", 1)
    header = HEADER.read_text(encoding="utf-8")
    values = {
        "TITLE": title,
        "DISPLAY": title.replace("经济建模", r"\\经济建模"),
        "DATE": "2026-12-21",
        "ROOT": RELEASE,
        "TAG": latex(tag).replace("　", r"\enspace{}"),
    }
    for name, value in values.items():
        header = header.replace("@@" + name + "@@", value)
    literature = (DOCS / "methods-literature.md").read_text(encoding="utf-8").split("\n\n", 2)[-1]
    document = [
        header,
        r"\abstractstart{}" + latex(abstract),
        r"\abstractend",
        body("## " + text, out),
        r"\clearpage\section{附录二　文献与研究定位}",
        body(literature.replace("\n## ", "\n### "), out),
        r"\end{document}",
        "",
    ]
    (out / "EconSpec.tex").write_bytes("\n".join(document).encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for the LaTeX source and plots")
    prepare(parser.parse_args().output)
