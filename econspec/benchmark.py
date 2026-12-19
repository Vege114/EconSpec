"""Matched static experiments, independent baselines and published targets.

The comparison harness does not add an economic equation to either solver.
It aligns names and units, computes errors and keeps source reconstruction
separate from agreement between two programs.
"""

from __future__ import annotations

import json
from fractions import Fraction
from math import isclose
from pathlib import Path

from . import data_compute, propositions, replication, static_model
from .controls import direct, direct07, direct_data
from .experiments import counterfactual
from .model import SpecError, parse_model
from .resources import bundled_dir

TOLERANCE = 1e-10


def _load(name):
    return json.loads((bundled_dir("examples") / (name + ".json")).read_text(encoding="utf-8"))


def _align(row):
    values = list(row["prices"])
    for h in row["households"].values():
        values.extend([h["income"], *h["consumption"]])
    for f in row.get("firms", {}).values():
        values.extend((f["labor"], f["output"], f["profit"]))
    return values


def _observation(name, engine, control, labels, valid, residual):
    if len(labels) != len(engine) or len(labels) != len(control):
        raise SpecError(
            "benchmark_shape", name, "The comparison vectors have different dimensions."
        )
    errors = [abs(a - b) for a, b in zip(engine, control, strict=True)]
    matched = sum(
        isclose(a, b, rel_tol=TOLERANCE, abs_tol=1e-12)
        for a, b in zip(engine, control, strict=True)
    )
    return {
        "case": name,
        "quantities": labels,
        "econspec": engine,
        "direct": control,
        "matched": matched,
        "total": len(labels),
        "max_abs_difference": max(errors),
        "engine_verified": valid,
        "direct_max_residual": residual,
        "passed": valid and matched == len(labels) and residual <= 1e-9,
    }


def _competitive(name, solution, control, model):
    goods = model["goods"]
    labels = [f"p.{g}" for g in goods]
    actual = [solution["prices"][g] for g in goods]
    households = model["households"] if "households" in model else model["agents"]
    for h in households:
        i = h["id"]
        labels.extend([f"income.{i}", *(f"c.{i}.{g}" for g in goods)])
        actual.extend([solution["incomes"][i], *(solution["allocations"][i][g] for g in goods)])
    for f in model.get("firms", []):
        for k in ("input", "output", "profit"):
            labels.append(f"{k}.{f['id']}")
            actual.append(solution["firms"][f["id"]][k])
    row = _observation(
        name,
        [float(Fraction(x)) for x in actual],
        _align(control),
        labels,
        solution["checks"]["valid"],
        control["checks"]["max_abs_error"],
    )
    row["exact_when_rational"] = {
        k: v for k, v in zip(labels, actual, strict=True) if isinstance(v, str)
    }
    return row


def _surplus(shares, households):
    # Courtault & Magnani (2014), Appendix 1, reference bundle (0,1).
    amounts = []
    for a, h in zip(shares, households, strict=True):
        x, y = h["consumption"]
        amounts.append(y - (0.5 / x**a) ** (1 / (1 - a)))
    return 100 * sum(amounts) / sum(h["income"] for h in households)


def _rejected(f):
    try:
        f()
    except SpecError as exc:
        return {"rejected": True, "code": exc.code, "path": exc.path}
    except (ValueError, ArithmeticError) as exc:
        return {"rejected": True, "reason": str(exc)}
    return {"rejected": False}


def _negative_controls():
    bad = _load("heldout")
    bad["households"][0]["endowment"]["good3"] = -1
    owner = _load("two_sectors")
    owner["firms"][0]["owners"]["b"] = "1/3"
    share = _load("benchmark_holdout")
    share["parameters"]["a1"]["value"] = 2
    transfer = _load("transfer_certificate")
    transfer["transfer"]["amount"] = 6

    def row(engine, control):
        return {"econspec": _rejected(engine), "direct": _rejected(control)}

    return {
        "negative_endowment": row(
            lambda: static_model.parse(bad),
            lambda: direct.three(endowments=((1, 2, -1), (1, 0, 2))),
        ),
        "incomplete_ownership": row(
            lambda: static_model.parse(owner),
            lambda: direct.production(owners=(("1/3", "1/3"), (0, 1))),
        ),
        "infeasible_transfer": row(
            lambda: counterfactual(parse_model(transfer["model"]), transfer["transfer"]),
            lambda: direct.transfer(amount=6),
        ),
        "invalid_share": row(lambda: static_model.parse(share), lambda: direct07.solve(a1=2)),
        "negative_privacy": row(
            lambda: data_compute.Parameters(phi=-1), lambda: direct_data.solve(phi=-1)
        ),
    }


def run() -> dict:
    from .api import call_tool

    comparisons = []
    paper_cells = []
    controls = direct.three()
    for name, key in (("heldout", "u0"), ("heldout_change", "u2"), ("two_sectors", None)):
        model = _load(name)
        solution = call_tool("solve_equilibrium", {"model": model})
        ctrl = controls[key] if key else direct.production()
        comparisons.append(_competitive(name, solution, ctrl, model))
    for name, a1, printed in (("benchmark_holdout", 0.5, 3.29), ("benchmark_change", 0.75, 11.09)):
        model = _load(name)
        solution = call_tool("solve_equilibrium", {"model": model})
        standalone = direct07.solve(a1)
        control = {
            "prices": list(standalone["prices"].values()),
            "households": {
                str(h["id"]): {"income": h["income"], "consumption": [h["x"], h["y"]]}
                for h in standalone["households"]
            },
            "checks": {"max_abs_error": standalone["max_abs_residual"]},
        }
        comparisons.append(_competitive(name, solution, control, model))
        households = [
            {
                "income": float(Fraction(m)),
                "consumption": [float(Fraction(solution["allocations"][i][g])) for g in ("x", "y")],
            }
            for i, m in solution["incomes"].items()
        ]
        value = _surplus([a1, 0.25], households)
        other = _surplus([a1, 0.25], control["households"].values())
        paper_cells.append(
            {
                "case": name,
                "printed_percent": printed,
                "computed_percent": value,
                "direct_percent": other,
                "matched": max(abs(value - printed), abs(other - printed)) < 0.005,
            }
        )
    scenario = _load("transfer_certificate")
    trial = call_tool("counterfactual", scenario)
    direct_trial = direct.transfer()
    for phase, key in (("baseline", "before"), ("after", "after")):
        comparisons.append(
            _competitive("transfer_" + phase, trial[phase], direct_trial[key], scenario["model"])
        )
    for case, overrides in (("table1", {}), ("positive_cost", {"eta1": 0.7, "phi": 0.004})):
        p = data_compute.Parameters(**overrides)
        control = direct_data.solve(**overrides)
        for regime in data_compute.REGIMES:
            solution = data_compute.solve(p, regime)
            checks = data_compute.verify(p, regime, solution)
            metrics = ["L_s", "kappa", "d", "K_c", "delta_N", "log_c", "W"]
            row = _observation(
                case + "_" + regime,
                [solution[k] for k in metrics],
                [control[regime][k] for k in metrics],
                metrics,
                checks["valid"],
                control[regime]["residual"],
            )
            row["engine_equations"] = list(checks["residuals"])
            comparisons.append(row)
    exhibits = replication.section("summary")
    figures = exhibits["figures"]

    def counts(keys, mode):
        return {key: sum(figures[n][mode][key] for n in keys) for key in ("matched", "total")}

    negative = _negative_controls()
    claim = propositions.run(_load("privacy_claim"))
    return {
        "suite": "v0.7",
        "engine_at_holdout": "284c2dd",
        "relative_tolerance": TOLERANCE,
        "absolute_tolerance": 1e-12,
        "comparison_count": len(comparisons),
        "passed_comparisons": sum(row["passed"] for row in comparisons),
        "comparisons": comparisons,
        "negative_controls": negative,
        "standalone_files": {
            module.__name__.split(".")[-1]: len(
                Path(module.__file__).read_text(encoding="utf-8").splitlines()
            )
            for module in (direct, direct07, direct_data)
        },
        "published": {
            "courtault_magnani_A1": paper_cells,
            "xie_wei_li_tables": exhibits["tables"],
            "figures_2_to_7": counts(list("234567"), "printed"),
            "figures_9_and_10": {
                m: counts(["9", "10"], m) for m in ("printed", "inferred", "foc", "figure")
            },
            "scope": exhibits["scope"],
        },
        "counterexample": {
            "status": claim["status"],
            "phi": claim["witness"]["value"] if claim["witness"] else None,
        },
        "published_discrepancies": {
            "xie_wei_li_tables": {
                name: row["total"] - row["matched"] for name, row in exhibits["tables"].items()
            },
            "figures_9_and_10_by_mode": {
                mode: sum(
                    figures[n][mode]["total"] - figures[n][mode]["matched"] for n in ("9", "10")
                )
                for mode in ("printed", "inferred", "foc", "figure")
            },
        },
        "comparison_failures": [row["case"] for row in comparisons if not row["passed"]]
        + [k for k, v in negative.items() if not all(t["rejected"] for t in v.values())]
        + [cell["case"] for cell in paper_cells if not cell["matched"]],
    }
