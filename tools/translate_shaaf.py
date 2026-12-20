"""Translate only the locked Shaaf (2008) inputs. Never read printed targets."""

import argparse
import hashlib
import json
import math
from pathlib import Path

from econspec import solow
from econspec.controls import shaaf

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence/v2.5"
INPUT_HASH = "1189305b7972416cc9cf7cd69f69d508c8b4dab19d462215d95f7a4d292e2831"


def read_inputs(root=EVIDENCE):
    data = (root / "input-map.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != INPUT_HASH:
        raise ValueError("Input mapping changed after the blind extraction.")
    spec = json.loads(data)
    design = json.loads((root / "freeze.json").read_bytes())
    if spec["source"] != design["source"]:
        raise ValueError("Source or PDF identity changed.")
    return spec, design["criteria"]


def translate(data):
    """Map the tabulated primitives, reporting conventions and page numbers."""
    if [(e["number"], e["printed"]) for e in data["equations"]] != [
        (4, "y=Ak^a"),
        (5, "y=c+sy"),
        (6, "y=c+i"),
        (7, "i*=sy*=sf(k*)"),
        (8, "Γk=k"),
    ]:
        raise ValueError("Unrecognized source equations. Revisit the mapping before solving.")
    pars = {k: row["value"] for k, row in data["parameters"].items()}

    def source(row):
        return f"Shaaf (2008), p. {row['page']}, {row['symbol']}."

    sources = {k: source(row) for k, row in data["parameters"].items()}
    sources["productivity"] += " Normalization inferred from the worksheet header."
    rates = {x["id"]: x for x in data["scenarios"]}
    for key, rate in zip(solow.RATES.values(), ("s1", "s2"), strict=True):
        pars[key] = rates[rate]["saving_rate"]
        sources[key] = source(rates[rate])
    sources.update(
        production="p. 58 (4), normalized to the p. 60 worksheet.",
        saving="p. 58 (5), (7). Apply each p. 63 saving rate to output.",
        consumption="p. 58 (5), (6). Saving finances investment.",
        replacement="p. 60 worksheet I=d*k. Population and efficiency growth are both zero.",
        transition="Supplement to p. 59 (8). Current saving augments undepreciated capital.",
        growth="Assumed net rate of change in k. Equation (8) omits its denominator.",
        steady="p. 58 (7) and p. 60 replacement schedule. Select the positive branch.",
        golden="p. 59 golden rule with n=g=0. Public reference, excluded as a holdout.",
        dilution="p. 60 assumes n=g=0. Discrete compounding outside that case is an extension.",
    )
    max_k = max(max(f["capital_labels"]) for f in data["figures"].values())
    return {
        "kind": solow.KIND,
        "parameters": pars,
        "capital": list(range(max_k + 1)),
        "sources": sources,
    }


def worksheet(inputs, candidate):
    rows = {}
    alternatives = []
    for row in candidate["rows"]:
        k = int(row["capital"])
        a, b = row["baseline"], row["policy"]
        rows[k] = {
            "k": k,
            "y": row["output"],
            "s1_y": a["investment"],
            "s2_y": b["investment"],
            "c": a["consumption"],
            "I": row["replacement"],
            "c_prime": row["sustainable"],
            "Gk1": a["growth"],
            "Gk2": b["growth"],
        }
        alternatives.append(
            {
                "k": k,
                "c_s1": a["consumption"],
                "c_s2": b["consumption"],
                "c_replacement": row["sustainable"],
                "delta_k1": a["next_capital"] - k,
                "delta_k2": b["next_capital"] - k,
                "gross_Gk1": a["next_capital"] / k if k else None,
                "gross_Gk2": b["next_capital"] / k if k else None,
            }
        )
    return {
        "rows": [rows[k] for k in inputs["table"]["k"]],
        "steady": {"s1": candidate["steady"]["baseline"], "s2": candidate["steady"]["policy"]},
        "counterfactual": candidate["comparison"],
        "figures": {
            f: [rows[k] for k in range(max(v["capital_labels"]) + 1)]
            for f, v in inputs["figures"].items()
        },
        "alternatives": alternatives,
    }


def compare_control(prediction, independent, criteria):
    errors = {}
    undefined = []

    def visit(x, y, path):
        if isinstance(x, dict):
            if not isinstance(y, dict) or x.keys() != y.keys():
                raise ValueError(f"Keys differ at {path}.")
            for k, v in x.items():
                visit(v, y[k], f"{path}.{k}")
        elif isinstance(x, list):
            for i, (u, v) in enumerate(zip(x, y, strict=True)):
                visit(u, v, f"{path}[{i}]")
        elif x is None and y is None:
            undefined.append(path)
        else:
            if type(x) not in (int, float) or type(y) not in (int, float):
                raise ValueError(f"Non-numeric comparison at {path}.")
            if not math.isclose(x, y, abs_tol=criteria["absolute"], rel_tol=criteria["relative"]):
                raise ValueError(f"Independent comparison failed at {path}.")
            errors[path] = abs(x - y)

    for k, v in prediction.items():
        visit(v, independent[k], k)
    largest = max(errors, key=errors.get)
    if independent["diagnostics"]["max_residual"] > criteria["residual"]:
        raise ValueError("Independent residual exceeds registered threshold.")
    return {
        "matched": len(errors),
        "max_absolute_error": errors[largest],
        "worst": largest,
        "undefined": undefined,
        "residuals": independent["diagnostics"],
        "scope": "Includes reused cells, axes and derived alternatives.",
    }


def prepare(root=EVIDENCE):
    data, criteria = read_inputs(root)
    model = translate(data)
    result = solow.solve(solow.parse(model))
    if not result["checks"]["valid"] or result["checks"]["residual"] > criteria["residual"]:
        raise ValueError("Model equations failed.")
    prediction = worksheet(data, result["candidate"])
    independent = shaaf.run(data)
    comparison = compare_control(prediction, independent, criteria)
    return {
        "model.json": model,
        "prediction.json": prediction,
        "independent.json": independent,
        "cross-check.json": {
            "control": comparison,
            "equilibrium": result["checks"],
            "choices": {
                "direct": ["y", "s1_y", "s2_y", "I"],
                "supplemented": {
                    "c": "(1-s1)y",
                    "c_prime": "y-I",
                    "Gki": "(si y-I)/k for k>0; undefined at zero",
                },
                "steady": "s1 primary, s2 separate. k_star and k_golden are public references.",
                "calibrated_to_targets": [],
                "graph": "Read both growth series on the originally labelled k grid, with no shifts or scaling.",
            },
        },
    }


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    files = prepare()
    args.output.mkdir(parents=True, exist_ok=False)
    for key, value in files.items():
        (args.output / key).write_bytes(encoded(value))
    print(json.dumps(files["cross-check.json"]["control"], indent=2))


if __name__ == "__main__":
    main()
