"""Rebuild the two precomputed interpretations without fitting to observed outcomes."""

import argparse
import csv
import json
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path

from .compare_shaaf import compare
from .translate_shaaf import EVIDENCE, ROOT, encoded, prepare

LOCK = "00008d7181e14b1097d6c5b59391a6b7894e09feb20ae31e4e42febe573de11b"


def _locked(root=ROOT):
    base = root / "docs/evidence/v2.5"
    lock = json.loads((base / "prediction-lock.json").read_bytes())
    for key, digest in lock["files"].items():
        f = Path(key)
        if (
            f.is_absolute()
            or ".." in f.parts
            or sha256((root / f).read_bytes()).hexdigest() != digest
        ):
            raise ValueError(f"Frozen input changed: {key}")
    observed = (base / "targets.json").read_bytes()
    if sha256(observed).hexdigest() != lock["target_sha256"]:
        raise ValueError("Observed data do not match the sealed source.")
    fresh = prepare(base)
    if encoded(fresh["prediction.json"]) != (base / "prepared/prediction.json").read_bytes():
        raise ValueError("The frozen prediction did not reproduce.")
    return fresh["prediction.json"], json.loads(observed)


def results():
    forecast, observed = _locked()
    primary = compare(forecast, observed)
    alt = deepcopy(forecast)
    by_k = {a["k"]: a for a in forecast["alternatives"]}
    for series in (alt["rows"], *alt["figures"].values()):
        for row in series:
            for j in (1, 2):
                row["Gk" + str(j)] = by_k[row["k"]]["delta_k" + str(j)]
    sensitivity = compare(alt, observed)
    return {
        "prediction_commit": LOCK,
        "parameters_fitted_to_targets": [],
        "primary": primary,
        "alternative": {
            "expression": "net_change = s*y - d*k",
            "scope": "Change only the units of Gk, keep both saving rates, all parameters and the pixel mapping fixed.",
            "table": {key: sensitivity["by_column"][key] for key in ("Gk1", "Gk2")},
            "figure_7": sensitivity["by_group"]["figure_7"],
            "records": [
                r
                for r in sensitivity["records"]
                if r["column"] in ("Gk1", "Gk2") and r["group"] != "figure_6"
            ],
        },
    }


def comparison_csv(report):
    f = StringIO()
    writer = csv.writer(f, lineterminator="\n")
    columns = (
        "group",
        "source",
        "figure",
        "column",
        "k",
        "scenario",
        "printed",
        "prediction",
        "tolerance",
        "error",
        "status",
        "reason",
    )
    writer.writerow(["interpretation", *columns, "location"])
    for label in ("primary", "alternative"):
        for row in report[label]["records"]:
            writer.writerow(
                [
                    label,
                    *(row[k] for k in columns),
                    json.dumps(row["location"], ensure_ascii=False, separators=(",", ":")),
                ]
            )
    return f.getvalue()


def chart(report):
    """One pair of series per panel on identical axes, with measured values at their own k."""
    pieces = [
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1060 456" width="1060" height="456" role="img" aria-labelledby="title description">
<title id="title">图 7 的可读坐标更接近资本净增量</title>
<desc id="description">两幅图使用同一纵轴，空心圆是原图的测量值。增长率只命中 1 点。资本净增量命中 34 点。两种解释都保留 2 个无法读数的点。</desc>
<rect width="1060" height="456" fill="#faf9f5" rx="12"/>
<g font-family="system-ui, sans-serif" font-size="14" fill="#163538">
<text x="32" y="38" font-weight="700" font-size="19">同一组图上坐标，两种纵轴解释</text>
<path d="M532 32h24" stroke="#086c65" stroke-width="3"/><text x="563" y="37">储蓄率 50%</text>
<path d="M678 32h24" stroke="#b14e29" stroke-width="3"/><text x="709" y="37">储蓄率 70%</text>
<circle cx="842" cy="32" r="4" stroke="#36474d" stroke-width="2" fill="#faf9f5"/><text x="854" y="37">论文图 7 的可读点</text>"""
    ]
    for index, (key, label) in enumerate(
        (("primary", "主检验 · 资本增长率"), ("alternative", "备选解释 · 资本净增量"))
    ):
        rows = [r for r in report[key]["records"] if r["group"] == "figure_7"]
        hit = sum(r["status"] == "match" for r in rows)
        n = sum(r["status"] != "unavailable" for r in rows)
        start = 72 + index * 516

        def x(k, left=start):
            return left + k * 12.1

        def y(v):
            return 113 + (1.4 - v) * 116

        pieces.append(
            f'<text x="{start - 20}" y="85" font-size="17" font-weight="650">{label}</text>'
        )
        pieces.append(
            f'<text x="{start + 422}" y="85" text-anchor="end" font-weight="650">吻合 {hit} / {n}</text>'
        )
        for tick in (-0.8, -0.4, 0, 0.4, 0.8, 1.2, 1.4):
            ink = "#98a9a6" if tick == 0 else "#d9dedb"
            pieces.append(
                f'<path d="M{start} {y(tick):.2f}h423.5" stroke="{ink}"/><text x="{start - 10}" y="{y(tick) + 5:.2f}" fill="#506866" text-anchor="end">{tick:g}</text>'
            )
        for k in range(0, 36, 5):
            pieces.append(f'<text x="{x(k):.2f}" y="392" text-anchor="middle">{k}</text>')
        pieces.append(
            f'<text x="{start + 211}" y="426" text-anchor="middle" fill="#506866">每名劳动者的资本 k</text>'
        )
        for column, color in (("Gk1", "#086c65"), ("Gk2", "#b14e29")):
            pts = sorted([r for r in rows if r["column"] == column], key=lambda r: r["k"])
            poly = " ".join(f"{x(p['k']):.3f},{y(p['prediction']):.3f}" for p in pts)
            pieces.append(
                f'<polyline points="{poly}" fill="none" stroke="{color}" stroke-width="2.8" stroke-linejoin="round"/>'
            )
            for p in pts:
                if p["status"] == "unavailable":
                    continue
                pieces.append(
                    f'<circle cx="{x(p["k"]):.3f}" cy="{y(p["printed"]):.3f}" r="3.9" fill="#faf9f5" stroke="{color}" stroke-width="1.9"><title>k={p["k"]}，读图 {p["printed"]:.4f}，计算 {p["prediction"]:.4f}</title></circle>'
                )
    pieces.append("</g></svg>\n")
    return "\n".join(pieces)


def build():
    report = results()
    return {
        "comparisons.json": encoded(report),
        "comparisons.csv": comparison_csv(report).encode(),
        "growth.svg": chart(report).encode(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        help="Write a new directory. By default verify the published outputs.",
    )
    args = parser.parse_args()
    files = build()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=False)
        for name, content in files.items():
            (args.output / name).write_bytes(content)
    else:
        for name, content in files.items():
            if (EVIDENCE / name).read_bytes() != content:
                raise SystemExit(f"Mismatch: {name}")
    r = json.loads(files["comparisons.json"])
    for name, group in r["primary"]["by_group"].items():
        print(name, group)
    print("alternative Gk", r["alternative"]["table"], r["alternative"]["figure_7"])


if __name__ == "__main__":
    main()
