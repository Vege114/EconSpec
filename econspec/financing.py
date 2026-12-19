"""Search for tax rates that fund a subsidy when the data tax base is endogenous."""

from __future__ import annotations

import math
from dataclasses import replace
from fractions import Fraction
from itertools import pairwise

from . import instruments as im
from . import portfolio
from .model import SpecError, fields

MAX_BRACKETS = 8
MAX_STEPS = 80
RATE_WIDTH = 1e-10
FISCAL_TOLERANCE = 1e-9
SCHEMA = {
    "type": "object",
    "properties": {
        "model": im.MODEL_SCHEMA,
        "capacities": portfolio.SCHEMA["properties"]["capacities"],
        "upper": {**im.MODEL_SCHEMA["properties"]["data_income_tax"], "default": 0.9},
        "steps": {"type": "integer", "minimum": 2, "maximum": MAX_STEPS, "default": 36},
    },
    "required": ["model"],
    "additionalProperties": False,
}


def _sample(m: im.Mix, t: float) -> dict:
    """Recompute purchases, prices, data sales and revenues at each tax rate."""
    try:
        taxed = replace(m, data_income_tax=t)
        row = im.solve_market(taxed)
        tax_base = taxed.household_data_share * row["raw_data_revenue"]
        revenue = math.fsum((row["data_tax"], row["public_data_revenue"], row["public_rent"]))
        gap = row["tax"]
        scale = max(row["subsidy"], revenue)
        if not math.isfinite(revenue):
            raise SpecError("numeric_range", "revenue", "Total receipts are not finite.")
        return {
            "rate": t,
            "status": "verified",
            "revenue": revenue,
            "data_tax": row["data_tax"],
            "tax_base": tax_base,
            "subsidy": row["subsidy"],
            "gap": gap,
            "relative_gap": gap / scale if scale else 0.0,
            "W": row["W"],
            "d": row["d"],
            "K_c2": row["K_c2"],
            "capacity_branch": row["capacity_branch"],
        }
    except (ArithmeticError, SpecError) as exc:
        error = (
            exc.to_dict()
            if isinstance(exc, SpecError)
            else {
                "code": "numeric_range",
                "path": "revenue",
                "message": "Could not sum public receipts.",
            }
        )
        return {"rate": t, "status": "unsolved", "error": error}


def _locate(m, left, right):
    """Keep a verified, weakly surplus endpoint and disclose its small rebate."""
    for _ in range(64):
        a, b = left["rate"], right["rate"]
        funded = left if left["gap"] <= 0 else right
        if b - a <= RATE_WIDTH and abs(funded["relative_gap"]) <= FISCAL_TOLERANCE:
            return {
                "lower": a,
                "upper": b,
                "lower_gap": left["gap"],
                "upper_gap": right["gap"],
                "point": funded,
            }
        mid = a + (b - a) / 2
        if not a < mid < b:
            break
        sample = _sample(m, mid)
        if sample["status"] != "verified":
            return {"lower": a, "upper": b, "error": sample["error"]}
        if sample["gap"] == 0:
            left = right = sample
        elif (left["gap"] > 0) == (sample["gap"] > 0):
            left = sample
        else:
            right = sample
    return {"lower": left["rate"], "upper": right["rate"], "error": {"code": "precision_limit"}}


def _schedule(m, rates):
    grid = [_sample(m, t) for t in rates]
    errors, brackets = [], []
    case = {
        "capacity": m.innovation_capacity,
        "grid": grid,
        "unresolved_intervals": errors,
        "candidates": [],
    }
    try:
        ref = im.solve(m)
        neutral = ref["neutral"]
        case["reference"] = {
            "model": m.to_dict(),
            "candidate": ref["candidate"],
            "checks": ref["checks"],
            "neutral": neutral,
            "neutral_checks": ref["reference_checks"]["neutral"],
            "delta_W": ref["comparison"]["vs_neutral"]["delta_W"],
        }
    except SpecError as exc:
        case.update(status="undetermined", reference=None, error=exc.to_dict())
        return case
    if grid[0]["status"] == "verified" and grid[0]["gap"] == 0:
        # The question is whether any positive tax is necessary. Do not return
        # a fictitious collection of distinct roots when the tax base is zero.
        case["status"] = "already_balanced"
        return case
    for i, p in enumerate(grid):
        if p["status"] == "verified" and p["gap"] == 0:
            brackets.append((p, p))
        if i == len(grid) - 1:
            break
        q = grid[i + 1]
        if "gap" not in p or "gap" not in q:
            errors.append(
                {"lower": p["rate"], "upper": q["rate"], "error": {"code": "unsolved_endpoint"}}
            )
        elif (p["gap"] < 0 < q["gap"]) or (p["gap"] > 0 > q["gap"]):
            brackets.append((p, q))
    for i, (l, r) in enumerate(brackets):
        if i >= MAX_BRACKETS:
            errors.append(
                {"lower": l["rate"], "upper": r["rate"], "error": {"code": "bracket_limit"}}
            )
            continue
        interval = _locate(m, l, r)
        if "error" in interval:
            errors.append(interval)
            continue
        p = interval["point"]
        taxed = replace(m, data_income_tax=p["rate"])
        candidate = im.solve_market(taxed)
        verified = im.verify(taxed, candidate)
        if not verified["valid"] or candidate["tax"] > 0 or candidate["tax"] != p["gap"]:
            raise SpecError(
                "invalid_candidate", "financing", "Candidate fails budget verification."
            )
        case["candidates"].append(
            {
                **interval,
                "model": taxed.to_dict(),
                "candidate": candidate,
                "checks": verified,
                "delta_W": candidate["W"] - neutral["W"],
                "delta_d": candidate["d"] - neutral["d"],
                "vs_zero_tax": candidate["W"] - ref["candidate"]["W"],
            }
        )
    case["status"] = (
        "undetermined" if errors else "located" if case["candidates"] else "no_crossing"
    )
    return case


def run(spec):
    """Bracket each observed sign change. No monotonicity or uniqueness is assumed."""
    fields(spec, "financing", ("model",), ("capacities", "upper", "steps"))
    model = im.parse(spec["model"])
    if model.data_income_tax:
        raise SpecError(
            "conflicting_input", "model.data_income_tax", "Omit the tax rate to solve for it."
        )
    if "capacities" in spec and model.innovation_capacity is not None:
        raise SpecError(
            "conflicting_input", "capacities", "Supply one fixed cap or a list of caps."
        )
    caps = portfolio.parse_capacities(spec.get("capacities", [model.innovation_capacity]))
    upper = im._unit(spec.get("upper", 0.9), "upper")
    steps = spec.get("steps", 36)
    if upper <= 0:
        raise SpecError("invalid_rate", "upper", "Choose a positive tax ceiling below 1.")
    if type(steps) is not int or not 2 <= steps <= MAX_STEPS:
        raise SpecError("invalid_grid", "steps", f"Choose 2–{MAX_STEPS} intervals.")
    rates = [float(Fraction(str(upper)) * i / steps) for i in range(steps + 1)]
    if any(a >= b for a, b in pairwise(rates)):
        raise SpecError("precision_loss", "upper", "The tax grid must contain distinct rates.")
    cases = [_schedule(replace(model, innovation_capacity=cap), rates) for cap in caps]
    return {
        "upper": upper,
        "steps": steps,
        "relative_tolerance": FISCAL_TOLERANCE,
        "max_width": RATE_WIDTH,
        "scope": "observed_tax_crossings",
        "global_uniqueness_proved": False,
        "cases": cases,
        "summary": {
            "schedules": len(cases),
            "located": sum(len(c["candidates"]) for c in cases),
            "unresolved": sum(c["status"] == "undetermined" for c in cases),
            "reversals": [
                i
                for i, c in enumerate(cases)
                if c["reference"]
                and c["reference"]["delta_W"] > 1e-10
                and any(p["delta_W"] < -1e-10 for p in c["candidates"])
            ],
        },
    }
