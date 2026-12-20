"""Romer (1990) balanced growth, with a separate research wage experiment.

Each allocation starts on its own balanced path at the specified common stock
of designs. Capital is endogenous. These are not transition paths from common
initial financial or physical wealth.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Context, Decimal, Underflow, localcontext
from fractions import Fraction
from sys import float_info

from .model import NUMBER_PATTERN, SpecError, fields, rational

KIND = "growth.romer"
TOLERANCE = 1e-10
_CONTEXT = Context(prec=80)
_CONTEXT.traps[Underflow] = True
PARAMETERS = (
    "alpha",
    "beta",
    "human_capital",
    "labor",
    "research_productivity",
    "discount_rate",
    "risk_aversion",
    "durable_cost",
    "designs",
    "subsidy",
)
_COMMON = (
    "growth",
    "return_rate",
    "discount_gap",
    "research_human",
    "production_human",
    "new_designs",
    "quantity_per_design",
    "capital",
    "output",
    "investment",
    "consumption",
    "human_marginal_product",
    "research_slack",
)
_MARKET = (
    "labor_wage",
    "durable_price",
    "markup",
    "profit_per_design",
    "patent_value",
    "patent_purchases",
    "wealth",
    "subsidy_bill",
    "lump_sum_tax",
    "government_balance",
)
_NONNEGATIVE = {
    "growth",
    "research_human",
    "new_designs",
    "investment",
    "research_slack",
    "patent_purchases",
    "subsidy_bill",
    "lump_sum_tax",
}
_COMPARISON = (
    "delta_growth",
    "delta_research_human",
    "delta_patent_value",
    "delta_quantity_per_design",
    "planner_minus_baseline",
    "planner_minus_policy",
)
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_STATUS = {"enum": ["active", "threshold", "inactive"]}


def _object(props):
    return {
        "type": "object",
        "properties": props,
        "required": list(props),
        "additionalProperties": False,
    }


MODEL_SCHEMA = _object(
    {"kind": {"const": KIND}, "parameters": _object(dict.fromkeys(PARAMETERS, _NUMBER))}
)
_POINT = {**dict.fromkeys(_COMMON, _NUMBER), "research_status": _STATUS}
_PRIVATE = _object({**_POINT, **dict.fromkeys(_MARKET, _NUMBER), "subsidy": _NUMBER})
CANDIDATE_SCHEMA = _object(
    {
        "baseline": _PRIVATE,
        "planner": _object({**_POINT, "knowledge_shadow": _NUMBER}),
        "policy": _PRIVATE,
        "comparison": _object(dict.fromkeys(_COMPARISON, _NUMBER)),
    }
)


@dataclass(frozen=True, slots=True)
class Economy:
    alpha: Fraction
    beta: Fraction
    human_capital: Fraction
    labor: Fraction
    research_productivity: Fraction
    discount_rate: Fraction
    risk_aversion: Fraction
    durable_cost: Fraction
    designs: Fraction
    subsidy: Fraction

    def __post_init__(self):
        for key in PARAMETERS:
            path = f"model.parameters.{key}"
            value = rational(getattr(self, key), path)
            if key == "alpha":
                valid, domain = 0 < value < 1, "between zero and one"
            elif key == "beta":
                valid, domain = 0 < value < 1 - self.alpha, "strictly between 0 and 1-alpha"
            elif key == "subsidy":
                valid, domain = 0 <= value < 1, "in [0,1)"
            else:
                valid, domain = value > 0, "strictly positive"
            if not valid:
                raise SpecError("invalid_parameter", path, f"Use a value {domain}.")
            object.__setattr__(self, key, value)
        if (
            self.discount_rate
            <= (1 - self.risk_aversion) * self.research_productivity * self.human_capital
        ):
            raise SpecError(
                "nonfinite_utility",
                "model.parameters.discount_rate",
                "The planner requires discount_rate > (1-risk_aversion)*research_productivity*human_capital "
                "for finite utility and positive production employment on the balanced path.",
            )

    def to_dict(self):
        return {"kind": KIND, "parameters": {k: str(getattr(self, k)) for k in PARAMETERS}}


def parse(spec: dict) -> Economy:
    fields(spec, "model", ("kind", "parameters"))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    return Economy(**fields(spec["parameters"], "model.parameters", PARAMETERS))


_TECH = "Romer (1990), pp. S82–S83 and S89, (1'), (2), (3), (7)"
_EULER = "Romer (1990), pp. S88, S92–S93, CRRA Euler equation and finite utility"
_MONOPOLY = "Romer (1990), pp. S86–S87, (4)–(6')"
_PATENT = "Romer (1990), p. S91, (8)–(10)"
_MARKET_RATE = "Romer (1990), p. S92, (11)–(13), with the nonnegative research constraint"
_PLANNER = "Romer (1990), pp. S97 and S100, (14) and (A1)–(A4)"
_FISCAL = "EconSpec wage reimbursement and lump-sum tax, motivated by Romer (1990), p. S96"
_BUDGET = "EconSpec asset accounting using Romer (1990), pp. S87–S88"


def compile_problem(m: Economy) -> dict:
    """Publish dated stocks and flows with separate competitive and planning conditions."""
    rows = []
    all_cases = ("baseline", "planner", "policy")
    markets = ("baseline", "policy")

    def row(key, expression, variables, source, cases=all_cases, *, audit=False):
        rows.append(
            {
                "id": cases[0] + "." + key if len(cases) == 1 else key,
                "condition": key,
                "expression": expression,
                "variables": variables.split(),
                "source": source,
                "cases": list(cases),
                "used_for_closure": not audit,
            }
        )

    row("human_capital", "HY+HA = H", "production_human research_human", _TECH)
    row("research", "g = delta*HA", "growth research_human", _TECH)
    row("designs", "new_designs = g*A", "new_designs growth", _TECH)
    row("capital", "capital = eta*A*x", "capital quantity_per_design", _TECH)
    row(
        "output",
        "Y = HY^alpha * L^beta * A * x^gamma",
        "output production_human quantity_per_design",
        _TECH,
    )
    row("investment", "investment = g*capital", "investment growth capital", _TECH)
    row("resources", "consumption+investment = Y", "consumption investment output", _TECH)
    row("euler", "r = rho+sigma*g", "return_rate growth", _EULER)
    row("transversality", "discount_gap = r-g > 0", "discount_gap return_rate growth", _EULER)
    row("human_product", "wH*HY = alpha*Y", "human_marginal_product production_human output", _TECH)
    row("labor", "labor_wage*L = beta*Y", "labor_wage output", _TECH, markets)
    row("demand", "p*A*x = gamma*Y", "durable_price quantity_per_design output", _MONOPOLY, markets)
    row("markup", "gamma*markup = 1", "markup", _MONOPOLY, markets)
    row("monopoly", "p = markup*r*eta", "durable_price markup return_rate", _MONOPOLY, markets)
    row(
        "profit",
        "profit_per_design = (p-r*eta)*x",
        "profit_per_design durable_price return_rate quantity_per_design",
        _MONOPOLY,
        markets,
    )
    row(
        "valuation",
        "r*patent_value = profit_per_design",
        "return_rate patent_value profit_per_design",
        _PATENT,
        markets,
    )
    row(
        "research_payment",
        "research_slack = wH-delta*A*patent_value",
        "research_slack human_marginal_product patent_value",
        _PATENT,
        ("baseline",),
    )
    row(
        "research_payment",
        "research_slack = (1-s)*wH-delta*A*patent_value",
        "research_slack human_marginal_product patent_value",
        _FISCAL,
        ("policy",),
    )
    row(
        "research_choice",
        "0 <= HA ⟂ research_slack >= 0",
        "research_human research_slack",
        _PATENT,
        markets,
    )
    row(
        "purchases",
        "patent_purchases = patent_value*new_designs",
        "patent_purchases patent_value new_designs",
        _BUDGET,
        markets,
    )
    row(
        "wealth", "wealth = capital+A*patent_value", "wealth capital patent_value", _BUDGET, markets
    )
    row(
        "bill",
        "subsidy_bill = s*wH*HA",
        "subsidy_bill human_marginal_product research_human",
        _FISCAL,
        markets,
    )
    row("tax", "lump_sum_tax = subsidy_bill", "lump_sum_tax subsidy_bill", _FISCAL, markets)
    row(
        "government",
        "government_balance = lump_sum_tax-subsidy_bill = 0",
        "government_balance lump_sum_tax subsidy_bill",
        _FISCAL,
        markets,
    )
    row(
        "final_firm",
        "Y = wH*HY + labor_wage*L + p*A*x",
        "output human_marginal_product production_human labor_wage durable_price quantity_per_design",
        _TECH,
        markets,
        audit=True,
    )
    row(
        "research_firm",
        "wH*HA = patent_purchases+subsidy_bill",
        "human_marginal_product research_human patent_purchases subsidy_bill",
        _FISCAL,
        markets,
        audit=True,
    )
    row(
        "household",
        "consumption+g*wealth+lump_sum_tax = labor_wage*L+wH*H+r*wealth",
        "consumption growth wealth lump_sum_tax labor_wage human_marginal_product return_rate",
        _BUDGET,
        markets,
        audit=True,
    )
    row(
        "saving",
        "g*wealth = investment+patent_purchases",
        "growth wealth investment patent_purchases",
        _BUDGET,
        markets,
        audit=True,
    )
    row(
        "present_value",
        "wealth = (consumption-labor_wage*L-wH*H+lump_sum_tax)/discount_gap",
        "wealth consumption labor_wage human_marginal_product lump_sum_tax discount_gap",
        _BUDGET,
        markets,
        audit=True,
    )
    row(
        "private_return",
        "r*capital = gamma^2*Y",
        "return_rate capital output",
        _MONOPOLY,
        markets,
        audit=True,
    )
    row(
        "social_return", "r*capital = gamma*Y", "return_rate capital output", _PLANNER, ("planner",)
    )
    row(
        "knowledge_value",
        "knowledge_shadow*(r-g)*A = (alpha+beta)*Y",
        "knowledge_shadow return_rate growth output",
        _PLANNER,
        ("planner",),
    )
    row(
        "research_payment",
        "research_slack = wH-delta*A*knowledge_shadow",
        "research_slack human_marginal_product knowledge_shadow",
        _PLANNER,
        ("planner",),
    )
    row(
        "research_choice",
        "0 <= HA ⟂ research_slack >= 0",
        "research_human research_slack",
        _PLANNER,
        ("planner",),
    )
    row(
        "reference_growth",
        "g = max(0,(delta*H-Lambda*rho)/(1+sigma*Lambda))",
        "growth",
        _MARKET_RATE,
        ("baseline",),
        audit=True,
    )
    row(
        "reference_growth",
        "g = max(0,(delta*H-Theta*rho)/(1-Theta+sigma*Theta))",
        "growth",
        _PLANNER,
        ("planner",),
        audit=True,
    )
    row(
        "reference_growth",
        "g = max(0,(delta*H-(1-s)*Lambda*rho)/(1+sigma*(1-s)*Lambda))",
        "growth",
        _FISCAL,
        ("policy",),
        audit=True,
    )

    def domain(k):
        if k == "government_balance":
            return "zero"
        return "nonnegative" if k in _NONNEGATIVE else "positive"

    return {
        "model": m.to_dict(),
        "reference": {
            "article": "Romer (1990), Endogenous Technological Change, JPE 98(5), S71–S102",
            "url": "https://doi.org/10.1086/261725",
            "text": "https://paulromer.net/posts/2015/pdf/Endogenous.pdf",
        },
        "parameters": m.to_dict()["parameters"],
        "numeraire": "current final good",
        "assumptions": [
            "Continuous time, no physical depreciation, fixed labor and human capital.",
            "Perpetual exclusive production rights. Each design enters the public knowledge stock.",
            "The household owns physical capital and patents. Research wages receive a lump-sum-financed rebate.",
            "Common design stock at the reporting date. Capital differs across balanced paths.",
        ],
        "definitions": [
            "H = human_capital, L = labor, A = designs, HA = research_human, HY = production_human",
            "delta = research_productivity, eta = durable_cost, rho = discount_rate, sigma = risk_aversion",
            "gamma = 1-alpha-beta, Theta = alpha/(alpha+beta), Lambda = Theta/gamma",
            "g = growth, r = return_rate, x = quantity_per_design, Y = output",
            "p = durable_price, wH = human_marginal_product, s = subsidy in policy and 0 in baseline",
        ],
        "cases": {
            "baseline": "Unsubsidized decentralized equilibrium, equation (13).",
            "planner": "Balanced solution of planner conditions (14), (A1)–(A4), with a zero-research corner.",
            "policy": "EconSpec reimbursement of a fraction of research wages, financed by a lump-sum tax.",
        },
        "variables": {k: domain(k) for k in (*_COMMON, *_MARKET, "knowledge_shadow")},
        "equations": rows,
        "scope": "Balanced-growth comparisons only. No transition, common initial-capital or welfare ranking.",
    }


def _dec(value):
    return Decimal(value.numerator) / Decimal(value.denominator)


def _range_error():
    return SpecError(
        "numeric_range",
        "model.parameters",
        "Cannot resolve the balanced growth levels at these scales.",
    )


def _publish(value):
    result = float(value)
    if not math.isfinite(result) or (value and abs(result) < float_info.min):
        raise _range_error()
    return result


def _allocation(m, subsidy=None):
    """Eliminate the interest rate from the marginal return to a research worker."""
    planner = subsidy is None
    alpha, beta, delta = m.alpha, m.beta, m.research_productivity
    gamma = 1 - alpha - beta
    rho, sigma, H = m.discount_rate, m.risk_aversion, m.human_capital
    # Private monopoly profits per design are (1-gamma)*gamma*Y/A.
    # The social marginal product of knowledge at fixed K is (1-gamma)*Y/A.
    benefit = (1 - gamma) * (1 if planner else gamma)
    cost = alpha if planner else (1 - subsidy) * alpha
    net = delta * benefit * H - cost * rho
    slope = delta * (benefit + cost * (sigma - 1 if planner else sigma))
    research = max(Fraction(0), net / slope)
    production = H - research
    growth = delta * research
    r = rho + sigma * growth
    gap = r - growth
    if production <= 0 or gap <= 0:
        raise _range_error()

    A, eta = _dec(m.designs), _dec(m.durable_cost)
    factor = _dec(production) ** _dec(alpha) * _dec(m.labor) ** _dec(beta)
    # Recover x from marginal cost and then total output from capital's share.
    share = gamma if planner else gamma**2
    x = (_dec(share / (r * m.durable_cost)) * factor) ** _dec(1 / (alpha + beta))
    capital = A * eta * x
    Y = _dec(r / share) * capital
    wage = _dec(alpha / production) * Y
    point = {
        "growth": growth,
        "return_rate": r,
        "discount_gap": gap,
        "research_human": research,
        "production_human": production,
        "new_designs": growth * m.designs,
        "quantity_per_design": x,
        "capital": capital,
        "output": Y,
        "investment": _dec(growth) * capital,
        "consumption": _dec(1 - growth * share / r) * Y,
        "human_marginal_product": wage,
        "research_slack": _dec(max(0, -net) / (alpha * rho)) * wage,
    }
    if planner:
        point["knowledge_shadow"] = _dec((1 - gamma) / (m.designs * gap)) * Y
    else:
        profit = _dec(benefit) * Y / A
        value = profit / _dec(r)
        bill = _dec(subsidy * research) * wage
        point.update(
            labor_wage=_dec(beta / m.labor) * Y,
            durable_price=r * m.durable_cost / gamma,
            markup=1 / gamma,
            profit_per_design=profit,
            patent_value=value,
            patent_purchases=_dec(growth) * A * value,
            wealth=capital + A * value,
            subsidy_bill=bill,
            lump_sum_tax=bill,
            government_balance=0,
        )
    if not planner:
        point["subsidy"] = str(subsidy)
    point["research_status"] = "active" if net > 0 else "inactive" if net < 0 else "threshold"
    return point


def solve(m: Economy) -> dict:
    """Evaluate two reference allocations before adding the chosen fiscal experiment."""
    try:
        with localcontext(_CONTEXT):
            base = _allocation(m, Fraction(0))
            planner = _allocation(m)
            policy = _allocation(m, m.subsidy)
            g0, gp, gs = base["growth"], planner["growth"], policy["growth"]
            # A tiny subsidy can leave all printed levels unchanged. Subtract
            # before converting to binary64 so the reform still has a sign.
            comparison = {
                "delta_growth": gs - g0,
                "delta_research_human": (gs - g0) / m.research_productivity,
                "delta_patent_value": policy["patent_value"] - base["patent_value"],
                "delta_quantity_per_design": policy["quantity_per_design"]
                - base["quantity_per_design"],
                "planner_minus_baseline": gp - g0,
                "planner_minus_policy": gp - gs,
            }
            candidate = {
                name: {k: v if isinstance(v, str) else _publish(v) for k, v in row.items()}
                for name, row in (
                    ("baseline", base),
                    ("planner", planner),
                    ("policy", policy),
                    ("comparison", comparison),
                )
            }
        checks = verify(m, candidate)
        if not checks["valid"]:
            raise _range_error()
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc
    return {"status": "verified", "converged": True, "candidate": candidate, "checks": checks}


def _rates(m):
    """Equations (13), (14) and the project's separately identified wage policy."""
    theta = m.alpha / (m.alpha + m.beta)
    scale = theta / (1 - m.alpha - m.beta)
    potential = m.research_productivity * m.human_capital
    rho, sigma = m.discount_rate, m.risk_aversion
    private = (1 - m.subsidy) * scale
    return {
        "baseline": (potential - scale * rho) / (1 + sigma * scale),
        "planner": (potential - theta * rho) / (1 - theta + sigma * theta),
        "policy": (potential - private * rho) / (1 + sigma * private),
    }


def verify(m: Economy, candidate: dict) -> dict:
    """Check the primary optimization, stock-flow and price equations without solving."""
    try:
        with localcontext(_CONTEXT):
            return _audit(m, candidate)
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise SpecError("numeric_range", "candidate", "Cannot evaluate this allocation.") from exc


def _audit(m, candidate):
    fields(candidate, "candidate", ("baseline", "planner", "policy", "comparison"))
    alpha, beta, delta = map(_dec, (m.alpha, m.beta, m.research_productivity))
    gamma = _dec(1 - m.alpha - m.beta)
    H, L, A, eta = map(_dec, (m.human_capital, m.labor, m.designs, m.durable_cost))
    rho, sigma = _dec(m.discount_rate), _dec(m.risk_aversion)
    rates = _rates(m)
    growth = {key: max(Fraction(0), rate) for key, rate in rates.items()}
    errors, points = {}, {}

    def number(value, path):
        return _dec(rational(value, "candidate." + path, digits=400))

    def check(key, left, right, *extra):
        scale = max(abs(left), abs(right), *map(abs, extra))
        errors[key] = float((left - right) / scale) if scale else 0.0

    for name, rate in rates.items():
        planner = name == "planner"
        required = (
            *_COMMON,
            "research_status",
            *(("knowledge_shadow",) if planner else (*_MARKET, "subsidy")),
        )
        raw = fields(candidate[name], "candidate." + name, required)
        z = {
            k: number(raw[k], name + "." + k)
            for k in required
            if k not in ("research_status", "subsidy")
        }
        points[name] = z
        for k, value in z.items():
            if k != "government_balance" and (value < 0 or (not value and k not in _NONNEGATIVE)):
                raise SpecError(
                    "invalid_candidate", f"candidate.{name}.{k}", "Check the sign of this level."
                )

        def eq(key, left, right, *extra, prefix=name):
            check(prefix + "." + key, left, right, *extra)

        status = "active" if rate > 0 else "inactive" if rate < 0 else "threshold"
        errors[name + ".research_status"] = float(raw["research_status"] != status)
        g, r, gap = z["growth"], z["return_rate"], z["discount_gap"]
        ha, hy = z["research_human"], z["production_human"]
        x, K, Y = z["quantity_per_design"], z["capital"], z["output"]
        wage, slack = z["human_marginal_product"], z["research_slack"]
        eq("reference_growth", g, _dec(growth[name]))
        eq("research", g, delta * ha)
        eq("human_capital", ha + hy, H)
        eq(
            "production_allocation",
            hy,
            _dec(m.human_capital - growth[name] / m.research_productivity),
        )
        eq("designs", z["new_designs"], delta * ha * A)
        eq("capital", K, eta * A * x)
        # The aggregate technology (7) is independent of the solver's price inversion.
        eq("output", Y, (hy * A) ** alpha * (L * A) ** beta * (K / eta) ** gamma)
        eq("investment", z["investment"], g * K)
        eq("resources", z["consumption"] + z["investment"], Y)
        eq("human_product", wage * hy, alpha * Y)
        eq("euler", r, rho + sigma * g)
        eq("transversality", gap, _dec(m.discount_rate + (m.risk_aversion - 1) * growth[name]))
        eq("discount_identity", gap + g, r)
        # A slack that should vanish is checked exactly. At a corner, also
        # check the wage gap in levels rather than only relative to the wage.
        eq("research_choice", slack * ha, 0)
        if planner:
            shadow = z["knowledge_shadow"]
            eq("social_return", r * K, gamma * Y)
            eq("knowledge_value", shadow * gap * A, (alpha + beta) * Y)
            eq("research_payment", wage, delta * A * shadow + slack)
            multiplier = Fraction(1)
            share = Fraction(1)
        else:
            subsidy = m.subsidy if name == "policy" else Fraction(0)
            label = rational(raw["subsidy"], "candidate." + name + ".subsidy", digits=400)
            errors[name + ".subsidy"] = float(label != subsidy)
            p, profit, V = z["durable_price"], z["profit_per_design"], z["patent_value"]
            bill, tax = z["subsidy_bill"], z["lump_sum_tax"]
            eq("labor", z["labor_wage"] * L, beta * Y)
            eq("demand", p * x * A, gamma * Y)
            eq("markup", gamma * z["markup"], 1)
            eq("monopoly", gamma * p, r * eta)
            eq("private_return", r * K, gamma**2 * Y)
            eq("profit", profit, (p - r * eta) * x)
            eq("valuation", V * r, profit)
            eq("research_payment", _dec(1 - subsidy) * wage, delta * A * V + slack)
            eq("purchases", z["patent_purchases"], V * z["new_designs"])
            eq("wealth", z["wealth"], K + V * A)
            eq("bill", bill, _dec(subsidy) * wage * ha)
            eq("tax", tax, bill)
            # The two fiscal amounts are copies, so compare the original values
            # before rounding either to the working Decimal precision.
            errors[name + ".government"] = float(
                z["government_balance"] != 0
                or rational(raw["lump_sum_tax"], "candidate." + name + ".lump_sum_tax", digits=400)
                != rational(raw["subsidy_bill"], "candidate." + name + ".subsidy_bill", digits=400)
            )
            eq("final_firm", Y, wage * hy + z["labor_wage"] * L + p * A * x)
            eq("research_firm", wage * ha, z["patent_purchases"] + bill)
            eq(
                "household",
                z["consumption"] + g * z["wealth"] + tax,
                z["labor_wage"] * L + wage * H + r * z["wealth"],
            )
            eq("saving", g * z["wealth"], z["investment"] + z["patent_purchases"])
            # When almost the entire wage is reimbursed, subtracting the two
            # published gross flows can erase all after-tax labor income.
            labor_income = z["labor_wage"] * L + wage * (hy + _dec(1 - subsidy) * ha)
            eq("present_value", (z["consumption"] - labor_income) / gap, z["wealth"])
            multiplier = 1 - subsidy
            share = 1 - m.alpha - m.beta
        benefit = (m.alpha + m.beta) * share * m.research_productivity * m.human_capital
        gap_share = max(Fraction(0), multiplier - benefit / (m.alpha * m.discount_rate))
        eq("corner_gap", slack, _dec(gap_share) * wage)

    raw = fields(candidate["comparison"], "candidate.comparison", _COMPARISON)
    comp = {k: number(raw[k], "comparison." + k) for k in _COMPARISON}
    delta_g = growth["policy"] - growth["baseline"]
    check("comparison.delta_growth", comp["delta_growth"], _dec(delta_g))
    check(
        "comparison.delta_research_human",
        comp["delta_research_human"],
        _dec(delta_g / m.research_productivity),
    )
    for name in ("baseline", "policy"):
        key = "planner_minus_" + name
        check("comparison." + key, comp[key], _dec(growth["planner"] - growth[name]))
    # Monopoly pricing implies V/x=(1-gamma)*eta/gamma in both regimes.
    # Check relative changes from the input and interest-rate ratios, without
    # differencing two rounded prices or calling the level solver.
    g0 = growth["baseline"]
    human_ratio = 1 - delta_g / (m.research_productivity * m.human_capital - g0)
    return_ratio = 1 + m.risk_aversion * delta_g / (m.discount_rate + m.risk_aversion * g0)
    log_ratio = (alpha * _dec(human_ratio).ln() - _dec(return_ratio).ln()) / (alpha + beta)
    change = log_ratio.exp() - 1
    if delta_g and not change:
        raise _range_error()
    for key in ("patent_value", "quantity_per_design"):
        check(
            "comparison.delta_" + key,
            comp["delta_" + key],
            change * points["baseline"][key],
        )

    worst = max(map(abs, errors.values()))
    return {
        "valid": worst <= TOLERANCE,
        "residual": worst,
        "tolerance": TOLERANCE,
        "residuals": errors,
        "reference_rates": {
            name: {
                "source": source,
                "unconstrained": str(rates[name]),
                "growth": str(growth[name]),
            }
            for name, source in (
                ("baseline", _MARKET_RATE),
                ("planner", _PLANNER),
                ("policy", _FISCAL),
            )
        },
    }
