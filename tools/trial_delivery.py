"""Explain the difference between reporting matching numbers and passing the trial.

An exploratory display for the released data only. The nesting order highlights
numbers first. For first-failure categories use the frozen order in actions.csv.
"""

import argparse
import csv
import hashlib
import io
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs/evidence/protocol-v2"
PIN = "d10b06526609b0f5030d95e3dcd26a413fbe45f4dd57afe23159d512e1c02937"
LEVELS = {
    "n": "全部完整题",
    "solved": "有效交卷且报已解",
    "values": "所有数值吻合",
    "criteria": "三项经济判据全过",
    "economics": "选模与依据也通过",
    "procedure": "符合分组规则",
    "passed": "满足全部条件",
}


def indicators(r):
    solved = r["receipt"] == "submitted" and r["action"] == "solved"
    values = solved and int(r["mismatched_values"]) == 0
    criteria = values and r["omitted"] == "0"
    economics = criteria and r["wrong_model"] == "0" and r["unfounded"] == "0"
    procedure = economics and r["compliant"] == "1" and r["edits"] == "0"
    extra = r["arm"] != "C" or (
        r["independent"] == "1" and (r["eligible"] == "0" or r["proved"] == "1")
    )
    other = economics and r["edits"] == "0" and r["reproduced"] == "1" and extra
    passed = other and procedure
    if int(passed) != int(r["passed"]):
        raise ValueError("Nested conditions disagree with the locked result")
    return {
        "n": True,
        "solved": solved,
        "values": values,
        "criteria": criteria,
        "economics": economics,
        "procedure": procedure,
        "passed": passed,
        "without_compliance_gate": other,
    }


def summarize(raw):
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("Use the verified sessions.csv for this release")
    groups = []
    cases = {}
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8"))):
        if r["stratum"] != "complete":
            continue
        cases[r["run"]] = r["system"], r["arm"], indicators(r)
    for system in ("S1", "S2", "pooled"):
        for arm in "ABC":
            chosen = [
                flags for s, a, flags in cases.values() if a == arm and system in (s, "pooled")
            ]
            if len(chosen) != (480 if system == "pooled" else 240):
                raise ValueError("Incomplete design")
            counts = {k: sum(row[k] for row in chosen) for k in chosen[0]}
            groups.append(dict(system=system, arm=arm, **counts))
    return groups


def drawing(groups):
    pooled = [g for g in groups if g["system"] == "pooled"]
    parts = [
        (
            '<svg xmlns="http://www.w3.org/2000/svg" width="920" height="438" viewBox="0 0 920 438"'
            ' font-family="sans-serif" font-size="18" fill="#172C34" role="img"'
            ' aria-labelledby="title description">'
        ),
        '<title id="title">完整题逐项增加通过条件后的交付数</title>',
        '<desc id="description">每组从 480 份开始，下一行保留通过此前每项要求的交付。'
        + "。".join(g["arm"] + " 依次为 " + "、".join(str(g[k]) for k in LEVELS) for g in pooled)
        + "。</desc>",
        '<rect width="100%" height="100%" fill="white"/>',
        '<text x="20" y="33" font-weight="bold" font-size="24">从报告数值到首次通过</text>',
        (
            '<text x="896" y="32" text-anchor="end" fill="#45616C" font-size="16">'
            "每行同时满足以上各项   ·   两系统合并</text>"
        ),
    ]
    for j, label in enumerate(LEVELS.values()):
        y = 106 + j * 48
        if j in (2, 6):
            parts.append(f'<rect x="6" y="{y - 23}" width="908" height="46" fill="#EFF5F4"/>')
        parts.append(f'<text x="20" y="{y + 6}">{label}</text>')
    for i, (group, caption, color) in enumerate(
        zip(pooled, ("直接编程", "声明建模", "增加核验"), ("#36566A", "#9C4225", "#006A62"))
    ):
        x = 205 + 238 * i
        parts.append(
            f'<text x="{x}" y="72" font-weight="bold" fill="{color}">'
            f"{group['arm']}   {caption}</text>"
        )
        for j, name in enumerate(LEVELS):
            value = group[name]
            y = 106 + j * 48
            for width, fill in ((160, "#DEE7E9"), (value / 3, color)):
                parts.append(
                    f'<rect x="{x}" y="{y - 7}" width="{width:.3f}" height="14" fill="{fill}"/>'
                )
            parts.append(
                f'<text x="{x + 210}" y="{y + 6}" text-anchor="end" font-weight="bold">'
                f"{value}</text>"
            )
    return "\n".join([*parts, "</svg>", ""])


def render(raw):
    groups = summarize(raw)
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=groups[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(groups)
    return {"delivery.csv": stream.getvalue(), "delivery.svg": drawing(groups)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, help="Create new files instead of checking the release"
    )
    args = parser.parse_args()
    outputs = render((ROOT / "exhibits/sessions.csv").read_bytes())
    if args.output:
        args.output.mkdir(exist_ok=False)
    for name, value in outputs.items():
        if args.output:
            (args.output / name).write_bytes(value.encode())
        elif (ROOT / "diagnostics" / name).read_bytes() != value.encode():
            parser.error(f"Output changed: {name}")
    print("Checked 1,440 complete-task assignments.")


if __name__ == "__main__":
    main()
