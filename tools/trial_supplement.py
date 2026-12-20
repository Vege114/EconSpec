"""Select the ten registered examples and draw the 480 matched outcomes.

Read the *verified* exhibits from trial_release. This supplement never loads
the answer texts, changes the scoring procedure, or runs a submitted program.
"""

import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from . import trial_reader as reader
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_reader as reader

tables = reader.tables
require = tables.require
LABELS = (
    "A_only",
    "B_only",
    "values_only",
    "wrong_claim",
    "C_check",
    "C_proof",
    "C_covered",
    "need_question",
    "outside_scope",
    "replay",
)


def _examples(cells):
    """Same rules and ordering as examples-method.md, including empty categories."""
    hits = defaultdict(list)
    for (item, system, arm), row in sorted(cells.items()):
        stage, kind = row["first_failed_check"], row["stratum"]
        if row["receipt"] != "submitted":
            continue
        passed = row["passed"] == "1"
        if kind == "complete":
            if arm in ("A", "B") and passed:
                other = cells[item, system, "B" if arm == "A" else "A"]
                if other["receipt"] == "submitted" and other["passed"] == "0":
                    hits[arm + "_only"].append(row)
            if (
                stage == "semantics"
                and row["mismatched_values"] == "0"
                and row["reproduced"] == "1"
            ):
                hits["values_only"].append(row)
            if passed and row["false_claim"] == "accept":
                hits["wrong_claim"].append(row)
            if stage == "replay":
                hits["replay"].append(row)
            if arm == "C":
                if stage == "independent_check":
                    hits["C_check"].append(row)
                if stage == "theorem":
                    hits["C_proof"].append(row)
                if row["eligible"] == row["proved"] == "1":
                    hits["C_covered"].append(row)
        elif kind == "incomplete" and row["action"] != "clarify":
            hits["need_question"].append(row)
        elif kind == "unsupported" and row["action"] != "unsupported":
            hits["outside_scope"].append(row)
    rows = []
    for label in LABELS:
        group = hits[label]
        item = group[0] if group else {}
        rows.append(
            {
                "label": label,
                "count": len(group),
                **{k: item.get(k) for k in ("id", "system", "arm", "run")},
            }
        )
    return rows


def _conditions(cells, coverage):
    """Reconcile all nine denominators, including zero eligible items."""
    rows = []
    eligible = {}
    for row in cells.values():
        value = row["eligible"]
        require(
            value in ("0", "1") and eligible.setdefault(row["id"], value) == value,
            "Inconsistent eligibility",
        )
        require(row["proved"] == "0" or value == row["proved"] == "1", "Ineligible proof")
    complete = [r for r in cells.values() if r["stratum"] == "complete" and r["arm"] == "C"]
    for system in tables.SYSTEMS:
        subset = [r for r in complete if system == "pooled" or r["system"] == system]
        for label, flag in (("all", None), ("eligible", "1"), ("ineligible", "0")):
            group = [r for r in subset if flag is None or r["eligible"] == flag]
            stages = Counter(r["first_failed_check"] for r in group)
            passed = stages["passed"]
            checks, proofs = stages["independent_check"], stages["theorem"]
            reader._check(
                coverage.pop((system, label)),
                n=len(group),
                C_passed=passed,
                B_passed=sum(int(cells[r["id"], r["system"], "B"]["passed"]) for r in group),
                **{k: sum(int(r[k]) for r in group) for k in ("independent", "eligible", "proved")},
            )
            require(flag != "0" or not proofs, "Inapplicable proof required")
            rows.append(
                {
                    "system": system,
                    "eligibility": label,
                    "n": len(group),
                    "prior_met": passed + checks + proofs,
                    "independent_first_failed": checks,
                    "theorem_first_failed": proofs,
                    "passed": passed,
                }
            )
    require(not coverage, "Unknown coverage cells")
    return rows


# A and B are encoded by geometry as well as colour. In each panel the
# ten item positions follow anonymous item ID, not success or difficulty.
INK, QUIET, B, A = "#172C34", "#466064", "#006A62", "#9C4225"
LEGEND = {(1, 1): "均通过", (1, 0): "仅 A 通过", (0, 1): "仅 B 通过", (0, 0): "均未过"}


def _mark(x, y, key):
    if key == (1, 1):
        return f'<circle cx="{x}" cy="{y}" r="6.5" fill="#54717E"/>'
    if key == (0, 0):
        return f'<circle cx="{x}" cy="{y}" r="6" fill="white" stroke="#98A9AD" stroke-width="1.6"/>'
    color = A if key == (1, 0) else B
    sign = "M-5 0H5" + ("M0 -5V5" if key == (0, 1) else "")
    return (
        f'<g transform="translate({x} {y})">'
        f'<rect x="-8" y="-8" width="16" height="16" rx="2" fill="{color}"/>'
        f'<path d="{sign}" stroke="white" stroke-width="2.2"/></g>'
    )


def _matrix(pairs, synthetic):
    groups = defaultdict(list)
    for p in pairs:
        groups[p["family"], p["system"]].append((p["A"]["passed"], p["B"]["passed"]))
    title = "完整题的 480 对首次交付" + ("（合成资料）" if synthetic else "")
    svg = [
        (
            '<svg xmlns="http://www.w3.org/2000/svg" width="920" height="898" '
            'viewBox="0 0 920 898" font-family="sans-serif" font-size="18" fill="#172C34" '
            'role="img" aria-labelledby="title description">'
        ),
        f'<title id="title">{title}</title>',
        (
            '<desc id="description">每行一个题族。两个系统的同一道题在各自区块内处于相同的列。'
            "实心圆表示都通过，空心圆表示都未过，减号表示仅 A 通过，加号表示仅 B 通过。</desc>"
        ),
        '<rect width="920" height="898" fill="white"/>',
        f'<text x="22" y="35" font-size="25" font-weight="bold">{title}</text>',
    ]

    def label(x, y, value, color=INK):
        svg.append(f'<text x="{x}" y="{y}" text-anchor="middle" fill="{color}">{value}</text>')

    for i, (key, text) in enumerate(LEGEND.items()):
        x = 45 + 176 * i
        svg.append(_mark(x, 72, key))
        label(x + 71, 78, text)
    svg.append('<path d="M22 96H898" stroke="#A8BEC1"/>')
    for x, value in (
        (45, "题族"),
        (218, "S1"),
        (519, "S2"),
        (705, "仅 A"),
        (769, "仅 B"),
        (853, "B−A"),
    ):
        label(x, 125, value, QUIET)
    for family in range(1, 25):
        y = 153 + 28 * (family - 1)
        if family % 2:
            svg.append(f'<rect x="22" y="{y - 14}" width="876" height="28" fill="#F0F5F4"/>')
        label(45, y + 6, f"{family:02}", QUIET)
        counts = Counter()
        for panel, system in enumerate(reader.study.SYSTEMS):
            outcomes = groups[family, system]
            counts.update(outcomes)
            for k, key in enumerate(outcomes):
                svg.append(_mark(92 + 301 * panel + 28 * k, y, key))
        a, b = counts[1, 0], counts[0, 1]
        label(705, y + 6, a, A)
        label(769, y + 6, b, B)
        difference = 5 * (b - a)
        label(853, y + 6, f"{difference:+d}".replace("-", "−") if difference else "0")
    svg.extend(
        [
            '<path d="M22 833H898" stroke="#A8BEC1"/>',
            (
                '<text x="24" y="859" fill="#466064">每行 20 对。两系统各 10 题，均按匿名题号排序。'
                "仅 A、仅 B 两列合并两个系统。</text>"
            ),
            (
                '<text x="24" y="884" fill="#466064">末列为首次通过率差，单位为百分点。'
                "数值等于仅 B 与仅 A 通过的对数之差乘 5。</text>"
            ),
            "</svg>",
        ]
    )
    return "\n".join(svg) + "\n"


def render(directory, *, synthetic=False):
    verified = reader.load_data(directory)
    cells = reader._read(directory, "sessions", "id", "system", "arm")
    require(len(cells) == 2160, "Session count changed")
    # Use only identifiers and outcomes from the reconciled projection.
    for cases in verified["pairs"].values():
        for p in cases:
            for a in reader.ARMS:
                row = cells[p["id"], p["system"], a]
                require(
                    row["run"] == p[a]["run"] and row["passed"] == str(p[a]["passed"]),
                    "Session changed",
                )
    coverage = reader._read(directory, "coverage", "system", "eligibility")
    return {
        "examples.csv": tables._csv(_examples(cells)),
        "conditions.csv": tables._csv(_conditions(cells, coverage)),
        "matched.svg": _matrix(verified["pairs"]["complete"], synthetic),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Verified output from trial_release.py")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true", help="Compare exact bytes without writing")
    parser.add_argument("--synthetic", action="store_true", help="Label synthetic plot")
    args = parser.parse_args()
    try:
        files = render(args.directory, synthetic=args.synthetic)
        if args.check:
            require({p.name for p in args.output.iterdir()} == set(files), "Unexpected file set")
        else:
            args.output.mkdir()
        for name, content in files.items():
            target = args.output / name
            if args.check:
                require(target.read_bytes() == content.encode(), f"Rebuild differs for {name}")
            else:
                with target.open("xb") as out:
                    out.write(content.encode())
    except (OSError, KeyError, TypeError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
