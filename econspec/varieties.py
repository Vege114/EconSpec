"""Symmetric CES varieties with free entry, a rebated fee and real compliance labor.

The benchmark specializes Dixit & Stiglitz (1977), section I, to a fixed
industry expenditure share. Fees and compliance costs are counterfactuals.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from decimal import Decimal, localcontext
from fractions import Fraction
from sys import float_info

from .model import NUMBER_PATTERN, SpecError, fields, rational

KIND = "varieties.dixit_stiglitz"
TOLERANCE = 1e-10
REQUIRED = ("labor", "share", "sigma", "fixed_labor", "marginal_labor")
POLICY = ("entry_fee", "compliance_labor")
PARAMETERS = (*REQUIRED, *POLICY)
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_ARTICLE = "Dixit & Stiglitz (1977), American Economic Review 67(3), 297–308"
_LABOR = "EconSpec labor technology and numeraire"
_FEES = "EconSpec fee, compliance and ownership assumptions"
_UPPER = "Dixit & Stiglitz (1977), (2)–(5), with a Cobb–Douglas upper tier"
_CES = "Dixit & Stiglitz (1977), (4), (7), (10)–(11)"
_FIRM = "Dixit & Stiglitz (1977), (9), (15)"
_ENTRY = "Dixit & Stiglitz (1977), (16), (18), with the added entry costs"
_PLANNER = "Dixit & Stiglitz (1977), (23)–(27), with real compliance labor"

# verify() evaluates a residual for each equation, including redundant checks.
_CLOSURE = {
    "normalization": ("wage = 1", _LABOR),
    "pricing": ("(sigma-1)*(price-wage*marginal_labor) = wage*marginal_labor", _FIRM),
    "markup": ("markup*wage*marginal_labor = price", _FIRM),
    "labor": (
        "labor_per_firm = fixed_labor + compliance_labor + marginal_labor*output_per_firm",
        _LABOR,
    ),
    "revenue": ("revenue_per_firm = price*output_per_firm", _ENTRY),
    "profit": ("revenue_per_firm = profit_per_firm + wage*labor_per_firm + entry_fee", _FEES),
    "free_entry": ("profit_per_firm = 0", _ENTRY),
    "ownership": ("total_profit = varieties*profit_per_firm", _FEES),
    "industry": ("industry_labor = varieties*labor_per_firm", _LABOR),
    "compliance": ("compliance_total = varieties*compliance_labor", _FEES),
    "license": ("fee_revenue = varieties*entry_fee", _FEES),
    "government": ("rebate = fee_revenue", _FEES),
    "income": ("income = wage*labor + total_profit + rebate", _FEES),
    "share": ("spending = share*income", _UPPER),
    "outside_consumption": ("outside = (1-share)*income", _UPPER),
    "goods_market": ("spending = varieties*price*output_per_firm", _CES),
    "index": ("price_index = price*varieties^(-1/(sigma-1))", _CES),
    "aggregate": ("ces_quantity = output_per_firm*varieties^(sigma/(sigma-1))", _CES),
    "preferences": ("utility = outside^(1-share)*ces_quantity^share", _UPPER),
    "welfare": ("W = log(utility)", _UPPER),
}
_REDUNDANT = {
    "resources": ("outside + industry_labor = labor", _LABOR),
    "budget": ("outside + spending = income", _UPPER),
    "ces_spending": ("price_index*ces_quantity = spending", _CES),
    "ces_demand": ("output_per_firm = ces_quantity*(price_index/price)^sigma", _CES),
}
_COMMON = (
    "varieties",
    "output_per_firm",
    "industry_labor",
    "outside",
    "ces_quantity",
    "utility",
    "W",
)
_POSITIVE = (
    *_COMMON[:-1],
    "wage",
    "price",
    "markup",
    "labor_per_firm",
    "revenue_per_firm",
    "income",
    "spending",
    "price_index",
)
CANDIDATE_FIELDS = (
    *_POSITIVE,
    "W",
    "profit_per_firm",
    "total_profit",
    "compliance_total",
    "fee_revenue",
    "rebate",
)


def _object(properties, required):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "parameters": _object(dict.fromkeys(PARAMETERS, _NUMBER), REQUIRED),
    },
    ("kind", "parameters"),
)
CANDIDATE_SCHEMA = _object(dict.fromkeys(CANDIDATE_FIELDS, _NUMBER), CANDIDATE_FIELDS)


@dataclass(frozen=True, slots=True)
class Economy:
    labor: Fraction
    share: Fraction
    sigma: Fraction
    fixed_labor: Fraction
    marginal_labor: Fraction
    entry_fee: Fraction = Fraction(0)
    compliance_labor: Fraction = Fraction(0)

    def __post_init__(self):
        for key in PARAMETERS:
            path = f"model.parameters.{key}"
            q = rational(getattr(self, key), path, digits=120)
            if key == "share":
                valid, note = 0 < q < 1, "strictly between zero and one"
            elif key == "sigma":
                valid, note = q > 1, "strictly above one"
            elif key in POLICY:
                valid, note = q >= 0, "nonnegative"
            else:
                valid, note = q > 0, "strictly positive"
            if not valid:
                raise SpecError("invalid_parameter", path, f"Use a value {note}.")
            object.__setattr__(self, key, q)

    def to_dict(self):
        return {"kind": KIND, "parameters": {k: str(getattr(self, k)) for k in PARAMETERS}}


def parse(spec: dict) -> Economy:
    fields(spec, "model", ("kind", "parameters"))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    return Economy(**fields(spec["parameters"], "model.parameters", REQUIRED, POLICY))


def compile_problem(m: Economy) -> dict:
    """Expand the household, firms, fiscal account and market conditions with provenance."""
    equations = []
    for key, (text, source) in {**_CLOSURE, **_REDUNDANT}.items():
        words = set(re.findall(r"[A-Za-z_]+", text))
        equations.append(
            {
                "id": key,
                "expression": text,
                "source": source,
                "variables": [k for k in CANDIDATE_FIELDS if k in words],
                "parameters": [k for k in PARAMETERS if k in words],
                "used_for_closure": key in _CLOSURE,
            }
        )
    return {
        "model": m.to_dict(),
        "numeraire": "outside",
        "reference": {"article": _ARTICLE, "url": "https://www.jstor.org/stable/1831401"},
        "assumptions": [
            "One household supplies all labor and owns all firms. Outside output equals its labor.",
            "The household spends a fixed share on an unnormalized CES composite.",
            "Each firm produces one variety and takes aggregate expenditure and the index as given.",
            "Active variety mass is continuous. No integer rounding or finite-firm strategic response.",
            "Entry fees are rebated lump sum. Compliance and fixed costs absorb real labor.",
        ],
        "parameters": m.to_dict()["parameters"],
        "variables": {
            **dict.fromkeys(_POSITIVE, "positive"),
            **dict.fromkeys(("W", "profit_per_firm", "total_profit"), "real"),
            **dict.fromkeys(("compliance_total", "fee_revenue", "rebate"), "nonnegative"),
        },
        "equations": equations,
        "reduced_system": [
            "A = fixed_labor + compliance_labor + entry_fee",
            "price = sigma*marginal_labor/(sigma-1)",
            "output_per_firm = (sigma-1)*A/marginal_labor",
            "varieties = share*labor/(sigma*A - share*entry_fee)",
        ],
        "planner": {
            "source": _PLANNER,
            "objective": "(1-share)*log(outside) + share*log(Q) + share*log(varieties)/(sigma-1)",
            "aggregate_output": "Q = varieties*output_per_firm",
            "resources": "outside + (fixed_labor+compliance_labor)*varieties + marginal_labor*Q = labor",
            "domain": "outside, Q and varieties strictly positive",
            "first_order_conditions": {
                "planner_output": "share*outside = (1-share)*marginal_labor*Q",
                "planner_entry": (
                    "share*outside = (1-share)*(sigma-1)*(fixed_labor+compliance_labor)*varieties"
                ),
            },
        },
        "comparators": {
            "baseline": "Remove entry_fee and compliance_labor.",
            "labor_barrier": "Replace the full fee by compliance labor at wage one.",
            "planner": "Retain physical compliance labor and ignore monetary transfers.",
        },
    }


def _range_error():
    return SpecError(
        "numeric_range", "model.parameters", "Cannot resolve these scales or elasticity."
    )


def _finite(value):
    result = float(value)
    if not math.isfinite(result) or (value and abs(result) < float_info.min):
        raise _range_error()
    return result


def _decimal(q: Fraction):
    return Decimal(q.numerator) / Decimal(q.denominator)


def _allocation(m: Economy, *, planner=False):
    """Exact scale, price and income followed by CES aggregation in log coordinates."""
    s, sigma, c = m.share, m.sigma, m.marginal_labor
    fixed = m.fixed_labor + m.compliance_labor
    fee = 0 if planner else m.entry_fee
    output = (sigma - 1) * (fixed + fee) / c
    if planner:
        n = s * m.labor / ((sigma - 1 + s) * fixed)
    else:
        n = s * m.labor / (sigma * (fixed + fee) - s * fee)
    labor = fixed + c * output
    outside = m.labor - n * labor
    with localcontext(prec=60):
        bonus = _decimal(n).ln() / _decimal(sigma - 1)
        log_y = _decimal(n * output).ln() + bonus
        W = _decimal(1 - s) * _decimal(outside).ln() + _decimal(s) * log_y
        row = {
            "varieties": n,
            "output_per_firm": output,
            "industry_labor": n * labor,
            "outside": outside,
            "ces_quantity": log_y.exp(),
            "utility": W.exp(),
            "W": W,
        }
        if not planner:
            markup = sigma / (sigma - 1)
            price = c * markup
            income = m.labor + n * fee
            row.update(
                wage=1,
                price=price,
                markup=markup,
                labor_per_firm=labor,
                revenue_per_firm=price * output,
                profit_per_firm=0,
                total_profit=0,
                compliance_total=n * m.compliance_labor,
                fee_revenue=n * fee,
                rebate=n * fee,
                income=income,
                spending=s * income,
                price_index=(_decimal(price).ln() - bonus).exp(),
            )
    if any(row[k] <= 0 for k in row if k in _POSITIVE):
        raise _range_error()
    return {k: _finite(v) for k, v in row.items()}


def _audit(m, candidate, *, planner):
    keys = _COMMON if planner else CANDIDATE_FIELDS
    fields(candidate, "candidate", keys)
    z = {k: rational(candidate[k], f"candidate.{k}", digits=400) for k in keys}
    for k in keys:
        if k in _POSITIVE and z[k] <= 0:
            raise SpecError("invalid_candidate", f"candidate.{k}", "Expected a positive level.")
    s, sigma, c = m.share, m.sigma, m.marginal_labor
    n, x, outside = z["varieties"], z["output_per_firm"], z["outside"]
    fixed = m.fixed_labor + m.compliance_labor
    errors = {}

    def check(key, left, right):
        scale = max(abs(left), abs(right))
        errors[key] = float((left - right) / scale) if scale else 0.0

    # Use the primal CES definition and the household's utility separately
    # from the dual index and the expenditure identity.
    with localcontext(prec=60):

        def log(key):
            return _decimal(z[key]).ln()

        log_y = log("ces_quantity")
        log_n = log("varieties")
        errors["aggregate"] = float(
            log_y - log("output_per_firm") - _decimal(sigma / (sigma - 1)) * log_n
        )
        errors["preferences"] = float(
            log("utility") - _decimal(1 - s) * log("outside") - _decimal(s) * log_y
        )
        errors["welfare"] = float(_decimal(z["W"]) - log("utility"))
        if not planner:
            relative = log("price_index") - log("price")
            errors["index"] = float(relative + log_n / _decimal(sigma - 1))
            errors["ces_demand"] = float(
                log("output_per_firm") - log_y - _decimal(sigma) * relative
            )

    check("resources", outside + z["industry_labor"], m.labor)
    if planner:
        # Partial derivatives of log utility in aggregate output Q = n*x
        # and n, holding the other coordinate fixed.
        check("industry", z["industry_labor"], n * (fixed + c * x))
        check("planner_output", s * outside, (1 - s) * c * n * x)
        check("planner_entry", s * outside, (sigma - 1) * (1 - s) * fixed * n)
    else:
        w, p, pi = z["wage"], z["price"], z["profit_per_firm"]
        check("normalization", w, 1)
        check("pricing", (sigma - 1) * (p - w * c), w * c)
        check("markup", z["markup"] * w * c, p)
        check("labor", z["labor_per_firm"], fixed + c * x)
        check("revenue", z["revenue_per_firm"], p * x)
        check("profit", z["revenue_per_firm"], pi + w * z["labor_per_firm"] + m.entry_fee)
        check("free_entry", pi, 0)
        check("ownership", z["total_profit"], n * pi)
        check("industry", z["industry_labor"], n * z["labor_per_firm"])
        check("compliance", z["compliance_total"], n * m.compliance_labor)
        check("license", z["fee_revenue"], n * m.entry_fee)
        check("government", z["rebate"], z["fee_revenue"])
        check("income", z["income"], w * m.labor + z["total_profit"] + z["rebate"])
        check("share", z["spending"], s * z["income"])
        check("outside_consumption", outside, (1 - s) * z["income"])
        check("goods_market", z["spending"], n * p * x)
        check("budget", z["spending"] + outside, z["income"])
        check("ces_spending", z["price_index"] * z["ces_quantity"], z["spending"])
    residual = max(map(abs, errors.values()))
    if not math.isfinite(residual):
        raise SpecError("numeric_range", "candidate", "Cannot evaluate this candidate.")
    return {
        "valid": residual <= TOLERANCE,
        "residual": residual,
        "tolerance": TOLERANCE,
        "residuals": errors,
    }


def verify(m: Economy, candidate: dict) -> dict:
    """Audit a market candidate against every compiled condition without solving."""
    return _audit(m, candidate, planner=False)


def verify_planner(m: Economy, candidate: dict) -> dict:
    """Test physical feasibility and the two independent social first-order conditions."""
    return _audit(m, candidate, planner=True)


def _checked(m, *, planner=False):
    row = _allocation(m, planner=planner)
    checks = verify_planner(m, row) if planner else verify(m, row)
    if not checks["valid"]:
        raise _range_error()
    return row, checks


def _change(policy, reference):
    return {
        f"delta_{k}": _finite(policy[k] - reference[k])
        for k in (
            "varieties",
            "output_per_firm",
            "outside",
            "ces_quantity",
            "price_index",
            "utility",
            "W",
        )
    }


def solve(m: Economy) -> dict:
    """Compare transfers with real resource costs, and audit each counterfactual."""
    try:
        baseline = replace(m, compliance_labor=0, entry_fee=0)
        barrier = replace(m, compliance_labor=m.compliance_labor + m.entry_fee, entry_fee=0)
        row, checks = _checked(m)
        zero, base_checks = _checked(baseline)
        real, labor_checks = _checked(barrier)
        planner, planner_checks = _checked(m, planner=True)
        if row["W"] > planner["W"] + TOLERANCE:
            raise _range_error()
        return {
            "status": "verified",
            "converged": True,
            "candidate": row,
            "checks": checks,
            "baseline": zero,
            "labor_barrier": real,
            "planner": planner,
            "reference_checks": {
                "baseline": base_checks,
                "labor_barrier": labor_checks,
                "planner": planner_checks,
            },
            "comparison": {
                "vs_baseline": _change(row, zero),
                "vs_labor_barrier": _change(row, real),
                "planner_minus_market": {k: _finite(planner[k] - row[k]) for k in _COMMON},
            },
        }
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc
