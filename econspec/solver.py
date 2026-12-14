"""Exact competitive exchange with positive Cobb–Douglas expenditure shares.

All vectors use the order in Economy.goods. Rows of an allocation follow
Economy.agents. The public JSON representation uses names and rational strings.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .model import Economy, SpecError

Vector = tuple[Fraction, ...]
Matrix = tuple[Vector, ...]


def _render(value: Fraction) -> str:
    try:
        return str(value)
    except ValueError as exc:
        # A malformed candidate can have many large, coprime denominators.
        # Keep Python's integer conversion limit in effect.
        raise SpecError(
            "result_too_large",
            "result",
            "An exact result exceeds the integer text limit. Use smaller denominators.",
        ) from exc


def _by_good(model: Economy, values: Vector) -> dict[str, str]:
    return dict(zip(model.goods, map(_render, values), strict=True))


def _dot(left: Vector, right: Vector) -> Fraction:
    return sum((a * b for a, b in zip(left, right, strict=True)), Fraction())


def _price_system(model: Economy) -> tuple[Vector, Matrix, Matrix, Vector]:
    """Return supplies, full clearing matrix, normalized matrix and RHS.

    Multiplying market g's clearing equation by its positive price gives
    p[g] * supply[g] = sum_i share[i,g] * dot(p, endowment[i]).
    Hence C[g,k] = δ[g,k] supply[g] - sum_i share[i,g] endowment[i,k].
    Columns sum to zero because each consumer spends their full income.
    """
    indices = range(len(model.goods))
    supply = tuple(sum(a.endowment[g] for a in model.agents) for g in indices)
    clearing = tuple(
        tuple(
            (supply[g] if g == k else Fraction())
            - sum(a.shares[g] * a.endowment[k] for a in model.agents)
            for k in indices
        )
        for g in indices
    )
    n = model.goods.index(model.numeraire)
    unit = tuple(Fraction(int(k == n)) for k in indices)
    matrix = clearing[:n] + (unit,) + clearing[n + 1 :]
    return supply, clearing, matrix, unit


def compile_model(model: Economy) -> dict:
    """Expose C p = 0 and the equivalent normalized system matrix @ p = rhs."""
    supply, clearing, matrix, rhs = _price_system(model)
    return {
        "goods": list(model.goods),
        "numeraire": model.numeraire,
        "supply": _by_good(model, supply),
        "market_matrix": [list(map(_render, row)) for row in clearing],
        "dropped_market": model.numeraire,
        "matrix": [list(map(_render, row)) for row in matrix],
        "rhs": list(map(_render, rhs)),
    }


def _solve_linear(matrix: Matrix, rhs: Vector) -> Vector:
    """Gaussian elimination over the rationals, with exact zero tests."""
    size = len(rhs)
    rows = [[*row, b] for row, b in zip(matrix, rhs, strict=True)]
    for k in range(size):
        pivot = next((i for i in range(k, size) if rows[i][k]), None)
        if pivot is None:
            raise SpecError(
                "singular_system",
                "model",
                "The normalized system is singular. Check positive shares and aggregate supplies.",
            )
        rows[k], rows[pivot] = rows[pivot], rows[k]
        for i in range(k + 1, size):
            factor = rows[i][k] / rows[k][k]
            if factor:
                for j in range(k, size + 1):
                    rows[i][j] -= factor * rows[k][j]

    prices = [Fraction()] * size
    for k in reversed(range(size)):
        known = sum(rows[k][j] * prices[j] for j in range(k + 1, size))
        prices[k] = (rows[k][-1] - known) / rows[k][k]
    return tuple(prices)


def _require_vector(values: Vector, size: int, path: str) -> None:
    if not isinstance(values, (tuple, list)) or len(values) != size:
        raise SpecError("invalid_shape", path, f"Supply one value per good ({size} values).")
    for k, value in enumerate(values):
        if not isinstance(value, (int, Fraction)) or isinstance(value, bool):
            raise SpecError(
                "invalid_number",
                f"{path}[{k}]",
                "Supply an int or Fraction for exact verification.",
            )


def verify_equilibrium(model: Economy, prices: Vector, allocations: Matrix) -> dict:
    """Test a candidate against the primitives, independent of the linear solver.

    Budget and share residuals are expenditure minus income and expenditure
    minus target spending, respectively. Market residuals are demand minus
    supply, including the numeraire. Walras' residual is the value of excess
    demand, which can vanish even when individual goods fail to clear.
    """
    _require_vector(prices, len(model.goods), "prices")
    if not isinstance(allocations, (tuple, list)) or len(allocations) != len(model.agents):
        raise SpecError("invalid_shape", "allocations", "Supply one bundle per agent.")

    budgets: dict[str, str] = {}
    shares: dict[str, dict[str, str]] = {}
    incomes_positive = allocations_positive = individual_valid = True
    for i, (agent, bundle) in enumerate(zip(model.agents, allocations, strict=True)):
        _require_vector(bundle, len(model.goods), f"allocations[{i}]")
        income = _dot(prices, agent.endowment)
        spending = tuple(p * x for p, x in zip(prices, bundle, strict=True))
        budget_gap = sum(spending) - income
        share_gaps = tuple(
            spent - alpha * income for spent, alpha in zip(spending, agent.shares, strict=True)
        )
        budgets[agent.id] = _render(budget_gap)
        shares[agent.id] = _by_good(model, share_gaps)
        incomes_positive &= income > 0
        allocations_positive &= all(x > 0 for x in bundle)
        individual_valid &= budget_gap == 0 and not any(share_gaps)

    excess = tuple(
        sum(x[g] - a.endowment[g] for x, a in zip(allocations, model.agents, strict=True))
        for g in range(len(model.goods))
    )
    markets = _by_good(model, excess)
    walras = _dot(prices, excess)
    normalization = prices[model.goods.index(model.numeraire)] - 1
    prices_positive = all(p > 0 for p in prices)
    return {
        "valid": (
            prices_positive
            and allocations_positive
            and incomes_positive
            and normalization == 0
            and individual_valid
            and not any(excess)
            and walras == 0
        ),
        "prices_positive": prices_positive,
        "allocations_positive": allocations_positive,
        "incomes_positive": incomes_positive,
        "numeraire_residual": _render(normalization),
        "budget_residuals": budgets,
        "share_residuals": shares,
        "market_residuals": markets,
        "walras_residual": _render(walras),
    }


@dataclass(frozen=True, slots=True)
class Solution:
    model: Economy
    prices: Vector
    allocations: Matrix
    incomes: Vector

    @property
    def checks(self) -> dict:
        return verify_equilibrium(self.model, self.prices, self.allocations)

    def to_dict(self) -> dict:
        agents = self.model.agents
        return {
            "prices": _by_good(self.model, self.prices),
            "allocations": {
                a.id: _by_good(self.model, x) for a, x in zip(agents, self.allocations, strict=True)
            },
            "incomes": {a.id: _render(y) for a, y in zip(agents, self.incomes, strict=True)},
            "checks": self.checks,
        }


def solve_equilibrium(model: Economy) -> Solution:
    """Solve for prices, recover individual demands and verify all markets."""
    _, _, matrix, rhs = _price_system(model)
    prices = _solve_linear(matrix, rhs)
    if any(p <= 0 for p in prices):
        raise SpecError(
            "nonpositive_price",
            "model",
            "An interior equilibrium requires positive prices. Check shares and supplies.",
        )
    incomes = tuple(_dot(prices, a.endowment) for a in model.agents)
    allocations = tuple(
        tuple(alpha * y / p for alpha, p in zip(a.shares, prices, strict=True))
        for a, y in zip(model.agents, incomes, strict=True)
    )
    result = Solution(model, prices, allocations, incomes)
    if not result.checks["valid"]:
        raise SpecError(
            "invalid_equilibrium",
            "model",
            "The computed solution failed exact verification. Check model inputs.",
        )
    return result
