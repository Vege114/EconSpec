"""Numerical subsidy choice with a hard budget and finite parameter scenarios."""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from functools import cache
from itertools import pairwise
from math import isfinite, sqrt

from . import data_compute as dc
from . import policy, research
from .model import NUMBER_PATTERN, SpecError, fields

MAX_STEPS = 80
MAX_PERTURBATIONS = 5
MAX_EVALUATIONS = 512  # Distinct rates per objective, including the original grid.
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}


def _object(properties: dict, required: tuple | None = None) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties if required is None else required),
        "additionalProperties": False,
    }


_PARAMETERS = _object(dict.fromkeys(dc.PARAMETERS, _NUMBER), ())
SCHEMA = _object(
    {
        "model": _object(
            {
                "kind": {"const": policy.KIND},
                "base": _object({"kind": {"const": dc.KIND}, "parameters": _PARAMETERS}),
                "rate": _NUMBER,
                "assumptions": _object(
                    {
                        k: {"enum": list(research.SHARING)} if k == "sharing" else {"const": v}
                        for k, v in research.ASSUMPTIONS.items()
                    }
                ),
            }
        ),
        "budget": {**_NUMBER, "description": "Maximum subsidy in consumption units per scenario."},
        "domain": _object(
            {
                "lower": _NUMBER,
                "upper": _NUMBER,
                "steps": {"type": "integer", "minimum": 2, "maximum": MAX_STEPS, "default": 20},
                "precision": {**_NUMBER, "default": 1e-7},
            },
            ("lower", "upper"),
        ),
        "perturbations": {
            "type": "array",
            "items": {**_PARAMETERS, "minProperties": 1},
            "maxItems": MAX_PERTURBATIONS,
            "uniqueItems": True,
            "description": "Each item overrides parameters of the original calibration.",
        },
        "require_sharing": {"type": "boolean", "default": False},
    },
    ("model", "budget", "domain"),
)


def _domain(raw: dict) -> dict:
    fields(raw, "domain", ("lower", "upper"), ("steps", "precision"))
    lower = dc.number(raw["lower"], "domain.lower")
    upper = dc.number(raw["upper"], "domain.upper")
    steps = raw.get("steps", 20)
    precision = dc.number(raw.get("precision", 1e-7), "domain.precision")
    if not 0 <= lower < upper < 1:
        raise SpecError("invalid_domain", "domain", "Require 0 ≤ lower < upper < 1.")
    if type(steps) is not int or not 2 <= steps <= MAX_STEPS:
        raise SpecError("invalid_grid", "domain.steps", f"Use 2–{MAX_STEPS} intervals.")
    if not 1e-12 <= precision <= 0.01:
        raise SpecError("invalid_precision", "domain.precision", "Use 1e-12 to 0.01.")
    return {"lower": lower, "upper": upper, "steps": steps, "precision": precision}


def _calibrations(base: dc.Parameters, overrides: list) -> list[dc.Parameters]:
    if not isinstance(overrides, list) or len(overrides) > MAX_PERTURBATIONS:
        raise SpecError(
            "invalid_scenarios", "perturbations", f"Supply at most {MAX_PERTURBATIONS} variants."
        )
    cases = [base]
    for i, change in enumerate(overrides):
        path = f"perturbations[{i}]"
        fields(change, path, (), dc.PARAMETERS)
        if not change:
            raise SpecError("empty_scenario", path, "Override at least one parameter.")
        try:
            other = replace(base, **change)
        except SpecError as exc:
            where = exc.path.replace("model.parameters", path)
            raise SpecError(exc.code, where, exc.message) from exc
        if other in cases:
            raise SpecError("duplicate_scenario", path, "Each calibration must be distinct.")
        cases.append(other)
    return cases


def _control(index: int, p: dc.Parameters) -> dict:
    """Use the same zero-rate solver for differences, check against the original market."""
    info = {"index": index, "model": p.to_dict()}
    try:
        zero = policy.solve(p, 0)
        market = {key: zero[key] for key in (*dc.QUANTITIES, *dc.PRICES)}
        checks = dc.verify(p, "market", market)
        if not checks["valid"] or zero["tax"] or zero["subsidy"]:
            raise SpecError("zero_policy_mismatch", "model", "The zero-rate market failed.")
        planner = dc.solve(p, "planner")
    except SpecError as exc:
        return {**info, "status": "undetermined", "error": exc.to_dict()}
    return {
        **info,
        "status": "verified",
        "baseline": zero,
        "market_checks": checks,
        "planner": planner,
    }


@dataclass(frozen=True)
class _Study:
    assumptions: dict
    budget: float
    require_sharing: bool
    parameters: list[dc.Parameters]
    controls: list[dict]

    def case(self, index: int, rate: float, *, full: bool = False) -> dict:
        control = self.controls[index]
        if control["status"] != "verified":
            return {"index": index, "status": "undetermined", "error": control["error"]}
        p, zero = self.parameters[index], control["baseline"]
        try:
            row = policy.solve(p, rate) if rate else zero
            if rate and not row["subsidy"]:
                raise SpecError("numeric_range", "subsidy", "The positive subsidy underflowed.")
            delta = row["W"] - zero["W"]
            if self.assumptions["sharing"] == "higher_quantity":
                gain = row["d"] - zero["d"]
            else:
                target = control["planner"]["d"]
                gain = abs(zero["d"] - target) - abs(row["d"] - target)
            if not isfinite(delta) or not isfinite(gain):
                raise SpecError(
                    "numeric_range", "model", "Cannot compute the welfare or data change."
                )
            # Never loosen the budget by the rate precision or a welfare tolerance.
            slack = self.budget - row["subsidy"]
            feasible = slack >= 0 and (not self.require_sharing or gain >= 0)
            point = {
                "index": index,
                "status": "feasible" if feasible else "infeasible",
                "delta_W": delta,
                "sharing_gain": gain,
                "subsidy": row["subsidy"],
                "budget_slack": slack,
                "residual": row["residual"],
            }
            if full:
                checks = policy.verify(p, rate, row)
                if not checks["valid"]:
                    raise SpecError("invalid_candidate", "candidate", "Policy verification failed.")
                point.update(
                    model=research.model_file(p, rate, self.assumptions),
                    candidate=row,
                    checks=checks,
                )
            return point
        except SpecError as exc:
            return {"index": index, "status": "undetermined", "error": exc.to_dict()}


def _summary(rate: float, cases: list) -> dict:
    missing = [case["index"] for case in cases if case["status"] == "undetermined"]
    if missing:
        # An unavailable shock must never disappear from the worst case.
        return {
            "rate": rate,
            "status": "undetermined",
            "unsolved": missing,
            "objective": None,
            "worst_scenario": None,
            "max_subsidy": None,
            "budget_slack": None,
            "min_sharing_gain": None,
        }
    worst = min(cases, key=lambda x: x["delta_W"])
    feasible = all(case["status"] == "feasible" for case in cases)
    return {
        "rate": rate,
        "status": "feasible" if feasible else "infeasible",
        "objective": worst["delta_W"],
        "worst_scenario": worst["index"],
        "max_subsidy": max(x["subsidy"] for x in cases),
        "budget_slack": min(x["budget_slack"] for x in cases),
        "min_sharing_gain": min(x["sharing_gain"] for x in cases),
    }


def _best(points) -> dict | None:
    return max(
        (p for p in points if p["status"] == "feasible"),
        key=lambda p: (p["objective"], -p["rate"]),
        default=None,
    )


class _Limit(Exception):
    """The remaining intervals cannot be investigated within this search."""


class _Search:
    """One objective retains its own evidence, independent of the other search."""

    def __init__(self, name, evaluate, domain, grid, reference):
        self.name = name
        self.evaluate = evaluate
        self.precision = domain["precision"]
        self.known = {p["rate"]: p[name] for p in grid}
        self.grid_best = _best(self.known.values())
        self.origins = dict.fromkeys(self.known, "grid")
        if reference["in_domain"]:
            self.known[reference["rate"]] = reference[name]
            self.origins.setdefault(reference["rate"], "reference")
        self.refinements = []
        self.gaps = []

    def sample(self, rate, origin):
        if rate not in self.known:
            if len(self.known) >= MAX_EVALUATIONS:
                raise _Limit
            self.known[rate] = self.evaluate(rate)[self.name]
            self.origins[rate] = origin
        return self.known[rate]

    def intervals(self):
        for lo, hi in pairwise(sorted(self.known)):
            if all(self.known[r]["status"] != "undetermined" for r in (lo, hi)):
                yield lo, hi

    def boundary(self, key, lo, hi):
        """Keep the affordable side of a budget crossing, never an untested midpoint."""
        left_ok = self.known[lo][key] >= 0
        if left_ok == (self.known[hi][key] >= 0):
            return
        kind = "budget" if key == "budget_slack" else "sharing"
        while hi - lo > self.precision:
            mid = (lo + hi) / 2
            point = self.sample(mid, kind)
            if point["status"] == "undetermined":
                return
            if left_ok == (point[key] >= 0):
                lo = mid
            else:
                hi = mid
        self.refinements.append(
            {
                "kind": kind,
                "lower": lo,
                "upper": hi,
                "width": hi - lo,
                "lower_margin": self.known[lo][key],
                "upper_margin": self.known[hi][key],
            }
        )

    def peak(self, lo, hi):
        """Golden-section probes only inside an observed feasible neighborhood."""
        fraction = (3 - sqrt(5)) / 2
        x, y = lo + fraction * (hi - lo), hi - fraction * (hi - lo)
        while hi - lo > self.precision:
            a, b = self.sample(x, "welfare"), self.sample(y, "welfare")
            if "undetermined" in (a["status"], b["status"]):
                return
            if "infeasible" in (a["status"], b["status"]):
                self.gaps.append({"lower": lo, "upper": hi, "reason": "constraint_inside_window"})
                return
            if a["objective"] >= b["objective"]:
                hi, y = y, x
                x = lo + fraction * (hi - lo)
            else:
                lo, x = x, y
                y = hi - fraction * (hi - lo)
        self.refinements.append({"kind": "welfare", "lower": lo, "upper": hi, "width": hi - lo})

    def refine(self, require_sharing):
        # Midpoints can reveal a peak between two equal endpoints. The original
        # grid optimum is frozen first, and all subsequent evaluations are separate.
        for lo, hi in self.intervals():
            if hi - lo > self.precision:
                self.sample((lo + hi) / 2, "midpoint")
        constraints = ("budget_slack", "min_sharing_gain") if require_sharing else ("budget_slack",)
        for key in constraints:
            for lo, hi in self.intervals():
                self.boundary(key, lo, hi)

        # Include one-sided peaks: the best grid point can be an endpoint
        # even when the welfare peak is just inside the feasible interval.
        ordered = [self.known[r] for r in sorted(self.known)]
        for i, point in enumerate(ordered):
            if point["status"] != "feasible":
                continue
            left = ordered[i - 1] if i else point
            right = ordered[i + 1] if i + 1 < len(ordered) else point
            if left["status"] != "feasible":
                left = point
            if right["status"] != "feasible":
                right = point
            if left is not point and left["objective"] >= point["objective"]:
                continue
            if right["objective"] > point["objective"]:
                continue
            if right["rate"] - left["rate"] > self.precision:
                self.peak(left["rate"], right["rate"])

    def result(self, study: _Study) -> dict:
        try:
            self.refine(study.require_sharing)
        except _Limit:
            self.gaps.append(
                {"lower": min(self.known), "upper": max(self.known), "reason": "evaluation_limit"}
            )
        for lo, hi in pairwise(sorted(self.known)):
            missing = {index for r in (lo, hi) for index in self.known[r].get("unsolved", ())}
            if missing:
                self.gaps.append(
                    {"lower": lo, "upper": hi, "reason": "unsolved", "scenarios": sorted(missing)}
                )
        candidate = _best(self.known.values())
        if candidate:
            count = 1 if self.name == "nominal" else len(study.parameters)
            cases = [study.case(i, candidate["rate"], full=True) for i in range(count)]
            if _summary(candidate["rate"], cases) != candidate:
                raise SpecError(
                    "invalid_candidate", self.name, "Cannot reproduce the selected rate."
                )
            candidate = {**candidate, "source": self.origins[candidate["rate"]], "cases": cases}
        unsolved = [
            {
                "rate": r,
                "scenario": i,
                "error": self.evaluate(r)["cases"][i]["error"],
            }
            for r in sorted(self.known)
            for i in self.known[r].get("unsolved", ())
        ]
        return {
            "status": "undetermined"
            if self.gaps
            else "candidate"
            if candidate
            else "no_feasible_sample",
            "scope": "numerical_search",
            "grid_best": self.grid_best,
            "candidate": candidate,
            "evaluations": len(self.known),
            "refinements": self.refinements,
            "unsolved": unsolved,
            "unresolved_intervals": self.gaps,
        }


def run(spec: dict) -> dict:
    """Compare a nominal recommendation to a maximum worst-case welfare gain."""
    fields(spec, "choice", tuple(SCHEMA["required"]), ("perturbations", "require_sharing"))
    model = research.solve_model(spec["model"], "validate_model")["model"]
    budget = dc.number(spec["budget"], "budget")
    if budget < 0:
        raise SpecError("invalid_budget", "budget", "Use a nonnegative consumption amount.")
    sharing = spec.get("require_sharing", False)
    if type(sharing) is not bool:
        raise SpecError("invalid_option", "require_sharing", "Use true or false.")
    domain = _domain(spec["domain"])
    lower, upper, steps = domain["lower"], domain["upper"], domain["steps"]
    # Avoid moving a decimal grid point across a binding budget by one ulp
    # because the span was multiplied and divided before adding the endpoint.
    start = Fraction(str(lower))
    step = (Fraction(str(upper)) - start) / steps
    rates = [float(start + step * i) for i in range(steps + 1)]
    if any(a >= b for a, b in pairwise(rates)):
        raise SpecError("precision_loss", "domain", "The grid requires distinct binary64 rates.")
    params = _calibrations(dc.parse_spec(model["base"]), spec.get("perturbations", []))
    controls = [_control(i, p) for i, p in enumerate(params)]
    study = _Study(model["assumptions"], budget, sharing, params, controls)

    @cache
    def evaluate(rate: float) -> dict:
        cases = [study.case(i, rate) for i in range(len(params))]
        return {
            "rate": rate,
            "nominal": _summary(rate, cases[:1]),
            "robust": _summary(rate, cases),
            "cases": cases,
        }

    grid = [evaluate(rate) for rate in rates]
    ref = model["rate"]
    reference = {**evaluate(ref), "in_domain": lower <= ref <= upper}
    outcomes = {}
    comparison = {}
    for name in ("nominal", "robust"):
        outcome = _Search(name, evaluate, domain, grid, reference).result(study)
        outcomes[name] = outcome
        chosen = outcome["candidate"]
        comparison[name] = evaluate(chosen["rate"]) if chosen else None
    return {
        "budget": budget,
        "domain": domain,
        "assumptions": study.assumptions,
        "require_sharing": sharing,
        "scenarios": controls,
        "grid": grid,
        "reference": reference,
        "comparison": comparison,
        "method": {
            "objective": "W(rate) - W(0) within each calibration",
            "robust": "Maximize the minimum gain including the nominal case, subject to every constraint.",
            "tie_break": "lower_rate",
            "refinement": "Midpoints, bisection of observed constraint crossings, local golden-section search.",
            "max_evaluations_per_search": MAX_EVALUATIONS,
            "global_optimum_proved": False,
        },
        **outcomes,
    }
