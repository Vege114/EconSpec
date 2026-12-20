"""Finite, replayable conjecture tests with verified witnesses and local bracketing."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import pairwise
from math import isfinite

from . import capacity, data_compute, dynamic_claim
from .experiments import _Route, counterfactual
from .model import KIND, SpecError, fields, parse_model, rational

MAX_POINTS = 201
RELATIONS = ("gt", "ge", "eq", "lt", "le")
QUANTIFIERS = ("forall", "exists")


@dataclass
class Evaluation:
    left: float | Fraction
    right: float | Fraction
    branch: str
    evidence: dict

    @property
    def gap(self):
        return self.left - self.right


def _select(value, choices, path):
    if value not in choices:
        raise SpecError("unknown_option", path, f"Choose one of {', '.join(choices)}.")


def _adapter(spec, parameter, comparison):
    raw = spec["model"]
    if not isinstance(raw, dict):
        raise SpecError("expected_object", "model", "Provide a model.")
    kind, metric = raw.get("kind", KIND), comparison["metric"]
    left, right = comparison["left"], comparison["right"]

    def validate(params, regimes, metrics):
        _select(parameter, params, "domain.parameter")
        _select(metric, metrics, "comparison.metric")
        _select(left, regimes, "comparison.left")
        _select(right, regimes, "comparison.right")
        if left == right:
            raise SpecError("same_regime", "comparison.right", "Compare two different regimes.")

    if kind != KIND and "transfer" in spec:
        raise SpecError("unexpected_field", "transfer", "Only exchange uses a transfer.")
    if isinstance(kind, str) and kind in dynamic_claim.BACKENDS:
        dynamic_claim.validate_options(spec)
        return dynamic_claim.adapter(spec, parameter, comparison)
    if "observation" in comparison or "conjecture" in comparison or "enclose" in spec["domain"]:
        raise SpecError(
            "unexpected_field", "comparison", "Dynamic observations require a path model."
        )
    if kind == data_compute.KIND:
        base = data_compute.parse_spec(raw)
        validate(data_compute.PARAMETERS, data_compute.REGIMES, data_compute.QUANTITIES)

        def paper(x):
            p = replace(base, **{parameter: x})
            rows = {r: data_compute.solve(p, r) for r in (left, right)}
            checks = {r: data_compute.verify(p, r, rows[r]) for r in rows}
            return Evaluation(
                rows[left][metric],
                rows[right][metric],
                "interior",
                {"model": p.to_dict(), "solutions": rows, "checks": checks},
            )

        return paper

    if kind == capacity.KIND:
        base = capacity.parse(raw)
        validate(capacity.PARAMETERS, ("equilibrium", "reference"), capacity.QUANTITIES)
        reference = capacity.solve(base)
        if not reference["converged"]:
            raise SpecError("not_converged", "model", "Reference equilibrium failed verification.")

        def capped(x):
            current = capacity.parse(
                {"kind": kind, "parameters": {**base.to_dict()["parameters"], parameter: x}}
            )
            eq = capacity.solve(current)
            if not eq["converged"]:
                raise SpecError("not_converged", "model", "No verified equilibrium at this value.")
            rows = {"equilibrium": eq["candidate"], "reference": reference["candidate"]}
            checks = {
                "equilibrium": capacity.verify(current, rows["equilibrium"]),
                "reference": capacity.verify(base, rows["reference"]),
            }
            return Evaluation(
                rows[left][metric],
                rows[right][metric],
                "binding" if eq["capacity_binding"] else "slack",
                {
                    "model": current.to_dict(),
                    "reference": base.to_dict(),
                    "solutions": rows,
                    "checks": checks,
                },
            )

        return capped

    if kind != KIND:
        raise SpecError("unsupported_kind", "model.kind", "Use exchange, capacity or data-compute.")
    economy = parse_model(raw)
    if "transfer" not in spec:
        raise SpecError("missing_field", "transfer", "Give a transfer between two households.")
    route = _Route.parse(economy, spec["transfer"], with_amount=True)
    original = rational(spec["transfer"]["amount"], "transfer.amount")
    if not route.is_numeraire_transfer(economy):
        raise SpecError(
            "unsupported_transfer", "transfer.good", "Transfer the numeraire in a two-good model."
        )
    good = economy.goods[1 - route.good]
    validate(("recipient_share", "donor_share", "amount"), ("after", "baseline"), (good,))

    def exchange(x):
        model = economy
        if parameter != "amount":
            i = route.recipient if parameter == "recipient_share" else route.donor
            agents = list(model.agents)
            shares = tuple(x if g == good else 1 - x for g in model.goods)
            agents[i] = replace(agents[i], shares=shares)
            model = replace(model, agents=tuple(agents))
        transfer = {**spec["transfer"], "amount": str(x if parameter == "amount" else original)}
        result = counterfactual(model, transfer)
        rows = {r: result[r] for r in (left, right)}
        return Evaluation(
            Fraction(rows[left]["prices"][good]),
            Fraction(rows[right]["prices"][good]),
            "interior",
            {
                "model": result["model"],
                "model_after": result["model_after"],
                "transfer": result["transfer"],
                "solutions": rows,
                "checks": {r: rows[r]["checks"] for r in rows},
            },
        )

    return exchange


def _render(value):
    return str(value) if isinstance(value, Fraction) else value


def _truth(gap, relation, tolerance):
    # A numerical dead band is inconclusive, including for strict inequalities.
    if not isinstance(gap, Fraction) and abs(gap) <= tolerance:
        return None
    return {"gt": gap > 0, "ge": gap >= 0, "eq": gap == 0, "lt": gap < 0, "le": gap <= 0}[relation]


def _bracket(lo, hi, a, b, evaluate, width, what, *, retain_signs=False):
    """Refine only adjacent, solved points and keep failed interiors visible."""

    def label(v):
        return v.gap > 0 if what == "sign_change" else v.branch

    label_lo = label(a)
    for _ in range(80):
        if hi - lo <= width:
            break
        mid = (lo + hi) / 2
        if not isinstance(a.gap, Fraction) and float(mid) in (float(lo), float(hi)):
            # A narrower rational interval would no longer refine the numerical
            # models. Leave this switch unresolved at the requested precision.
            break
        value = evaluate(mid)
        if value is None:
            return None
        if what == "sign_change" and value.gap == 0:
            if retain_signs:
                # A rounded zero cannot substitute for a pair of signed,
                # independently checked endpoint solutions.
                lq, rq = (lo + mid) / 2, (mid + hi) / 2
                lv, rv = evaluate(lq), evaluate(rq)
                if lv is None or rv is None or not (lv.gap < 0 < rv.gap or rv.gap < 0 < lv.gap):
                    return None
                lo, hi, a, b = lq, rq, lv, rv
                label_lo = label(a)
                continue
            lo = hi = mid
            a = b = value
            break
        if label(value) == label_lo:
            lo, a = mid, value
        else:
            hi, b = mid, value
    return {
        "kind": what,
        "lower": str(lo),
        "upper": str(hi),
        "estimate": float((lo + hi) / 2),
        "width": float(hi - lo),
        "resolved": hi - lo <= width,
        "gaps": [_render(a.gap), _render(b.gap)],
        "branches": [a.branch, b.branch],
    }


def run(spec: dict) -> dict:
    fields(spec, "claim", ("model", "domain", "comparison"), ("transfer",))
    domain = fields(spec["domain"], "domain", ("parameter", "values", "precision"), ("enclose",))
    comparison = fields(
        spec["comparison"],
        "comparison",
        ("quantifier", "left", "right", "metric", "relation"),
        ("tolerance", "observation", "conjecture"),
    )
    quantifier = comparison["quantifier"]
    _select(quantifier, QUANTIFIERS, "comparison.quantifier")
    _select(comparison["relation"], RELATIONS, "comparison.relation")
    width = rational(domain["precision"], "domain.precision")
    if width <= 0:
        raise SpecError("invalid_precision", "domain.precision", "Use a positive interval width.")
    raw = domain["values"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_POINTS:
        raise SpecError(
            "invalid_grid", "domain.values", f"Give 1–{MAX_POINTS} strictly increasing values."
        )
    grid = [rational(v, f"domain.values[{i}]") for i, v in enumerate(raw)]
    if any(a >= b for a, b in pairwise(grid)):
        raise SpecError("invalid_grid", "domain.values", "Values must strictly increase.")
    parameter = domain["parameter"]
    adapter = _adapter(spec, parameter, comparison)
    exact = spec["model"].get("kind", KIND) == KIND
    tolerance = float(
        rational(comparison.get("tolerance", 0 if exact else "1e-10"), "comparison.tolerance")
    )
    if tolerance < 0 or (exact and tolerance):
        raise SpecError(
            "invalid_tolerance",
            "comparison.tolerance",
            "Use zero for exact exchange and a nonnegative tolerance otherwise.",
        )
    unsolved = []
    points = []
    boundaries = []
    attempts = 0
    witness = None
    previous = None
    blocked = []

    def evaluate(x):
        nonlocal attempts
        if "observation" in comparison and attempts >= 512:
            raise SpecError(
                "work_limit", "domain", "Narrow the dynamic search to at most 512 evaluations."
            )
        attempts += 1
        try:
            value = adapter(x)
            if not all(check["valid"] for check in value.evidence["checks"].values()):
                raise SpecError("invalid_equilibrium", "model", "Independent check failed.")
            if not exact and not isfinite(value.gap):
                raise SpecError("numeric_range", "comparison", "Non-finite gap.")
            return value
        except SpecError as exc:
            unsolved.append({"value": str(x), "error": exc.to_dict()})
            return None

    for x in grid:
        value = evaluate(x)
        if value is None:
            points.append({"value": str(x), "status": "unsolved"})
            previous = None
            continue
        truth = _truth(value.gap, comparison["relation"], tolerance)
        point = {
            "value": str(x),
            "left": _render(value.left),
            "right": _render(value.right),
            "gap": _render(value.gap),
            "holds": truth,
            "branch": value.branch,
            "status": "verified" if truth is not None else "within_tolerance",
        }
        if "observation" in comparison:
            point["checks"] = {k: v["valid"] for k, v in value.evidence["checks"].items()}
            if "lifetime" in point["checks"]:
                audit = value.evidence["checks"]["lifetime"]
                point["max_lifetime_error"] = audit["largest_error"]
                comp = value.evidence["solutions"]["comparison"]
                point["policy_cev_vs_baseline"] = {
                    "initial_old": comp["initial_old"]["consumption_equivalent"],
                    "birth_zero": comp["cohorts"][0]["consumption_equivalent"],
                    "steady": comp["steady"]["consumption_equivalent"],
                }
        points.append(point)
        if witness is None and truth is not None and truth == (quantifier == "exists"):
            witness = {**deepcopy(point), **value.evidence}
        if previous is not None:
            start, old = previous
            changes = []
            if (old.gap < 0 < value.gap) or (value.gap < 0 < old.gap):
                changes.append("sign_change")
            if old.branch != value.branch:
                changes.append("branch_switch")
            for what in changes:
                found = _bracket(
                    start,
                    x,
                    old,
                    value,
                    evaluate,
                    width,
                    what,
                    retain_signs="observation" in comparison,
                )
                if found is None or not found["resolved"]:
                    blocked.append({"lower": str(start), "upper": str(x), "kind": what})
                else:
                    boundaries.append(found)
        previous = x, value
    unresolved = sum(p.get("holds") is None for p in points)
    if witness:
        status = "counterexample" if quantifier == "forall" else "witness"
    elif unresolved or blocked:
        status = "undetermined"
    else:
        status = "no_counterexample_in_grid" if quantifier == "forall" else "no_witness_in_grid"
    result = {
        "status": status,
        "scope": "finite_grid",
        "parameter": parameter,
        "range": [str(grid[0]), str(grid[-1])],
        "precision": str(width),
        "tolerance": tolerance,
        "quantifier": quantifier,
        "relation": comparison["relation"],
        "metric": comparison["metric"],
        "left": comparison["left"],
        "right": comparison["right"],
        "attempts": attempts,
        "points": points,
        "witness": witness,
        "boundaries": boundaries,
        "zero_samples": [p["value"] for p in points if p.get("gap") in ("0", 0)],
        "unsolved": unsolved,
        "unresolved_intervals": blocked,
    }
    if "observation" in comparison:
        dynamic_claim.finish(result, spec, grid, evaluate)
        result["attempts"] = attempts
    return result
