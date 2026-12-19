"""Direct competitive-equilibrium calculations, Python 3.11 standard library."""

import argparse
import json
from fractions import Fraction as F
from math import isclose, isfinite, sqrt


def number(value):
    # Parse decimal literals and strings such as "1/3" as rational numbers.
    try:
        return F(str(value))
    except (ValueError, ZeroDivisionError) as exc:
        raise ValueError(f"expected finite number or fraction, got {value!r}") from exc


def vector(values, size, *, positive=False, unit=False, name="vector"):
    if not isinstance(values, (list, tuple)) or len(values) != size:
        raise ValueError(f"{name} needs {size} entries")
    out = tuple(map(number, values))
    if any(x < 0 or (positive and x == 0) for x in out):
        raise ValueError(f"{name} must be {'positive' if positive else 'nonnegative'}")
    if unit and sum(out) != 1:
        raise ValueError(f"{name} must sum to one")
    return out


def pair(rows, n, **rules):
    if not isinstance(rows, (list, tuple)) or len(rows) != 2:
        raise ValueError("expected two rows")
    return tuple(vector(row, n, **rules) for row in rows)


def dot(x, y):
    return sum(a * b for a, b in zip(x, y, strict=True))


def verify(**groups):
    # All residuals are in the reported quantity or price units.
    out = {key: list(map(float, values)) for key, values in groups.items()}
    err = max(abs(e) for values in out.values() for e in values)
    if not all(isfinite(e) for values in out.values() for e in values) or err > 1e-9:
        raise ArithmeticError(f"equilibrium check failed: {out}")
    return dict(out, max_abs_error=err)


def household_checks(prices, incomes, bundles, shares):
    # p_j x_ij = alpha_ij M_i, including zero expenditure for a zero weight.
    mrs = []
    for x, row in zip(bundles, shares):
        if any((q <= 0 if u > 0 else q != 0) for q, u in zip(x, row)):
            raise ArithmeticError("invalid consumption for utility weights")
        # Positive-weight goods must have equal marginal log utility per dollar.
        mu = [u / (p * q) for p, q, u in zip(prices, x, row) if u > 0]
        mrs.extend(v - mu[0] for v in mu[1:])
    return {
        "budgets": [dot(prices, x) - m for x, m in zip(bundles, incomes)],
        "marginal_utilities_per_dollar": mrs,
        "demand_optimality": [
            p * q - a * m
            for x, m, row in zip(bundles, incomes, shares)
            for p, q, a in zip(prices, x, row)
        ],
    }


def household(m, x):
    return {"income": float(m), "consumption": list(map(float, x))}


def exchange(endowments, weights, names=("1", "2")):
    """Two households with strictly positive CD weights. Last price fixed at 1."""
    if not isinstance(endowments, (list, tuple)) or not endowments:
        raise ValueError("missing endowments")
    if not isinstance(endowments[0], (list, tuple)) or not endowments[0]:
        raise ValueError("missing goods")
    n = len(endowments[0])
    e = pair(endowments, n, name="endowments")
    w = pair(weights, n, positive=True, name="utility weights")
    a, b = (tuple(x / sum(row) for x in row) for row in w)
    total = [x + y for x, y in zip(*e)]
    if min(total) == 0 or min(map(sum, e)) == 0:
        raise ValueError("each good and each household needs positive total endowment")
    # Sum the values of each household's endowments using clearing prices.
    # M1/M2 = sum_j (e1j/Ej) b_j / sum_j (e2j/Ej) a_j.
    s = [x / q for x, q in zip(e[0], total)]
    ratio = dot(s, b) / dot([1 - z for z in s], a)
    raw = [(ratio * u + v) / q for u, v, q in zip(a, b, total)]
    prices = [z / raw[-1] for z in raw]
    incomes = [dot(prices, row) for row in e]
    bundles = [[m * t / p for t, p in zip(row, prices)] for row, m in zip((a, b), incomes)]
    checks = verify(
        markets=[x + y - q for (x, y), q in zip(zip(*bundles), total)],
        **household_checks(prices, incomes, bundles, (a, b)),
    )
    return {
        "prices": list(map(float, prices)),
        "prices_sum_one": [float(p / sum(prices)) for p in prices],
        "households": {k: household(m, x) for k, m, x in zip(names, incomes, bundles)},
        "checks": checks,
    }


def three(endowments=((1, 2, 0), (1, 0, 2)), u0=((2, 1, 1), (2, 1, 1)), u2=((2, 1, 1), (1, 1, 1))):
    e = pair(endowments, 3, name="endowments")
    return {"u0": exchange(e, u0), "u2": exchange(e, u2)}


def production(
    time=(6, 4),
    shares=(("1/4", "1/2", "1/4"), (0, "1/4", "3/4")),
    productivity=(2, 3),
    owners=(("1/3", "2/3"), (0, 1)),
):
    """Firms ordered food, clothing. Each ownership row lists a's and b's shares."""
    T = vector(time, 2, positive=True, name="time")
    alpha = pair(shares, 3, unit=True, name="household shares")
    A = vector(productivity, 2, positive=True, name="productivity")
    theta = pair(owners, 2, unit=True, name="profit shares")
    if any(min(row[1:]) == 0 for row in alpha):
        raise ValueError("both goods must have positive utility weights")
    # With wage 1, profit_j = L_j, p_j Y_j = 2 L_j.
    # Thus (2 I - B theta') L = B T, where B[j,i] is i's share for good j.
    B = list(zip(*(row[1:] for row in alpha)))
    (a, b), (c, d) = [[2 * (j == k) - dot(B[j], theta[k]) for k in range(2)] for j in range(2)]
    r, s = [dot(row, T) for row in B]
    det = a * d - b * c
    if not det:
        raise ValueError("singular labor-demand equations")
    L = [(r * d - b * s) / det, (a * s - c * r) / det]
    if min(L) <= 0:
        raise ValueError("both firms need positive labor")
    Y = [v * sqrt(q) for v, q in zip(A, L)]
    prices = [1.0] + [2 * sqrt(q) / v for q, v in zip(L, A)]
    profits = [p * y - q for p, y, q in zip(prices[1:], Y, L)]
    dividends = [dot(row, profits) for row in zip(*theta)]
    incomes = [t + z for t, z in zip(T, dividends)]
    X = [[m * u / p for u, p in zip(row, prices)] for m, row in zip(incomes, alpha)]
    if any(x[0] > t + 1e-12 for x, t in zip(X, T)):
        raise ValueError("leisure cap binds; this solver assumes no binding upper cap")
    labor = [float(t) - x[0] for t, x in zip(T, X)]
    checks = verify(
        markets=[sum(labor) - sum(L)] + [sum(col) - y for col, y in zip(list(zip(*X))[1:], Y)],
        cash_budgets=[dot(prices[1:], x[1:]) - l - z for x, l, z in zip(X, labor, dividends)],
        firms=[p * v / (2 * sqrt(q)) - 1 for p, v, q in zip(prices[1:], A, L)],
        profit_identity=[z - q for z, q in zip(profits, L)],
        dividends=[sum(dividends) - sum(profits)],
        **household_checks(prices, incomes, X, alpha),
    )
    households = {
        k: dict(household(m, x), labor=l, dividend=z, cash_income=l + z)
        for k, m, x, l, z in zip(("a", "b"), incomes, X, labor, dividends)
    }
    firms = {
        k: {"labor": float(q), "output": y, "profit": z}
        for k, q, y, z in zip(("food", "clothing"), L, Y, profits)
    }
    return {"prices": prices, "households": households, "firms": firms, "checks": checks}


def transfer(endowments=((5, 5), (5, 5)), shares=(("0.7", "0.3"), ("0.3", "0.7")), amount=2):
    e = pair(endowments, 2, name="endowments")
    a = pair(shares, 2, positive=True, unit=True, name="household shares")
    t = number(amount)
    if not 0 <= t <= e[1][1]:
        raise ValueError("transfer must lie between zero and B's y endowment")
    after = ((e[0][0], e[0][1] + t), (e[1][0], e[1][1] - t))
    return {
        k: dict(exchange(g, a, ("A", "B")), endowments=[list(map(float, h)) for h in g])
        for k, g in (("before", e), ("after", after))
    }


def test():
    tests = []

    def close(name, actual, expected):
        if not all(
            isclose(u, v, rel_tol=1e-12, abs_tol=1e-12)
            for u, v in zip(actual, expected, strict=True)
        ):
            raise AssertionError(f"{name}: {actual} != {expected}")
        tests.append(name)

    def rejects(name, f, **kw):
        try:
            f(**kw)
        except ValueError:
            tests.append(name)
        else:
            raise AssertionError(f"failed to reject {name}")

    q1 = three()
    close("u0 prices", q1["u0"]["prices"], [2, 1, 1])
    close("u2 prices", q1["u2"]["prices"], [10 / 7, 1, 1])
    close("u2 second bundle", q1["u2"]["households"]["2"]["consumption"], [4 / 5, 8 / 7, 8 / 7])
    q2 = production()
    close("firm labor", [z["labor"] for z in q2["firms"].values()], [98 / 31, 472 / 93])
    close("full income", [z["income"] for z in q2["households"].values()], [656 / 93, 1040 / 93])
    close("leisure", [z["consumption"][0] for z in q2["households"].values()], [164 / 93, 0])
    q3 = transfer()
    close("before prices", q3["before"]["prices"], [1, 1])
    close("after prices", q3["after"]["prices"], [29 / 25, 1])
    close("A after", q3["after"]["households"]["A"]["consumption"], [224 / 29, 96 / 25])
    close("zero transfer", transfer(amount=0)["after"]["prices"], [1, 1])
    close("full y transfer", transfer(amount=5)["after"]["prices"], [7 / 5, 1])
    rejects("negative endowment", three, endowments=((1, 2, -1), (1, 0, 2)))
    rejects("bad profit shares", production, owners=(("1/3", "1/3"), (0, 1)))
    rejects("excess transfer", transfer, amount=6)
    rejects("negative transfer", transfer, amount=-1)
    return {"passed": len(tests), "tests": tests}


def main(argv=None):
    tasks = {"three": three, "production": production, "transfer": transfer, "test": test}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=["all", *tasks], nargs="?", default="all")
    parser.add_argument("--params", default="{}", help="JSON object of keyword arguments")
    args = parser.parse_args(argv)
    try:
        params = json.loads(args.params, parse_float=str)
        if not isinstance(params, dict):
            raise TypeError("--params requires a JSON object")
        if args.task == "all":
            if params:
                raise ValueError("choose one task when supplying parameters")
            data = {key: tasks[key]() for key in ("three", "production", "transfer")}
        else:
            data = tasks[args.task](**params)
        return json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2)
    except (ValueError, TypeError, ArithmeticError) as exc:
        parser.exit(2, json.dumps({"error": str(exc)}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    print(main())
