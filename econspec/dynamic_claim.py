"""Time-indexed comparisons. Search and grid semantics live in propositions."""

from __future__ import annotations

from copy import deepcopy
from fractions import Fraction

from . import knowledge_growth, olg, ramsey
from .controls import lifetime
from .model import SpecError
from .static_model import portable

BACKENDS = {m.KIND: m for m in (olg, ramsey, knowledge_growth)}
OBSERVATION = {
    "oneOf": [
        {"enum": ["initial_old", "steady", "lifetime"]},
        *[
            {
                "type": "object",
                "properties": {field: {"type": "integer", "minimum": 0}},
                "required": [field],
                "additionalProperties": False,
            }
            for field in ("birth", "period")
        ],
    ]
}
_BIRTH = (
    "consumption_equivalent",
    "delta_W",
    "W",
    "young_consumption",
    "retirement_consumption",
    "saving",
)
_PERIOD = (
    "capital",
    "next_capital",
    "young_consumption",
    "old_consumption",
    "saving",
    "wage",
    "gross_return",
    "benefit",
    "contribution",
    "output",
    "gross_investment",
    "net_investment",
)
_KNOWLEDGE = (
    "knowledge",
    "next_knowledge",
    "output",
    "consumption",
    "innovation_compute",
    "new_knowledge",
    "asset_price",
    "wage",
    "rental",
    "compute_payment",
    "subsidy",
    "tax",
    "government_balance",
    "gross_return",
    "knowledge_factor",
    "consumption_factor",
    "utility",
    "continuation",
)
_RAMSEY = (
    "capital",
    "consumption",
    "output",
    "investment",
    "saving_rate",
    "wage",
    "rental",
    "gross_return",
)


def _target(model, comparison):
    m = BACKENDS[model["kind"]].parse(model)

    def invalid():
        return SpecError(
            "invalid_observation",
            "comparison.observation",
            "Select an available birth, period, initial_old, lifetime or steady statistic for this model.",
        )

    obs = comparison.get("observation")
    periods = m.periods
    t = None
    if isinstance(obs, dict) and len(obs) == 1:
        key, t = next(iter(obs.items()))
        if type(t) is not int or not 0 <= t < periods:
            raise invalid()
    elif isinstance(obs, str):
        key = obs
    else:
        raise invalid()
    if (key in ("period", "birth")) != (t is not None):
        raise invalid()
    if model["kind"] == olg.KIND:
        metrics = {
            "initial_old": ("consumption_equivalent", "delta_W", "old_consumption"),
            "birth": _BIRTH,
            "period": _PERIOD,
            "steady": _BIRTH + _PERIOD,
        }
    elif model["kind"] == ramsey.KIND:
        metrics = {
            "period": _RAMSEY,
            "lifetime": ("W",),
            "steady": ("capital", "consumption", "gross_return", "saving_rate", "output"),
        }
    else:
        metrics = {
            "period": _KNOWLEDGE,
            "steady": (
                "long_run_growth",
                "growth_factor",
                "consumption_ratio",
                "investment_share",
                "asset_price",
            ),
            "lifetime": ("W",),
        }
    if key not in metrics or comparison["metric"] not in metrics[key]:
        raise invalid()
    return m, key, t, periods


def adapter(spec, parameter, comparison):
    from .propositions import Evaluation

    model = spec["model"]
    kind = model["kind"]
    backend = BACKENDS[kind]
    _, key, t, periods = _target(model, comparison)
    metric = comparison["metric"]
    left, right = comparison["left"], comparison["right"]
    if not ((left, right) == ("policy", "baseline") or (left, right) == ("baseline", "policy")):
        raise SpecError("invalid_regimes", "comparison.left", "Compare policy and baseline.")
    if not isinstance(parameter, str) or (
        parameter not in model["parameters"]
        and not (kind == olg.KIND and parameter == "baseline_tax")
    ):
        raise SpecError(
            "unknown_parameter", "domain.parameter", "Select a declared primitive parameter."
        )
    if len(spec["domain"]["values"]) * periods > 4800:
        raise SpecError("work_limit", "domain.values", "Use at most 4800 grid point-period pairs.")
    reverse = left == "baseline"

    def evaluate(value):
        raw = deepcopy(model)
        raw["parameters"][parameter] = str(value)
        m = backend.parse(raw)
        outcome = backend.solve(m)
        if not outcome["checks"]["valid"]:
            raise SpecError("invalid_equilibrium", "model", "Candidate failed its audit.")
        c = outcome["candidate"]
        if kind == olg.KIND:
            audit = lifetime.audit(raw, c)
            checks = {"equilibrium": outcome["checks"], "lifetime": audit}
            diff = c["comparison"]
            if metric in ("consumption_equivalent", "delta_W"):
                # CEV is measured relative to the reference path. Reversing the
                # comparison changes the denominator too.
                row = diff["cohorts"][t] if key == "birth" else diff[key]
                gap = row[metric]
                if reverse:
                    if metric == "consumption_equivalent":
                        if gap <= -1:
                            raise SpecError(
                                "precision_loss",
                                "comparison",
                                "Cannot reverse a rounded zero factor.",
                            )
                        gap = -gap / (1 + gap)
                    else:
                        gap = -gap
                lhs, rhs = gap, 0.0
            else:

                def level(side):
                    return c[side]["steady" if key == "steady" else "path"]

                lhs, rhs = [
                    level(side)[metric] if key == "steady" else level(side)[t or 0][metric]
                    for side in (left, right)
                ]
            evidence = {"model": m.to_dict(), "solutions": c, "checks": checks}
        else:
            b = outcome.get("baseline")
            check = (
                outcome.get("baseline_checks")
                if kind == ramsey.KIND
                else outcome.get("reference_checks", {}).get("baseline")
            )
            if not b or not check or not check["valid"]:
                raise SpecError(
                    "invalid_reference",
                    "model",
                    "The baseline has not passed its equilibrium audit.",
                )
            evidence = {
                "model": m.to_dict(),
                "solutions": {"policy": c, "baseline": b},
                "checks": {"policy": outcome["checks"], "baseline": check},
            }

            def read(side):
                row = evidence["solutions"][side]
                if key == "lifetime" or metric == "long_run_growth":
                    return row[metric]
                if kind == ramsey.KIND:
                    if key == "period":
                        return row[metric][t]
                    ss = outcome["steady_state"]["candidate" if side == "policy" else "baseline"]
                    if not ss.get("available"):
                        raise SpecError(
                            "missing_steady_state",
                            "model",
                            "Terminal productivity has no usable steady state.",
                        )
                    evidence.setdefault("steady", {})[side] = ss
                    return ss[metric]
                return row["tail"][metric] if key == "steady" else row["path"][t][metric]

            lhs, rhs = read(left), read(right)
        return Evaluation(lhs, rhs, key, evidence)

    return evaluate


def finish(result, spec, grid, evaluate):
    """Keep the original question, failed intervals and independently audited endpoints."""

    c = spec["comparison"]
    result["observation"] = portable(c["observation"])
    result["conjecture"] = c.get(
        "conjecture",
        f"{c['quantifier']} {result['parameter']}, {c['left']} {c['relation']} {c['right']} ({c['metric']})",
    )
    for before, after in zip(result["points"], result["points"][1:]):
        if "unsolved" in (before["status"], after["status"]):
            result["unresolved_intervals"].append(
                {"kind": "unsolved_endpoint", "lower": before["value"], "upper": after["value"]}
            )
    for b in result["boundaries"]:
        endpoints = []
        for at in ("lower", "upper"):
            x = Fraction(b[at])
            point = evaluate(x)
            if point is None:
                raise SpecError("missing_endpoint", at, "Endpoint could not be checked.")
            endpoints.append({"value": str(x), "gap": point.gap, **point.evidence})
        b["endpoints"] = endpoints
        b["unique"] = None
        b["interpretation"] = "numerical_bracket"
    accepted = [p["value"] for p in result["points"] if p.get("holds") is True]
    rejected = [p["value"] for p in result["points"] if p.get("holds") is False]
    result["revision"] = {
        "scope": "verified_grid_only",
        "holds_at": accepted,
        "fails_at": rejected,
        "statement": (
            f"{c['left']} {c['relation']} {c['right']} for {c['metric']} "
            f"at {result['parameter']} in {{{', '.join(accepted)}}} on the tested grid. "
            "No global monotonicity or unique crossing is inferred."
            if accepted
            else "No verified grid point supports this comparison."
        ),
    }
    result["evidence_levels"] = {
        "grid": result["status"],
        "continuous": "not_checked",
        "lean": "not_checked",
    }
    if spec["domain"].get("enclose", False):
        from .pension_interval import enclose

        if not 0 < grid[0] < grid[-1] < 1:
            raise SpecError(
                "invalid_interval",
                "domain.values",
                "Use two distinct interior elasticities for enclosures.",
            )
        result["enclosure"] = enclose(spec["model"], grid[0], grid[-1])
        result["evidence_levels"]["continuous"] = result["enclosure"]["status"]
    return result


def validate_options(spec):
    c = spec["comparison"]
    d = spec["domain"]
    if "conjecture" in c and (
        not isinstance(c["conjecture"], str)
        or not 1 <= len(c["conjecture"]) <= 1000
        or not c["conjecture"].strip()
    ):
        raise SpecError(
            "invalid_claim",
            "comparison.conjecture",
            "Use a nonempty text of at most 1000 characters.",
        )
    if type(d.get("enclose", False)) is not bool:
        raise SpecError("invalid_flag", "domain.enclose", "Use a Boolean.")
    if d.get("enclose") and not (
        spec["model"]["kind"] == olg.KIND
        and d["parameter"] == "alpha"
        and c.get("observation") == {"birth": 0}
        and c["metric"] == "consumption_equivalent"
        and c["left"] == "policy"
    ):
        raise SpecError(
            "unsupported_enclosure",
            "domain.enclose",
            "Continuous bounds require the birth-zero policy CEV over alpha.",
        )


def audit_saved(spec, result):
    """Verify each stored dynamic witness and boundary path at its own primitive."""
    from dataclasses import replace

    entries = []
    if result["witness"]:
        entries.append(("witness", result["witness"]))
    for i, boundary in enumerate(result["boundaries"]):
        for j, point in enumerate(boundary["endpoints"]):
            entries.append((f"boundaries[{i}].endpoints[{j}]", point))
    for path, row in entries:
        raw = deepcopy(spec["model"])
        raw["parameters"][spec["domain"]["parameter"]] = row["value"]
        backend = BACKENDS[raw["kind"]]
        m = backend.parse(raw)
        saved = row["solutions"]
        try:
            if backend is olg:
                valid = olg.verify(m, saved)["valid"] and lifetime.audit(raw, saved)["valid"]
            else:
                base = (
                    replace(m, productivity=m.baseline_productivity)
                    if backend is ramsey
                    else m.reference("baseline")
                )
                valid = (
                    backend.verify(m, saved["policy"])["valid"]
                    and backend.verify(base, saved["baseline"])["valid"]
                )
        except (SpecError, ArithmeticError, ValueError):
            valid = False
        if not valid:
            raise SpecError(
                "replay_mismatch",
                f"record.result.{path}.solutions",
                "The archived dynamic comparison fails at its own parameter value.",
            )
