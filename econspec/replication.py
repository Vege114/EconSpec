"""Reproducible numerical exhibits. Published data are only read for comparison."""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path

from .algorithm import solve_algorithm
from .data_compute import METRICS, REGIMES, Parameters, bisect_zero, experiment, solve
from .decimal_audit import reference
from .digital import solve_digital
from .model import SpecError
from .resale import audit_row, solve_all
from .synthesis import solve_synthesis


def _resource(name: str):
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))


_SMALL = ("kappa", "d", "W", "delta_N")
_FULL = ("kappa", "d", "delta_N", "W", "log_c", "privacy")
# Integer indices avoid accumulating grid errors. Fig. 5 has two abscissas.
GRIDS = {
    "N": (1, 50, 10),
    "eta1": (5, 95, 100),
    "eta2": (20, 90, 100),
    "gamma": (20, 60, 10),
    "phi": (1, 100, 100),
    "beta1": (20, 80, 100),
    "q_c": (11, 40, 10),
}
FIGURES = {
    "2": (("N",), _SMALL),
    "3": (("eta1",), _FULL),
    "4": (("eta2",), _FULL),
    "5": (("eta1", "eta2"), ("d",)),
    "6": (("gamma",), _SMALL),
    "7": (("phi",), _SMALL),
    "9": (("beta1",), ("kappa", "d", "K_c", "L_1", "L_2", "W")),
    "10": (("q_c",), ("kappa", "d", "K_c", "W", "delta_N", "kappa_cn")),
}
MODES = ("printed", "inferred", "foc", "figure")
SECTIONS = ("summary", "tables", *(f"figure{n}" for n in FIGURES), "extensions")


def _counts(items: list[dict]) -> dict:
    return {"matched": sum(c["passed"] for c in items), "total": len(items)}


def _table(source: dict, actual: dict) -> dict:
    metrics = source["metrics"]
    cells = []
    for column, values in source["columns"].items():
        for metric, target in zip(metrics, values, strict=True):
            value = actual[column][metric]
            cells.append(
                {
                    "column": column,
                    "metric": metric,
                    "published": target,
                    "computed": value,
                    "error": value - target,
                    "passed": abs(value - target) <= 0.00005,
                }
            )
    return {
        "page": source["page"],
        "metrics": metrics,
        "columns": list(source["columns"]),
        "results": actual,
        "cells": cells,
        **_counts(cells),
    }


def tables() -> dict:
    original = _resource("paper_tables.json")
    p = Parameters(**original["1"]["parameters"])
    baseline = experiment(p)
    audit = {}
    for regime in REGIMES:
        high = reference(original["1"]["parameters"], regime)
        error = max(
            abs(Decimal.from_float(baseline[regime][k]) - Decimal(value))
            for k, value in high["values"].items()
        )
        audit[regime] = {**high, "max_absolute_error": float(error)}
    resale = solve_all(p)
    a1 = original["A1"]
    synthesis = solve_synthesis(p, **a1["parameters"])
    alternative = replace(p, chi_s=0.5, chi_c=0.5)
    simulated = solve_synthesis(alternative, **a1["parameters"])
    audits = {}
    for branch, values in original["3"]["columns"].items():
        audits[branch] = audit_row(p, branch, dict(zip(METRICS, values, strict=True)))
    # Appendix I: substituting β / (α + β) into the stated mapping.
    ratio = 0.46
    return {
        "source": original["source"],
        "model": p.to_dict(),
        "elasticity": {
            "ratio": ratio,
            "eta": ratio / ((1 - ratio) ** 2 + ratio),
            "reported": 0.6494,
            "used": p.eta1,
        },
        "independent_check": audit,
        "baseline": baseline,
        "tables": {
            "2": _table(original["2"], {r: baseline[r] for r in REGIMES}),
            "3": {**_table(original["3"], resale), "published_checks": audits},
            "A1": {**_table(a1, synthesis), "parameters": a1["parameters"]},
            "A1_inferred": {
                **_table(a1, simulated),
                "parameters": {
                    **a1["parameters"],
                    "chi_s": alternative.chi_s,
                    "chi_c": alternative.chi_c,
                },
            },
        },
    }


def _point(p: Parameters, fig: str, mode: str, key: str, x: float, regime: str) -> dict:
    if fig == "9":
        return solve_digital(p, regime, x, beta2=0.5, literal=mode in ("printed", "inferred"))
    if fig == "10":
        variant = "printed" if mode == "inferred" else mode
        return solve_algorithm(p, regime, x, A=2.0, variant=variant)
    return solve(replace(p, **{key: x}), regime)


def _crossing(p: Parameters, key: str, low: float, high: float) -> dict:
    def gap(x: float) -> float:
        model = replace(p, **{key: x})
        return solve(model, "market")["d"] - solve(model, "planner")["d"]

    x = bisect_zero(gap, low, high)
    return {"x": x, "d": solve(replace(p, **{key: x}), "planner")["d"], "gap": gap(x)}


def figure(fig: str, mode: str = "printed") -> dict:
    """Recompute an exhibit. Only 'figure' uses chart-driven readings of formulas."""
    if not isinstance(fig, str) or fig not in FIGURES:
        raise SpecError("invalid_figure", "figure", "Choose 2–7, 9 or 10.")
    if mode not in MODES or (fig not in ("9", "10") and mode != "printed"):
        raise SpecError("invalid_mode", "mode", "Use printed for the baseline figures.")
    refs = [r for r in _resource("figure_refs.json") if r["figure"] == int(fig)]
    abscissas, metrics = FIGURES[fig]
    p = Parameters(phi=0.01) if fig == "5" else Parameters()
    if mode != "printed":
        p = replace(p, chi_s=0.5, chi_c=0.5)
    regimes = ("closed", "open") if fig == "10" else REGIMES
    target_keys = {"W": "W_chart"} if fig == "9" and mode == "figure" else {}
    extra = {"9": {"beta2": 0.5}, "10": {"A": 2.0}}.get(fig, {})
    series = []
    checks = []
    residual = 0.0
    for key in abscissas:
        lo, hi, divisor = GRIDS[key]
        points = []
        for step in range(lo, hi + 1):
            x = step / divisor
            point = {"x": x}
            for regime in regimes:
                row = _point(p, fig, mode, key, x, regime)
                residual = max(residual, row["residual"])
                keep = (*METRICS, "residual", *metrics, *target_keys.values())
                if fig == "9":
                    keep += ("delta_N_chart", "W_chart", "production_wedge")
                if fig == "10":
                    keep += ("profit", "printed_residual", "foc_residual")
                point[regime] = {field: row[field] for field in dict.fromkeys(keep)}
            points.append(point)
        indexed = {pt["x"]: pt for pt in points}
        for ref in refs:
            if ref.get("parameter", key) != key:
                continue
            metric, regime = ref["metric"], ref["regime"]
            evaluated_key = target_keys.get(metric, metric)
            value = indexed[ref["x"]][regime][evaluated_key]
            error = value - ref["y"]
            checks.append(
                {
                    **ref,
                    "parameter": key,
                    "evaluated_key": evaluated_key,
                    "computed": value,
                    "error": error,
                    "passed": abs(error) <= ref["tolerance"],
                }
            )
        series.append({"parameter": key, "points": points})
        if fig == "5":
            series[-1]["crossing"] = _crossing(p, key, lo / divisor, hi / divisor)
    return {
        "figure": fig,
        "mode": mode,
        "parameters": {**asdict(p), **extra},
        "regimes": list(regimes),
        "metrics": list(metrics),
        "evaluated_keys": target_keys,
        "series": series,
        "checks": checks,
        **_counts(checks),
        "max_residual": residual,
    }


def figures() -> dict:
    return {
        fig: {m: figure(fig, m) for m in (MODES if fig in ("9", "10") else ("printed",))}
        for fig in FIGURES
    }


def summary(data: dict, plots: dict) -> dict:
    t = data["tables"]
    return {
        "source": data["source"],
        "model": data["model"],
        "elasticity": data["elasticity"],
        "tables": {n: {k: cells[k] for k in ("matched", "total")} for n, cells in t.items()},
        "baseline": data["baseline"],
        "independent_check": data["independent_check"],
        "mixed_identity": t["3"]["published_checks"]["mixed"]["mixed_identity"],
        "figures": {
            n: {
                m: {k: z[k] for k in ("matched", "total", "max_residual")} for m, z in modes.items()
            }
            for n, modes in plots.items()
        },
        "crossings": {s["parameter"]: s["crossing"] for s in plots["5"]["printed"]["series"]},
        "scope": "Tables use ±0.00005. Figures use digitized line tolerances. Modes other than printed are conditional reconstructions. Figures 9 and 10 require assumed beta2=0.5 and A=2 respectively.",
    }


def section(name: str) -> dict:
    """Bounded responses for MCP. Each comparison mode is explicitly labeled."""
    if not isinstance(name, str) or name not in SECTIONS:
        raise SpecError("invalid_section", "section", "Choose a named paper exhibit.")
    if name == "summary":
        return summary(tables(), figures())
    if name == "tables":
        return tables()
    if name == "extensions":
        from .extensions import illustrations

        return {"illustrations": illustrations()}
    fig = name.removeprefix("figure")
    return {
        "figure": fig,
        "modes": {m: figure(fig, m) for m in (MODES if fig in ("9", "10") else ("printed",))},
    }


def reproduce() -> dict:
    from .extensions import illustrations

    data = tables()
    plots = figures()
    return {
        **data,
        "summary": summary(data, plots),
        "figures": plots,
        "illustrations": illustrations(),
    }
