"""Competitive production with a single rival factor and y_f = A_f √L_f.

Use factor units for the linear solve.  A firm spends half its sales on
the factor and distributes the remainder to its owners.  Within an industry
sales are proportional to A_f².  This leaves only final-good sales as
unknowns.  The verification routine below uses none of these reductions.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction
from math import isfinite, isqrt
from typing import TYPE_CHECKING

from .model import SpecError, fields, rational
from .solver import Matrix, Vector, _render, _solve_linear

if TYPE_CHECKING:
    from .static_model import StaticEconomy


@dataclass(frozen=True)
class _System:
    goods: tuple[str, ...]
    productivity_squared: dict[str, Fraction]
    profit_shares: dict[str, dict[str, Fraction]]
    matrix: Matrix
    rhs: Vector


def _system(model: StaticEconomy) -> _System:
    """Solve (I - sharesᵀ × profit_shares / 2) sales = sharesᵀ × endowment.

    The nonnegative feedback matrix has column sums at most 1/2, so the
    inverse exists and is nonnegative. Positive sales still need checking,
    e.g. when a good's only buyers own firms with no external source of demand.
    """
    goods = tuple(g for g in model.goods if g != model.factor)
    industries = {g: [f for f in model.firms if f.output == g] for g in goods}
    squared = {g: sum(f.productivity**2 for f in industries[g]) for g in goods}
    shares = {
        h.id: {
            g: sum(f.owners[h.id] * f.productivity**2 for f in industries[g]) / squared[g]
            for g in goods
        }
        for h in model.households
    }
    matrix = tuple(
        tuple(
            Fraction(g == k) - sum(h.shares[g] * shares[h.id][k] for h in model.households) / 2
            for k in goods
        )
        for g in goods
    )
    rhs = tuple(
        sum(h.shares[g] * h.endowment[model.factor] for h in model.households) for g in goods
    )
    return _System(goods, squared, shares, matrix, rhs)


def revenue_system(model: StaticEconomy) -> dict:
    """Expose the exact reduced system and its coefficient sources."""
    system = _system(model)
    return {
        "unknown": "sales_in_factor_units",
        "goods": list(system.goods),
        "matrix": [list(map(_render, row)) for row in system.matrix],
        "rhs": list(map(_render, system.rhs)),
        "productivity_squared": {g: _render(x) for g, x in system.productivity_squared.items()},
        "profit_shares": {
            h: {g: _render(x) for g, x in row.items()} for h, row in system.profit_shares.items()
        },
        "dropped_market": model.factor,
    }


def _root(q: Fraction) -> str | float:
    """Render rational roots exactly, rounding only the final irrational quantity."""
    n, d = isqrt(q.numerator), isqrt(q.denominator)
    if n * n == q.numerator and d * d == q.denominator:
        return _render(Fraction(n, d))
    # Taking the square root *before* converting to binary64 avoids unnecessary
    # underflow or overflow when q lies outside binary64 range but √q does not.
    with localcontext() as ctx:
        ctx.prec = 40
        value = float((Decimal(q.numerator) / Decimal(q.denominator)).sqrt())
    if not isfinite(value) or value <= 0:
        raise SpecError("numeric_range", "model", "Rescale the units of goods or the factor.")
    return value


def solve(model: StaticEconomy) -> dict:
    system = _system(model)
    sales = dict(zip(system.goods, _solve_linear(system.matrix, system.rhs), strict=True))
    for g, revenue in sales.items():
        if revenue <= 0:
            raise SpecError(
                "zero_sales",
                f"model.goods[{model.goods.index(g)}]",
                f"No positive sales of {g!r}. Check buyers' endowments and profit ownership.",
            )
    # Squaring first keeps every intermediate value rational, including
    # relative prices whose individual wage-normalized prices are irrational.
    price_sq = {g: 2 * sales[g] / system.productivity_squared[g] for g in system.goods}
    price_sq[model.factor] = Fraction(1)
    scale_sq = price_sq[model.numeraire]
    prices = {g: _root(price_sq[g] / scale_sq) for g in model.goods}
    firms, inputs = {}, {}
    for firm in model.firms:
        a2 = firm.productivity**2
        used = a2 * price_sq[firm.output] / 4
        inputs[firm.id] = used
        firms[firm.id] = {
            "input": _render(used),
            "output": _root(a2 * used),
            "profit": _root(used**2 / scale_sq),
        }
    allocations, incomes = {}, {}
    for i, h in enumerate(model.households):
        income = h.endowment[model.factor] + sum(f.owners[h.id] * inputs[f.id] for f in model.firms)
        if income <= 0:
            raise SpecError(
                "zero_wealth", f"model.households[{i}]", f"{h.id!r} has no factor or profit income."
            )
        incomes[h.id] = _root(income**2 / scale_sq)
        allocations[h.id] = {
            g: _root((h.shares[g] * income) ** 2 / price_sq[g]) for g in model.goods
        }
    checks = verify(model, prices, allocations, firms)
    if not checks["valid"]:
        raise SpecError(
            "invalid_equilibrium", "model", "Production solution failed independent verification."
        )
    return {
        "prices": prices,
        "allocations": allocations,
        "incomes": incomes,
        "firms": firms,
        "arithmetic": "mixed" if checks["relative_tolerance"] else "exact",
        "checks": checks,
    }


def verify(model: StaticEconomy, prices: dict, allocations: dict, firms: dict) -> dict:
    """Check a candidate against the primitives, including the omitted factor market.

    With positive output the profit FOC is 2 w y = p A² and strict concavity
    makes it sufficient. Using y² = A² L and checking signs avoids taking
    roots of invalid candidates. Every residual is left side minus right side.
    """
    approximate = False

    def row(raw, keys, path):
        nonlocal approximate
        fields(raw, path, keys)
        approximate |= any(isinstance(x, (float, Decimal)) for x in raw.values())
        return {k: rational(raw[k], f"{path}.{k}", digits=4000) for k in keys}

    p = row(prices, model.goods, "prices")
    fields(allocations, "allocations", tuple(h.id for h in model.households))
    fields(firms, "firms", tuple(f.id for f in model.firms))
    bundles = {
        h.id: row(allocations[h.id], model.goods, f"allocations.{h.id}") for h in model.households
    }
    plans = {
        f.id: row(firms[f.id], ("input", "output", "profit"), f"firms.{f.id}") for f in model.firms
    }
    tolerance = Fraction(1, 10**12) if approximate else Fraction()
    balanced = True

    def gap(lhs, rhs):
        nonlocal balanced
        residual = lhs - rhs
        balanced &= abs(residual) <= tolerance * max(abs(lhs), abs(rhs))
        if not approximate:
            return _render(residual)
        try:
            return float(residual)
        except OverflowError as exc:
            raise SpecError("numeric_range", "candidate", "Use smaller candidate values.") from exc

    wage = p[model.factor]
    prices_positive = all(value > 0 for value in p.values())
    allocations_nonnegative = all(x >= 0 for bundle in bundles.values() for x in bundle.values())
    normalized = gap(p[model.numeraire], 1)
    firm_residuals = {}
    firm_positive = True
    for f in model.firms:
        plan = plans[f.id]
        used, output, profit = plan["input"], plan["output"], plan["profit"]
        firm_positive &= used > 0 and output > 0 and profit > 0
        firm_residuals[f.id] = {
            "technology": gap(output**2, f.productivity**2 * used),
            "optimality": gap(2 * wage * output, p[f.output] * f.productivity**2),
            "profit": gap(p[f.output] * output - wage * used, profit),
        }
    dividends, budgets, shares = {}, {}, {}
    incomes_positive = True
    for h in model.households:
        dividends[h.id] = sum(f.owners[h.id] * plans[f.id]["profit"] for f in model.firms)
        income = wage * h.endowment[model.factor] + dividends[h.id]
        incomes_positive &= income > 0
        spending = {g: p[g] * bundles[h.id][g] for g in model.goods}
        budgets[h.id] = gap(sum(spending.values()), income)
        shares[h.id] = {g: gap(spending[g], h.shares[g] * income) for g in model.goods}
    ownership = gap(sum(dividends.values()), sum(plan["profit"] for plan in plans.values()))
    markets = {}
    for g in model.goods:
        demand = sum(bundle[g] for bundle in bundles.values())
        if g == model.factor:
            demand += sum(plan["input"] for plan in plans.values())
        supply = sum(h.endowment[g] for h in model.households)
        supply += sum(plans[f.id]["output"] for f in model.firms if f.output == g)
        markets[g] = gap(demand, supply)
    return {
        "valid": balanced
        and prices_positive
        and allocations_nonnegative
        and firm_positive
        and incomes_positive,
        "relative_tolerance": float(tolerance),
        "prices_positive": prices_positive,
        "allocations_nonnegative": allocations_nonnegative,
        "firms_positive": firm_positive,
        "incomes_positive": incomes_positive,
        "numeraire_residual": normalized,
        "firm_residuals": firm_residuals,
        "ownership_residual": ownership,
        "budget_residuals": budgets,
        "share_residuals": shares,
        "market_residuals": markets,
    }
