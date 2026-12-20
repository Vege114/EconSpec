"""Two-sector carbon dividends with capital accumulation and stock damages.

The tax is specific to physical emissions. A price root reconciles two
tax-exclusive sales equations with gross spending on intermediate goods,
investment and consumption. The audit checks each physical market directly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from fractions import Fraction
from sys import float_info

from . import network
from .model import NAME_PATTERN, NUMBER_PATTERN, SpecError, fields, rational

KIND = "climate.network"
MAX_PERIODS = 80
TOLERANCE = 1e-10
_CONTEXT = Context(prec=48)
_ONE = Decimal(1)
_ZERO = Decimal(0)
_NUMBER = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": NUMBER_PATTERN}]}
_NAME = {"type": "string", "pattern": NAME_PATTERN}
_MAP = {"type": "object", "additionalProperties": _NUMBER}
_PARAMS = (
    "reinvestment_rate",
    "depreciation",
    "initial_carbon",
    "retention",
    "damage_coefficient",
    "productivity_growth",
    "discount",
)
_ACCOUNTS = ("total_emissions", "tax_revenue", "total_rebates", "government_balance")
_STATE = (
    "capital",
    "next_capital",
    "carbon",
    "next_carbon",
    "investment",
    "damage",
    "productivity_factor",
    "real_gdp",
)
_TOTALS = ("cumulative_emissions", "terminal_capital", "terminal_carbon", "annualized_growth")
_CHANGES = tuple("delta_" + k for k in _TOTALS)


def _object(properties, optional=()):
    return {
        "type": "object",
        "properties": properties,
        "required": [k for k in properties if k not in optional],
        "additionalProperties": False,
    }


_TRANSITION = _object(
    {
        "periods": {"type": "integer", "minimum": 2, "maximum": MAX_PERIODS},
        "capital_factor": _NAME,
        "investment_good": _NAME,
        **dict.fromkeys(_PARAMS, _NUMBER),
        "reference_prices": _MAP,
    }
)
MODEL_SCHEMA = _object(
    {
        "kind": {"const": KIND},
        "base": network.MODEL_SCHEMA,
        "carbon_tax": _NUMBER,
        "emissions_intensity": _MAP,
        "population": _MAP,
        "transition": _TRANSITION,
    },
    ("transition",),
)
_STATIC = {
    **network.CANDIDATE_SCHEMA["properties"],
    **dict.fromkeys(_ACCOUNTS, _NUMBER),
    **dict.fromkeys(("emissions", "taxes", "rebates", "welfare"), _MAP),
}
_PATH_ROW = {
    **_STATIC,
    "t": {"type": "integer", "minimum": 0, "maximum": MAX_PERIODS - 1},
    "investments": _MAP,
    **dict.fromkeys(_STATE, _NUMBER),
}
_SUMMARY = {**dict.fromkeys(_TOTALS, _NUMBER), "discounted_welfare": _MAP}
_REGIME = _object(
    {
        "static": _object(_STATIC),
        "path": {
            "type": "array",
            "minItems": 2,
            "maxItems": MAX_PERIODS,
            "items": _object(_PATH_ROW),
        },
        "summary": _object(_SUMMARY),
    },
    ("path", "summary"),
)
_STATIC_CHANGE = {
    "delta_output": _MAP,
    "delta_emissions": _NUMBER,
    "delta_welfare": _MAP,
    "consumption_equivalent": _MAP,
}
_PATH_CHANGE = {
    **dict.fromkeys(_CHANGES, _NUMBER),
    "delta_discounted_welfare": _MAP,
    "consumption_equivalent": _MAP,
}
CANDIDATE_SCHEMA = _object(
    {
        "baseline": _REGIME,
        "policy": _REGIME,
        "comparison": _object(
            {"static": _object(_STATIC_CHANGE), "transition": _object(_PATH_CHANGE)},
            ("transition",),
        ),
    }
)


@dataclass(frozen=True, slots=True)
class Transition:
    periods: int
    capital_factor: str
    investment_good: str
    reinvestment_rate: Fraction
    depreciation: Fraction
    initial_carbon: Fraction
    retention: Fraction
    damage_coefficient: Fraction
    productivity_growth: Fraction
    discount: Fraction
    reference_prices: dict[str, Fraction]


@dataclass(frozen=True, slots=True)
class Economy:
    base: network.Economy
    carbon_tax: Fraction
    emissions_intensity: dict[str, Fraction]
    population: dict[str, Fraction]
    transition: Transition | None

    def to_dict(self):
        spec = {
            "kind": KIND,
            "base": self.base.to_dict(),
            "carbon_tax": str(self.carbon_tax),
            "emissions_intensity": {k: str(v) for k, v in self.emissions_intensity.items()},
            "population": {k: str(v) for k, v in self.population.items()},
        }
        d = self.transition
        if d:
            spec["transition"] = {
                "periods": d.periods,
                "capital_factor": d.capital_factor,
                "investment_good": d.investment_good,
                **{k: str(getattr(d, k)) for k in _PARAMS},
                "reference_prices": {k: str(v) for k, v in d.reference_prices.items()},
            }
        return spec


def _vector(raw, path, keys, *, positive=True):
    fields(raw, path, tuple(keys))
    result = {}
    for k in keys:
        q = rational(raw[k], f"{path}.{k}")
        if q < 0 or (positive and not q):
            domain = "positive" if positive else "nonnegative"
            raise SpecError("invalid_parameter", f"{path}.{k}", f"Use a {domain} value.")
        result[k] = q
    return result


def _transition(raw, b):
    path = "model.transition"
    fields(raw, path, tuple(_TRANSITION["required"]))
    n = raw["periods"]
    if type(n) is not int or not 2 <= n <= MAX_PERIODS:
        raise SpecError("invalid_count", path + ".periods", f"Use 2–{MAX_PERIODS} observations.")
    capital, good = raw["capital_factor"], raw["investment_good"]
    if capital not in b.factors:
        raise SpecError("unknown_factor", path + ".capital_factor", "Choose one primary factor.")
    if good not in b.goods:
        raise SpecError("unknown_good", path + ".investment_good", "Choose one product.")
    values = {}
    for key in _PARAMS:
        k = f"{path}.{key}"
        q = rational(raw[key], k)
        if key in ("depreciation", "reinvestment_rate"):
            valid, rule = 0 <= q < 1, "in [0, 1)"
        elif key == "retention":
            valid, rule = 0 <= q <= 1, "in [0, 1]"
        elif key == "discount":
            valid, rule = 0 < q <= 1, "in (0, 1]"
        elif key == "productivity_growth":
            valid, rule = q > -1, "greater than -1"
        else:
            valid, rule = q >= 0, "at least zero"
        if not valid:
            raise SpecError("invalid_parameter", k, f"Use a value {rule}.")
        values[key] = q
    ref = _vector(raw["reference_prices"], path + ".reference_prices", b.goods)
    return Transition(n, capital, good, **values, reference_prices=ref)


def parse(spec: dict) -> Economy:
    fields(spec, "model", tuple(MODEL_SCHEMA["required"]), ("transition",))
    if spec["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    try:
        b = network.parse(spec["base"])
    except SpecError as exc:
        raise SpecError(
            exc.code, "model.base" + exc.path.removeprefix("model"), exc.message
        ) from exc
    if len(b.goods) != 2:
        raise SpecError("goods_count", "model.base.goods", "Supply a two-sector network.")
    if b.numeraire not in b.goods:
        raise SpecError("invalid_numeraire", "model.base.numeraire", "Quote tax in one product.")
    tax = rational(spec["carbon_tax"], "model.carbon_tax")
    e = _vector(spec["emissions_intensity"], "model.emissions_intensity", b.goods, positive=False)
    if tax < 0 or tax * e[b.numeraire] >= 1:
        raise SpecError(
            "invalid_tax",
            "model.carbon_tax",
            "Use a nonnegative tax with a positive net numeraire price.",
        )
    pop = _vector(spec["population"], "model.population", tuple(h.id for h in b.households))
    d = _transition(spec["transition"], b) if "transition" in spec else None
    return Economy(b, tax, e, pop, d)


def compile_problem(m: Economy):
    """Templates for the static benchmark and the two conditional growth paths."""
    b, d = m.base, m.transition
    rows = []

    def add(key, expr, source):
        rows.append({"id": key, "expression": expr, "source": source})

    add("normalization", f"p.{b.numeraire} = 1", "model.base.numeraire")
    for f in b.firms:
        price = f"(p.{f.output} - tax * {m.emissions_intensity[f.output]})"
        tech = " * ".join(f"x.{f.id}.{i}^({a})" for i, a in f.inputs.items())
        add(f"technology.{f.id}", f"y.{f.id} = scale * {f.productivity} * {tech}", f.source)
        for i, a in f.inputs.items():
            add(
                f"optimality.{f.id}.{i}",
                f"p.{i} * x.{f.id}.{i} = ({a}) * {price} * y.{f.id}",
                f.source,
            )
        add(f"profit.{f.id}", f"profit + input bill + tax paid = p.{f.output} * y.{f.id}", f.source)
        add(f"returns.{f.id}", f"profit = ({f.margin}) * {price} * y.{f.id}", f.source)
        source = f"model.emissions_intensity.{f.output}"
        add(
            f"emissions.{f.id}",
            f"emissions.{f.id} = {m.emissions_intensity[f.output]} * y.{f.id}",
            source,
        )
        add(f"taxes.{f.id}", f"taxes.{f.id} = tax * emissions.{f.id}", "model.carbon_tax")
    for h in b.households:
        add(
            f"rebate.{h.id}",
            "rebate / population = tax_revenue / total population",
            f"model.population.{h.id}",
        )
        add(f"income.{h.id}", "income = factor receipts + owned profits + rebate", h.source)
        add(f"budget.{h.id}", "income = spending on consumption and investment", h.source)
        for g, share in h.shares.items():
            add(
                f"demand.{h.id}.{g}",
                f"p.{g} * c.{h.id}.{g} = ({share}) * disposable consumption budget",
                h.source,
            )
        add(f"welfare.{h.id}", "W = sum(share * log(consumption / population))", h.source)
        if d:
            add(
                f"investment.{h.id}",
                "investment spending = reinvestment_rate * capital receipts",
                "model.transition.reinvestment_rate",
            )
    for i in b.markets:
        source = b.raw.get("market_sources", {}).get(i, "model.base.markets")
        add(f"market.{i}", "firm use + household consumption + investment = supply", source)
    for k, text in {
        "total_emissions": "total_emissions = sum(firm emissions)",
        "tax_collection": "tax_revenue = sum(firm payments)",
        "carbon_tax": "tax_revenue = tax * total_emissions",
        "rebates": "total_rebates = sum(household rebates)",
        "budget": "tax_revenue = total_rebates",
        "government_balance": "government_balance = 0",
    }.items():
        add(k, text, "model.carbon_tax")
    contrast = "EconSpec comparison of the policy with a zero tax"
    add("delta_emissions", "policy emissions - baseline emissions", contrast)
    for f in b.firms:
        add(f"delta_output.{f.id}", "policy output - baseline output", f.source)
    for h in b.households:
        add(f"delta_welfare.{h.id}", "policy W - baseline W", h.source)
        add(
            f"consumption_equivalent.{h.id}",
            "log(1 + consumption equivalent) = weighted mean of policy W - baseline W",
            h.source,
        )
    if d:
        for k, text in {
            "date": "t runs from 0 to periods - 1",
            "capital": "K[0] = inherited capital, K[t+1] = next_capital[t]",
            "carbon": "M[0] = initial_carbon, M[t+1] = next_carbon[t]",
            "damage": "damage = damage_coefficient * M^2 / (1 + damage_coefficient * M^2)",
            "productivity": "scale = (1 + productivity_growth)^t * (1 - damage)",
            "investment": "investment = sum(household investments)",
            "capital_law": "next_capital = (1 - depreciation) * K + investment",
            "carbon_law": "next_carbon = retention * M + total_emissions",
            "real_gdp": "real_gdp = reference prices times final consumption and gross investment",
            "growth": "(1 + annualized_growth)^(periods-1) = last real_gdp / first real_gdp",
            "terminal_capital": "terminal_capital = last next_capital",
            "terminal_carbon": "terminal_carbon = last next_carbon",
            "cumulative_emissions": "cumulative_emissions = sum(total_emissions[t])",
        }.items():
            add(k, text, "model.transition")
        for k in _TOTALS:
            add("delta_" + k, f"policy {k} - baseline {k}", contrast)
        for h in b.households:
            add(
                f"discounting.{h.id}",
                "discounted_welfare = sum(discount^t * W[t])",
                "model.transition.discount",
            )
            add(
                f"delta_discounted_welfare.{h.id}",
                "policy discounted_welfare - baseline discounted_welfare",
                contrast,
            )
    return {
        "model": m.to_dict(),
        "numeraire": b.numeraire,
        "equations": rows,
        "assumptions": [
            "Baseline and policy use the same initial resources and technology.",
            "Firms pay a specific tax on direct production emissions. Per-person rebates are equal.",
            "The static experiment uses undamaged production and no reinvestment.",
            "In the optional path, capital income finances a fixed saving rule. No Euler optimality is imposed.",
            "Single-stock carbon persistence and productivity damages are teaching assumptions.",
        ],
        "solver": "Reconcile two net sales equations at one positive relative price per date.",
        "evidence": "Numerical equilibria and finite-horizon growth comparisons, without an optimal tax claim.",
    }


def _dec(q):
    return Decimal(q.numerator) / q.denominator


def _range_error():
    return SpecError(
        "numeric_range", "model", "Rescale units, lower the tax or shorten the growth path."
    )


def _publish(x):
    if isinstance(x, Decimal):
        y = float(x)
        if not math.isfinite(y) or (x and abs(y) < float_info.min):
            raise _range_error()
        return y
    if isinstance(x, list):
        return [_publish(y) for y in x]
    if isinstance(x, dict):
        return {k: _publish(v) for k, v in x.items()}
    return x


def _feedback(m, d):
    """Spending out of one unit of net sales and one unit of tax revenue."""
    b = m.base
    base = network._system(b).feedback
    shares = {}
    for g, row in zip(b.goods, base, strict=True):
        weights = dict(zip(b.goods, row, strict=True))
        if d:
            k = d.capital_factor
            owner_demand = sum(h.shares[g] * h.endowment[k] for h in b.households) / b.resources[k]
            for f in b.firms:
                rental_saving = d.reinvestment_rate * f.inputs.get(k, 0)
                weights[f.output] += rental_saving * (int(g == d.investment_good) - owner_demand)
        dividend = sum(h.shares[g] * m.population[h.id] for h in b.households) / sum(
            m.population.values()
        )
        shares[g] = weights, dividend
    return shares


def _prices(m, feedback, tax, resources, scale):
    """Solve for x = log(net price of the non-numeraire good).

    Net sales are normalized to 1 and v before recovering their common
    scale. Each technology implies leak[j] * log(scale of sales) = R[j].
    Cross-multiplication also handles one pure intermediate CRS producer.
    """
    b = m.base
    n = b.numeraire
    g = next(k for k in b.goods if k != n)
    tn, tg = (tax * m.emissions_intensity[k] for k in (n, g))
    num = _dec(feedback[g][0][n] + feedback[g][1] * tn / (1 - tn))
    den, bonus = _dec(feedback[n][0][g]), _dec(feedback[n][1] * tg)
    qn, tg = _dec(1 - tn), _dec(tg)
    firms = {f.output: f for f in b.firms}
    coef = [[_dec(firms[j].inputs.get(k, 0)) for k in b.factors] for j in (n, g)]
    leak = [_dec(1 - sum(firms[j].inputs.get(k, 0) for k in b.goods)) for j in (n, g)]
    share = [_dec(firms[j].inputs.get(g, 0)) for j in (n, g)]
    margin = _dec(firms[g].margin)
    constant = []
    for j in (n, g):
        f = firms[j]
        constant.append(
            (_dec(f.productivity) * scale).ln()
            + sum(_dec(a) * _dec(a).ln() for a in f.inputs.values())
        )
    constant[0] += qn.ln()
    lo, hi = Decimal(-710), Decimal(710)
    x = _ZERO
    for _ in range(100):
        q = x.exp()
        p = q + tg
        v = num * q / (den * q + bonus)
        # d log(v)/dx and d log(p)/dx are in [0,1].
        dv = bonus / (den * q + bonus)
        price_slope = q / p
        w = [(a + c * v) / resources[k] for k, a, c in zip(b.factors, *coef, strict=True)]
        logs = [z.ln() for z in w]
        slopes = [dv * c * v / (a + c * v) for a, c in zip(*coef, strict=True)]
        rhs, derivative = [], []
        log_p = p.ln()
        for i in (0, 1):
            cost = sum(a * log_w for a, log_w in zip(coef[i], logs, strict=True))
            slope = sum(a * dw for a, dw in zip(coef[i], slopes, strict=True))
            rhs.append(constant[i] - cost - share[i] * log_p)
            derivative.append(-slope - share[i] * price_slope)
        rhs[1] += x - margin * v.ln()
        derivative[1] += 1 - margin * dv
        gap = leak[0] * rhs[1] - leak[1] * rhs[0]
        if abs(gap) < Decimal("1e-33"):
            i = int(leak[1] > leak[0])
            sales = (rhs[i] / leak[i]).exp()
            prices = {k: sales * z for k, z in zip(b.factors, w, strict=True)}
            prices.update({n: _ONE, g: p})
            return prices, {n: sales, g: sales * v}, {n: qn, g: q}
        if gap > 0:
            hi = x
        else:
            lo = x
        slope = leak[0] * derivative[1] - leak[1] * derivative[0]
        attempt = x - gap / slope if slope > 0 else lo
        x = attempt if lo < attempt < hi else (hi + lo) / 2
    raise SpecError(
        "no_interior_price",
        "model.carbon_tax",
        "Could not resolve two positive net producer prices.",
    )


def _spot(m, tax, feedback, t=None, capital=None, carbon=None):
    b = m.base
    d = m.transition if t is not None else None
    resources = {k: _dec(x) for k, x in b.resources.items()}
    scale = _ONE
    if d:
        resources[d.capital_factor] = capital
        exposure = _dec(d.damage_coefficient) * carbon**2
        damage = exposure / (1 + exposure)
        scale = _dec(1 + d.productivity_growth) ** t / (1 + exposure)
    prices, sales, net = _prices(m, feedback, tax, resources, scale)
    firms, emissions, taxes = {}, {}, {}
    for f in b.firms:
        value = sales[f.output]
        y = value / net[f.output]
        firms[f.id] = {
            "inputs": {k: _dec(a) * value / prices[k] for k, a in f.inputs.items()},
            "output": y,
            "profit": _dec(f.margin) * value,
        }
        emissions[f.id] = _dec(m.emissions_intensity[f.output]) * y
        taxes[f.id] = _dec(tax) * emissions[f.id]
    total, revenue = sum(emissions.values()), sum(taxes.values())
    population = sum(m.population.values())
    incomes, rebates, consumption, welfare, investments = {}, {}, {}, {}, {}
    for h in b.households:
        pop = m.population[h.id]
        rebates[h.id] = revenue * _dec(pop / population)
        earnings = {
            k: prices[k] * resources[k] * _dec(h.endowment[k] / b.resources[k]) for k in b.factors
        }
        dividends = sum(_dec(f.owners[h.id]) * firms[f.id]["profit"] for f in b.firms)
        incomes[h.id] = rebates[h.id] + sum(earnings.values()) + dividends
        budget = incomes[h.id]
        if d:
            saving = _dec(d.reinvestment_rate) * earnings[d.capital_factor]
            investments[h.id] = saving / prices[d.investment_good]
            budget -= saving
        goods = {g: budget * _dec(a) / prices[g] for g, a in h.shares.items()}
        consumption[h.id] = goods
        welfare[h.id] = sum(_dec(a) * (goods[g] / _dec(pop)).ln() for g, a in h.shares.items() if a)
    row = {
        "prices": prices,
        "incomes": incomes,
        "allocations": consumption,
        "firms": firms,
        "emissions": emissions,
        "taxes": taxes,
        "rebates": rebates,
        "welfare": welfare,
        "total_emissions": total,
        "tax_revenue": revenue,
        "total_rebates": revenue,
        "government_balance": _ZERO,
    }
    if d:
        investment = sum(investments.values())
        gdp = sum(
            _dec(d.reference_prices[g]) * q
            for bundle in consumption.values()
            for g, q in bundle.items()
        )
        row.update(
            t=t,
            capital=capital,
            carbon=carbon,
            damage=damage,
            productivity_factor=scale,
            investments=investments,
            investment=investment,
            next_capital=_dec(1 - d.depreciation) * capital + investment,
            next_carbon=_dec(d.retention) * carbon + total,
            real_gdp=gdp + investment * _dec(d.reference_prices[d.investment_good]),
        )
    return row


def _regime(m, tax):
    regime = {"static": _spot(m, tax, _feedback(m, None))}
    d = m.transition
    if not d:
        return regime
    k, carbon = _dec(m.base.resources[d.capital_factor]), _dec(d.initial_carbon)
    path, feedback = [], _feedback(m, d)
    for t in range(d.periods):
        row = _spot(m, tax, feedback, t, k, carbon)
        path.append(row)
        k, carbon = row["next_capital"], row["next_carbon"]
    ratio = path[-1]["real_gdp"] / path[0]["real_gdp"]
    regime.update(
        path=path,
        summary={
            "terminal_capital": k,
            "terminal_carbon": carbon,
            "cumulative_emissions": sum(z["total_emissions"] for z in path),
            "annualized_growth": (ratio.ln() / (d.periods - 1)).exp() - 1,
            "discounted_welfare": {
                h: sum(_dec(d.discount) ** t * z["welfare"][h] for t, z in enumerate(path))
                for h in m.population
            },
        },
    )
    return regime


def _welfare_change(old, new, key, weight):
    change = {h: new[key][h] - v for h, v in old[key].items()}
    return {
        "delta_" + key: change,
        "consumption_equivalent": {h: (v / weight).exp() - 1 for h, v in change.items()},
    }


def _compare(m, baseline, policy):
    old, new = baseline["static"], policy["static"]
    result = {
        "static": {
            "delta_output": {
                i: new["firms"][i]["output"] - row["output"] for i, row in old["firms"].items()
            },
            "delta_emissions": new["total_emissions"] - old["total_emissions"],
            **_welfare_change(old, new, "welfare", _ONE),
        }
    }
    d = m.transition
    if d:
        old, new = baseline["summary"], policy["summary"]
        weight = sum(_dec(d.discount) ** t for t in range(d.periods))
        result["transition"] = {
            **{"delta_" + k: new[k] - old[k] for k in _TOTALS},
            **_welfare_change(old, new, "discounted_welfare", weight),
        }
    return result


def _shape(m):
    """Keep the original names, dates and signs while decoding archived numbers."""
    b, d = m.base, m.transition
    households = tuple(m.population)
    by_firm = {f.id: "+" for f in b.firms}
    welfare = dict.fromkeys(households, "signed")
    static = {
        "prices": dict.fromkeys(b.markets, "positive"),
        "incomes": dict.fromkeys(households, "positive"),
        "allocations": {
            h.id: {g: "positive" if a else "+" for g, a in h.shares.items()} for h in b.households
        },
        "firms": {
            f.id: {
                "inputs": dict.fromkeys(f.inputs, "positive"),
                "output": "positive",
                "profit": "+",
            }
            for f in b.firms
        },
        "emissions": by_firm,
        "taxes": by_firm,
        "rebates": dict.fromkeys(households, "+"),
        "welfare": welfare,
        **dict.fromkeys(_ACCOUNTS, "+"),
        "government_balance": "signed",
    }
    scenario = {"static": static}
    change = {
        "static": {
            "delta_output": dict.fromkeys(by_firm, "signed"),
            "delta_emissions": "signed",
            "delta_welfare": welfare,
            "consumption_equivalent": welfare,
        }
    }
    if d:
        row = {
            **static,
            "t": "date",
            "investments": dict.fromkeys(households, "+"),
            **dict.fromkeys(_STATE, "+"),
            **dict.fromkeys(
                ("capital", "next_capital", "productivity_factor", "real_gdp"), "positive"
            ),
        }
        scenario["path"] = [row] * d.periods
        scenario["summary"] = {
            "cumulative_emissions": "+",
            "terminal_capital": "positive",
            "terminal_carbon": "+",
            "annualized_growth": "signed",
            "discounted_welfare": welfare,
        }
        change["transition"] = {
            **dict.fromkeys(_CHANGES, "signed"),
            "delta_discounted_welfare": welfare,
            "consumption_equivalent": welfare,
        }
    return {"baseline": scenario, "policy": scenario, "comparison": change}


def _read(raw, shape, path):
    if isinstance(shape, dict):
        fields(raw, path, tuple(shape))
        return {k: _read(raw[k], v, f"{path}.{k}") for k, v in shape.items()}
    if isinstance(shape, list):
        if not isinstance(raw, list) or len(raw) != len(shape):
            raise SpecError("invalid_count", path, "Supply one row per model period.")
        return [_read(raw[i], s, f"{path}[{i}]") for i, s in enumerate(shape)]
    if shape == "date":
        if type(raw) is not int:
            raise SpecError("invalid_candidate", path, "Use an integer period.")
        return raw
    q = _dec(rational(raw, path, digits=400))
    if (shape == "positive" and q <= 0) or (shape == "+" and q < 0):
        raise SpecError("invalid_candidate", path, "Check the sign of this level.")
    return q


class _Audit:
    """Keep the worst signed residual and its date for each primitive condition."""

    def __init__(self):
        self.scope = ""
        self.errors = {}
        self.where = {}
        self.failed = []

    def check(self, key, actual, expected, floor=_ZERO):
        scale = max(abs(actual), abs(expected), floor)
        diff = float((actual - expected) / scale) if scale else 0.0
        if key not in self.errors or abs(diff) > abs(self.errors[key]):
            self.errors[key] = diff
            self.where[key] = self.scope
        if abs(diff) > TOLERANCE:
            self.failed.append(f"{self.scope}.{key}")

    def result(self):
        return {
            "valid": not self.failed,
            "residual": max(map(abs, self.errors.values())),
            "tolerance": TOLERANCE,
            "residuals": self.errors,
            "worst_at": self.where,
            "violations": self.failed,
        }


def _audit_spot(m, audit, tax, z, t=None, previous=None):
    """Use declared technologies and all physical demands, without feedback or price roots."""
    b, d = m.base, m.transition if t is not None else None
    check = audit.check
    p = z["prices"]
    supply = {k: _dec(v) for k, v in b.resources.items()}
    use = dict.fromkeys(b.markets, _ZERO)
    scale = _ONE
    if d:
        check("date", z["t"], t)
        k = d.capital_factor
        check("capital", z["capital"], previous["next_capital"] if previous else supply[k])
        check(
            "carbon", z["carbon"], previous["next_carbon"] if previous else _dec(d.initial_carbon)
        )
        supply[k] = z["capital"]
        exposure = _dec(d.damage_coefficient) * z["carbon"] ** 2
        if z["damage"] >= 1:
            raise SpecError(
                "invalid_candidate",
                f"candidate.{audit.scope}.damage",
                "Damage must leave positive productivity.",
            )
        check("damage", z["damage"] * (1 + exposure), exposure)
        scale = z["productivity_factor"]
        check("productivity", scale * (1 + exposure), _dec(1 + d.productivity_growth) ** t)
    check("normalization", p[b.numeraire], _ONE)
    for f in b.firms:
        name = f.id
        plan = z["firms"][name]
        y, pi = plan["output"], plan["profit"]
        supply[f.output] = y
        net = p[f.output] - _dec(tax * m.emissions_intensity[f.output])
        if net <= 0:
            raise SpecError(
                "invalid_candidate",
                f"candidate.{audit.scope}.prices.{f.output}",
                "The net producer price must be positive.",
            )
        bill = _ZERO
        technology = _dec(f.productivity) * scale
        for i, a in f.inputs.items():
            x = plan["inputs"][i]
            use[i] += x
            bill += p[i] * x
            technology *= x ** _dec(a)
            check(f"optimality.{name}.{i}", p[i] * x, _dec(a) * net * y)
        check(f"technology.{name}", y, technology)
        check(f"profit.{name}", pi + bill + z["taxes"][name], p[f.output] * y)
        check(f"returns.{name}", pi, _dec(f.margin) * net * y)
        check(f"emissions.{name}", z["emissions"][name], _dec(m.emissions_intensity[f.output]) * y)
        check(f"taxes.{name}", z["taxes"][name], _dec(tax) * z["emissions"][name])
    if d:
        gdp = sum(_dec(d.reference_prices[g]) * (supply[g] - use[g]) for g in b.goods)
        check("real_gdp", z["real_gdp"], gdp)
    check("total_emissions", z["total_emissions"], sum(z["emissions"].values()))
    check("tax_collection", z["tax_revenue"], sum(z["taxes"].values()))
    check("carbon_tax", z["tax_revenue"], _dec(tax) * z["total_emissions"])
    check("rebates", z["total_rebates"], sum(z["rebates"].values()))
    check("budget", z["tax_revenue"], z["total_rebates"])
    check("government_balance", z["government_balance"], _ZERO)
    for h in b.households:
        name = h.id
        income = z["incomes"][name]
        pop = _dec(m.population[name])
        check(
            f"rebate.{name}",
            z["rebates"][name] / pop,
            z["tax_revenue"] / _dec(sum(m.population.values())),
        )
        assets = {k: _dec(v) for k, v in h.endowment.items()}
        saving = _ZERO
        if d:
            k, g = d.capital_factor, d.investment_good
            assets[k] *= z["capital"] / _dec(b.resources[k])
            use[g] += z["investments"][name]
            saving = p[g] * z["investments"][name]
            check(f"investment.{name}", saving, _dec(d.reinvestment_rate) * p[k] * assets[k])
        receipts = sum(p[k] * q for k, q in assets.items()) + z["rebates"][name]
        receipts += sum(_dec(f.owners[name]) * z["firms"][f.id]["profit"] for f in b.firms)
        check(f"income.{name}", income, receipts)
        bills = welfare = _ZERO
        for g, a in h.shares.items():
            x = z["allocations"][name][g]
            bills += p[g] * x
            use[g] += x
            check(f"demand.{name}.{g}", p[g] * x, _dec(a) * (income - saving))
            if a:
                welfare += _dec(a) * (x.ln() - pop.ln())
        check(f"budget.{name}", income, bills + saving)
        check(f"welfare.{name}", z["welfare"][name], welfare, _ONE)
    for i in b.markets:
        check(f"market.{i}", use[i], supply[i])
    if d:
        check("investment", z["investment"], sum(z["investments"].values()))
        check(
            "capital_law",
            z["next_capital"],
            _dec(1 - d.depreciation) * z["capital"] + z["investment"],
        )
        check(
            "carbon_law", z["next_carbon"], _dec(d.retention) * z["carbon"] + z["total_emissions"]
        )


def _audit_summary(m, audit, case):
    d = m.transition
    r, path = case["summary"], case["path"]
    audit.check("terminal_capital", r["terminal_capital"], path[-1]["next_capital"])
    audit.check("terminal_carbon", r["terminal_carbon"], path[-1]["next_carbon"])
    audit.check(
        "cumulative_emissions", r["cumulative_emissions"], sum(z["total_emissions"] for z in path)
    )
    if r["annualized_growth"] <= -1:
        raise SpecError(
            "invalid_candidate",
            f"candidate.{audit.scope}.annualized_growth",
            "Growth must exceed -1.",
        )
    audit.check(
        "growth",
        (1 + r["annualized_growth"]) ** (d.periods - 1),
        path[-1]["real_gdp"] / path[0]["real_gdp"],
    )
    for h in m.population:
        total = _ZERO
        for z in reversed(path):
            total = total * _dec(d.discount) + z["welfare"][h]
        audit.check(f"discounting.{h}", r["discounted_welfare"][h], total, _ONE)


def _audit_changes(m, audit, pair):
    def delta(key, value, old, new):
        floor = max(abs(old), abs(new), _ONE) if m.carbon_tax else _ZERO
        audit.check(key, value, new - old, floor)

    def welfare(old, new, change, key, weight):
        for h in m.population:
            gain = change["delta_" + key][h]
            delta(f"delta_{key}.{h}", gain, old[key][h], new[key][h])
            cev = change["consumption_equivalent"][h]
            if cev <= -1:
                raise SpecError(
                    "invalid_candidate",
                    f"candidate.{audit.scope}.consumption_equivalent.{h}",
                    "Consumption-equivalent change must exceed -1.",
                )
            audit.check(
                f"consumption_equivalent.{h}",
                (1 + cev).ln() * weight,
                gain,
                _ONE if m.carbon_tax else _ZERO,
            )

    old, new = pair["baseline"]["static"], pair["policy"]["static"]
    diff = pair["comparison"]["static"]
    audit.scope = "comparison.static"
    for f in m.base.firms:
        delta(
            f"delta_output.{f.id}",
            diff["delta_output"][f.id],
            old["firms"][f.id]["output"],
            new["firms"][f.id]["output"],
        )
    delta(
        "delta_emissions", diff["delta_emissions"], old["total_emissions"], new["total_emissions"]
    )
    welfare(old, new, diff, "welfare", _ONE)
    d = m.transition
    if d:
        old, new = pair["baseline"]["summary"], pair["policy"]["summary"]
        diff = pair["comparison"]["transition"]
        audit.scope = "comparison.transition"
        for k in _TOTALS:
            delta("delta_" + k, diff["delta_" + k], old[k], new[k])
        weight = _dec(sum(d.discount**t for t in range(d.periods)))
        welfare(old, new, diff, "discounted_welfare", weight)


def verify(m: Economy, candidate: dict):
    """Check both regimes, terminal stocks and reported changes from published levels."""
    with localcontext(_CONTEXT):
        pair = _read(candidate, _shape(m), "candidate")
        audit = _Audit()
        for name, tax in (("baseline", Fraction()), ("policy", m.carbon_tax)):
            case = pair[name]
            audit.scope = f"{name}.static"
            _audit_spot(m, audit, tax, case["static"])
            if m.transition:
                previous = None
                for t, z in enumerate(case["path"]):
                    audit.scope = f"{name}.path[{t}]"
                    _audit_spot(m, audit, tax, z, t, previous)
                    previous = z
                audit.scope = f"{name}.summary"
                _audit_summary(m, audit, case)
        _audit_changes(m, audit, pair)
        return audit.result()


def solve(m: Economy):
    """Compare the same original network with zero and positive specific taxes."""
    try:
        with localcontext(_CONTEXT):
            baseline = _regime(m, Fraction())
            policy = _regime(m, m.carbon_tax)
            candidate = _publish(
                {
                    "baseline": baseline,
                    "policy": policy,
                    "comparison": _compare(m, baseline, policy),
                }
            )
            checks = verify(m, candidate)
    except SpecError:
        raise
    except (ArithmeticError, ValueError) as exc:
        raise _range_error() from exc
    if not checks["valid"]:
        raise SpecError(
            "numeric_range",
            "model",
            f"Cannot verify the published levels at {checks['violations'][0]}.",
        )
    return {"status": "verified", "converged": True, "candidate": candidate, "checks": checks}
