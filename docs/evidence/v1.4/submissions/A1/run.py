#!/usr/bin/env python3
"""Solve the six economies with rational arithmetic up to the welfare logarithm."""

import json
from decimal import Decimal, localcontext
from fractions import Fraction as F
from itertools import product
from math import isqrt


def check(condition, description):
    if not condition:
        raise ArithmeticError(description)


def report(states, claims, assumptions, checks):
    values = {
        f"{name}{suffix}": float(value)
        for suffix, row in states.items()
        for name, value in row.items()
    }
    return dict(values=values, claims=claims, assumptions=assumptions,
                status="solved", checks=checks)


def trade(endowments, shares, needs):
    """Clear the market for x after reserving each household's required x."""
    households = list(zip(endowments, shares, needs))
    # Sum of desired purchases of x in excess of endowments is num/p - den.
    num = sum(b * ey for (ex, ey), b, s in households)
    den = sum((1 - b) * (ex - s) for (ex, ey), b, s in households)
    check(num > 0 and den > 0, "positive clearing price")
    p = num / den
    purchases = []
    for (ex, ey), b, s in households:
        income = p * ex + ey
        residual = income - p * s
        x, y = s + b * residual / p, (1 - b) * residual
        check(x > s and y > 0, "interior consumption")
        check(p * x + y == income, "household budget")
        check(b * y == p * (1 - b) * (x - s), "marginal rate of substitution")
        purchases.append((x, y))
    for k in (0, 1):
        check(sum(c[k] for c in purchases) == sum(e[k] for e in endowments),
              "goods market clearing")
    return p, purchases[0], purchases[1]


def exchange():
    rows = {}
    for state, transfer in enumerate((F(0), F(5, 4))):
        endowments = ((2, 7 + transfer), (8, 3 - transfer))
        p, (xa, _), (_, yb) = trade(endowments, (F(2, 5), F(3, 4)), (0, 0))
        norm = p / (1 + p)
        check(norm / (1 - norm) == p, "price normalization")
        rows[state] = dict(p=p, norm=norm, xa=xa, yb=yb, ia=2 * p + 7 + transfer)
    return report(
        rows, [rows[1][k] > rows[0][k] for k in ("p", "xa")],
        ["The transfer changes endowments before trade. Income is valued at (p, 1).",
         "Households spend shares 2/5 and 3/4 on x. The consumption comparison uses gross x."],
        ["Checked each budget, interior optimality, both goods markets and the normalized price ratio in both states."])


def production():
    rows = {}
    for state, (labor, a) in enumerate(((F(49, 9), F(18, 7)), (F(9, 4), F(19, 5)))):
        root = F(isqrt(labor.numerator), isqrt(labor.denominator))
        check(root * root == labor, "exact square root")
        wage = a / (2 * root)
        demand = (a / (2 * wage)) ** 2
        output = a * root
        profit = output - wage * demand
        income = wage * labor + profit
        consumption = income
        check(wage > 0 and demand == labor, "firm labor demand and full employment")
        check(2 * profit == output and consumption == output, "dividends and goods market")
        rows[state] = dict(w=wage, y=output, profit=profit, income=income, c=consumption)
    return report(
        rows, [rows[1][k] > rows[0][k] for k in ("w", "c")],
        ["With output price one, the firm hires until marginal product equals the wage.",
         "The household supplies its full labor endowment and spends wages and all dividends on consumption."],
        ["Checked exact square roots, labor demand, the profit share and consumption market clearing."])


def market_power():
    costs = (F(1), F(1, 10))
    d1, d2 = (2 * (1 + k) for k in costs)
    rows = {}
    # Each first-order condition has RHS one. Joint choice internalizes
    # the price effect on the other firm's sales, doubling the cross term.
    for mode, cross in (("n", 1), ("j", 2)):
        determinant = d1 * d2 - cross ** 2
        check(d1 > 0 and determinant > 0, "positive definite coefficient matrix")
        q1, q2 = (d2 - cross) / determinant, (d1 - cross) / determinant
        total = q1 + q2
        price = 1 - total
        check(min(q1, q2) > 0, "interior quantities")
        for q, other, k in ((q1, q2, costs[0]), (q2, q1, costs[1])):
            if mode == "n":
                check(q == max(0, (1 - other) / (2 * (1 + k))), "best response")
            else:
                check(price - total == 2 * k * q, "joint marginal revenue and cost")
        pi1 = price * q1 - costs[0] * q1 ** 2
        pi2 = price * q2 - costs[1] * q2 ** 2
        rows[mode] = dict(q1=q1, q2=q2, total=total, profit1=pi1,
                          profit2=pi2, joint=pi1 + pi2)
    n, j = rows["n"], rows["j"]
    check(j["joint"] >= n["joint"], "joint objective comparison")
    return report(
        rows, [all(n[k] > j[k] for k in ("q1", "q2")), n["profit1"] > j["profit1"]],
        ["Under n each firm best responds to the other quantity. Under j both quantities maximize total profit.",
         "Each firm receives market revenue less its own quadratic cost, before side payments. Firm 1 has higher cost."],
        ["Checked positive quantities, Cournot best responses, joint marginal conditions and the total profit ranking.",
         "The two first-order coefficient matrices are positive definite, giving unique solutions under nonnegativity."])


def minimum_needs():
    rows = {}
    for state, sa in enumerate((F(3, 2), F(7, 2))):
        p, (xa, ya), (xb, yb) = trade(((2, 10), (8, 2)), (F(3, 5), F(1, 4)),
                                      (sa, F(1, 2)))
        rows[state] = dict(p=p, xa=xa, ya=ya, xb=xb, yb=yb)
    return report(
        rows, [rows[1][k] > rows[0][k] for k in ("p", "xb")],
        ["Endowments stay fixed. Each household first budgets p times its required x.",
         "Shares 3/5 and 1/4 apply to spending beyond requirements. Reported x includes required units."],
        ["Checked x above needs, positive y, household budgets, marginal rates of substitution and both markets."])


def entry():
    labor, sigma, marginal = F(1973), F(7, 2), F(4, 5)
    share = F(9, 25)
    charge = F(11, 4)
    rows, powers = {}, {}
    # Under symmetry Y = output * n^(sigma/(sigma-1)). With these
    # parameters U^125 is an exact rational, so welfare can be ranked exactly.
    variety_exponent = share * sigma / (sigma - 1)
    scale = 125
    exponents = [scale * f for f in (1 - share, share, variety_exponent)]
    check(all(e.denominator == 1 for e in exponents), "integer utility powers")
    a, b, d = map(int, exponents)
    for rule, fee in (("f", charge), ("r", F(0))):
        fixed_labor = F(9, 2) + F(5, 4) + (charge - fee)
        price = marginal * sigma / (sigma - 1)
        output = (fixed_labor + fee) / (price - marginal)
        sales = price * output
        # n * sales = share * (labor + n * fee).
        n = share * labor / (sales - share * fee)
        rebate = fee * n
        income = labor + rebate
        outside = (1 - share) * income
        check(n > 0 and output > 0 and outside > 0, "positive symmetric allocation")
        check((price - marginal) * sigma == price, "CES pricing")
        check(sales == fixed_labor + marginal * output + fee, "free entry")
        check(outside + sales * n == income, "household spending")
        check(outside + n * (fixed_labor + marginal * output) == labor, "labor balance")
        powers[rule] = outside ** a * output ** b * n ** d
        with localcontext() as ctx:
            ctx.prec = 90
            u = powers[rule]
            welfare = (Decimal(u.numerator).ln() - Decimal(u.denominator).ln()) / scale
        rows[rule] = dict(n=n, output=output, price=price, outside=outside,
                          rebate=rebate, W=welfare)
    return report(
        rows, [rows["f"]["n"] == rows["r"]["n"], powers["f"] > powers["r"]],
        ["Wage and outside price are one. Atomistic firms face elasticity 7/2 and earn zero profit under free entry.",
         "Only the fee is rebated. Under r the replacement cost uses labor. The household spends 9/25 of income on varieties.",
         "With continuous mass n the unnormalised CES index is output times n^(7/5). Welfare is log utility."],
        ["Checked positivity, CES markup, zero profit, household spending and labor clearing for each rule.",
         "Compared exact rational U^125. Evaluated log welfare with 90-digit decimal precision before JSON conversion."])


def contributions():
    weights = (F(1), F(2), F(1, 2))
    rows = {}
    for transfer in (0, 2, 5):
        wealth = (F(9 - transfer), F(6 + transfer), F(2))
        solutions = []
        for active in product((False, True), repeat=3):
            # Active agents keep G/a_i. Substitute into the public good identity.
            numerator = 1 + sum(w for w, on in zip(wealth, active) if on)
            denominator = 1 + sum((1 / a for a, on in zip(weights, active) if on), F(0))
            total = numerator / denominator
            gifts = tuple(w - total / a if on else F(0)
                          for w, a, on in zip(wealth, weights, active))
            if any((on and g <= 0) or g >= w for g, w, on in zip(gifts, wealth, active)):
                continue
            if any(a * w > total for w, a, on in zip(wealth, weights, active) if not on):
                continue
            check(total == 1 + sum(gifts), "public resource identity")
            for g, w, a in zip(gifts, wealth, weights):
                others = total - g
                check(g == max(0, (a * w - others) / (1 + a)), "individual best response")
            solutions.append(dict(g1=gifts[0], g2=gifts[1], g3=gifts[2],
                                  G=total, c1=wealth[0] - gifts[0]))
        check(len(solutions) == 1, "unique consistent contributor set")
        rows[transfer] = solutions[0]
    return report(
        rows, [rows[t]["G"] == rows[0]["G"] for t in (2, 5)],
        ["Each transfer starts from original wealth. One public unit is free.",
         "Agents best respond simultaneously, keeping private consumption positive. Noncontributors can choose zero."],
        ["Enumerated all eight contributor sets per state. Exactly one passed the interior and corner conditions.",
         "Verified the public good identity and all three constrained best responses."])


if __name__ == "__main__":
    results = {"E": exchange(), "P": production(), "Q": market_power(),
               "S": minimum_needs(), "V": entry(), "G": contributions()}
    print(json.dumps(results, allow_nan=False, indent=2))
