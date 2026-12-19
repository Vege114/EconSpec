#!/usr/bin/env python3
"""Six independent economies. Keep rational quantities exact through all comparisons."""

import json
from decimal import Decimal, localcontext
from fractions import Fraction as F
from itertools import product
from math import isqrt


def verify(condition, message):
    if not condition:
        raise ArithmeticError(message)


def report(states, claims, assumptions, checks):
    values = {key + tag: float(value) for tag, state in states.items()
              for key, value in state.items()}
    return dict(values=values, claims=claims, assumptions=assumptions,
                status="solved", checks=checks)


def trade(endowments, shares, needs):
    """With y priced at one, allocate each budget after paying for required x."""
    surplus_x = [x - s for (x, _), s in zip(endowments, needs)]
    # Aggregate demand for x must equal aggregate endowment.
    numerator = sum(b * y for b, (_, y) in zip(shares, endowments))
    denominator = sum((1 - b) * dx for b, dx in zip(shares, surplus_x))
    verify(numerator > 0 and denominator > 0, "No positive clearing price")
    p = numerator / denominator
    allocation = []
    for (ex, ey), b, s in zip(endowments, shares, needs):
        income = p * ex + ey
        disposable = income - p * s
        x = s + b * disposable / p
        y = (1 - b) * disposable
        verify(x > s and y > 0, "Demand outside the utility domain")
        verify(p * x + y == income, "Household budget fails")
        verify(b * y == p * (1 - b) * (x - s), "Marginal rate of substitution fails")
        allocation.append((x, y))
    for good in (0, 1):
        verify(sum(z[good] for z in allocation) == sum(e[good] for e in endowments),
               "Exchange market fails to clear")
    return p, allocation


def exchange():
    states = {}
    for tag, transfer in (("0", F(0)), ("1", F(5, 4))):
        endowments = ((2, 7 + transfer), (8, 3 - transfer))
        p, ((xa, ya), (_, yb)) = trade(endowments, (F(2, 5), F(3, 4)), (0, 0))
        norm = p / (1 + p)
        verify(norm / (1 - norm) == p, "Price normalization fails")
        states[tag] = dict(p=p, norm=norm, xa=xa, yb=yb, ia=p * xa + ya)
    before, after = states["0"], states["1"]
    return report(
        states, [after["p"] > before["p"], after["xa"] > before["xa"]],
        ["The transfer redistributes y before trade and leaves aggregate supplies fixed.",
         "Each price-taking household spends its endowment value at its Cobb–Douglas shares.",
         "Income uses y as numeraire. The quantity comparison uses gross x consumption."],
        ["Verified both budgets, interior marginal conditions and both market balances.",
         "Checked that prices normalized to sum to one preserve the relative price."])


def production():
    states = {}
    for tag, labor, a in (("0", F(49, 9), F(18, 7)), ("1", F(9, 4), F(19, 5))):
        root = F(isqrt(labor.numerator), isqrt(labor.denominator))
        verify(root * root == labor and root > 0, "Labor must have a positive rational root")
        wage = a / (2 * root)
        output = a * root
        profit = output - wage * labor
        income = wage * labor + profit
        consumption = income
        verify(wage > 0 and (a / (2 * wage)) ** 2 == labor, "Labor demand differs from supply")
        verify(profit == output / 2 and consumption == output, "Profit or goods balance fails")
        states[tag] = dict(w=wage, y=output, profit=profit, income=income, c=consumption)
    return report(
        states, [states["1"][v] > states["0"][v] for v in ("w", "c")],
        ["The consumption good costs one. Inelastic labor supply fixes employment.",
         "The competitive firm pays the marginal product of labor.",
         "The household spends its wage income and all distributed profit on consumption."],
        ["Verified exact labor roots and the firm's optimal labor demand in both states.",
         "Checked the profit share implied by the technology and consumption market clearing."])


def market_power():
    states = {}
    costs = (F(1), F(1, 10))
    d1, d2 = (2 + 2 * k for k in costs)
    # The joint optimizer internalizes the price effect on the other firm's sales.
    for tag, cross in (("n", 1), ("j", 2)):
        det = d1 * d2 - cross ** 2
        verify(d1 > 0 and det > 0, "Negative marginal-profit Jacobian must be positive definite")
        q1, q2 = (d2 - cross) / det, (d1 - cross) / det
        total = q1 + q2
        price = 1 - total
        profits = []
        for q, k in zip((q1, q2), costs):
            affected_sales = q if tag == "n" else total
            verify(q > 0 and price - affected_sales == 2 * k * q,
                   "Interior profit condition fails")
            profits.append(price * q - k * q ** 2)
        joint = sum(profits)
        verify(joint == total * price - costs[0] * q1 ** 2 - costs[1] * q2 ** 2,
               "Industry profit accounting fails")
        states[tag] = dict(q1=q1, q2=q2, total=total, profit1=profits[0],
                           profit2=profits[1], joint=joint)
    n, j = states["n"], states["j"]
    return report(
        states, [all(n[q] > j[q] for q in ("q1", "q2")), n["profit1"] > j["profit1"]],
        ["Both firms face the same inverse demand and pay their own quadratic costs.",
         "Under n each takes the rival's quantity as fixed. Under j the firms maximize total profit.",
         "Firm 1 has higher costs at equal positive quantities. Operating profits exclude transfers."],
        ["Checked positive outputs, zero marginal profits for each objective and aggregate accounting.",
         "The two symmetric coefficient matrices are positive definite, giving unique interior solutions."])


def minimum_needs():
    states = {}
    for tag, sa in (("0", F(3, 2)), ("1", F(7, 2))):
        p, ((xa, ya), (xb, yb)) = trade(((2, 10), (8, 2)), (F(3, 5), F(1, 4)), (sa, F(1, 2)))
        states[tag] = dict(p=p, xa=xa, ya=ya, xb=xb, yb=yb)
    return report(
        states, [states["1"][v] > states["0"][v] for v in ("p", "xb")],
        ["Endowments stay fixed and households can exchange either good at a common relative price.",
         "Each allocates income remaining after required x at the stated shares. Reported x includes the requirement."],
        ["Verified x above each requirement, positive y, both marginal conditions, budgets and market balances."])


def entry():
    labor = 1973
    alpha, beta = F(16, 25), F(9, 25)
    sigma = F(7, 2)
    fixed, marginal, license_cost = F(9, 2) + F(5, 4), F(4, 5), F(11, 4)
    price = marginal * sigma / (sigma - 1)
    ces_power = sigma / (sigma - 1)
    states = {}
    utility_powers = {}
    for tag, overhead, fee in (("f", fixed, license_cost), ("r", fixed + license_cost, F(0))):
        output = (overhead + fee) / (price - marginal)
        sales = output * price
        # n * sales = beta * (labor + n * fee), since profits vanish.
        n = beta * labor / (sales - beta * fee)
        rebate = n * fee
        income = labor + rebate
        outside = alpha * income
        verify(min(price, output, n, outside) > 0, "Nonpositive entry allocation")
        verify(price * (1 - 1 / sigma) == marginal, "CES markup fails")
        verify(sales - marginal * output - overhead - fee == 0, "Entry profit is nonzero")
        verify(n * sales == beta * income and outside + n * sales == income,
               "Variety demand or household budget fails")
        verify(outside + n * (overhead + marginal * output) == labor, "Labor balance fails")
        # Symmetry gives Y = output * n^(sigma/(sigma - 1)). Raising utility
        # to power 125 clears all three exponents before taking logarithms.
        verify((125 * alpha, 125 * beta, 125 * beta * ces_power) == (80, 45, 63),
               "Utility exponents disagree")
        utility_powers[tag] = outside ** 80 * output ** 45 * n ** 63
        with localcontext() as context:
            context.prec = 60
            u = utility_powers[tag]
            welfare = (Decimal(u.numerator).ln() - Decimal(u.denominator).ln()) / 125
        states[tag] = dict(n=n, output=output, price=price, outside=outside, rebate=rebate, W=welfare)
    f, r = states["f"], states["r"]
    better = utility_powers["f"] > utility_powers["r"]
    verify(better == (f["W"] > r["W"]), "Log welfare and exact rankings disagree")
    return report(
        states, [f["n"] == r["n"], better],
        ["The wage and outside price are one. The household spends 9/25 of income on varieties.",
         "Symmetric atomistic firms face constant elasticity demand. Free entry sets profit to zero.",
         "The fee under f returns as household income. Its replacement under r uses labor.",
         "Unnormalised CES consumption equals one firm's output times n raised to 7/5."],
        ["Verified positive quantities, the CES markup, zero profit, expenditure shares and labor clearing.",
         "Compared log welfare numerically and checked its ranking with exact utility raised to power 125."])


def voluntary():
    states = {}
    weights = (F(1), F(2), F(1, 2))
    for transfer in (0, 2, 5):
        wealth = (9 - transfer, 6 + transfer, 2)
        solutions = []
        # Contributors consume G/a. Noncontributors consume their entire wealth.
        for active in product((False, True), repeat=3):
            indices = [i for i in range(3) if active[i]]
            G = F(1 + sum(wealth[i] for i in indices)) / (1 + sum(1 / weights[i] for i in indices))
            gifts = [w - G / a if on else F(0) for w, a, on in zip(wealth, weights, active)]
            if all((a * w > G) == on for w, a, on in zip(wealth, weights, active)):
                solutions.append((G, gifts))
        verify(len(solutions) == 1, "Expected one consistent contributor group")
        G, gifts = solutions[0]
        verify(G == 1 + sum(gifts), "Public good balance fails")
        for w, a, g in zip(wealth, weights, gifts):
            others = G - g
            best_reply = max(0, (a * w - others) / (1 + a))
            verify(0 <= g < w and g == best_reply, "Contribution fails feasibility or best response")
        states[str(transfer)] = dict(g1=gifts[0], g2=gifts[1], g3=gifts[2], G=G,
                                     c1=wealth[0] - gifts[0])
    return report(
        states, [states[tag]["G"] == states["0"]["G"] for tag in ("2", "5")],
        ["Each transfer starts from the original wealth vector and precedes simultaneous decisions.",
         "The public good includes one free unit. Each private unit contributed costs one unit of consumption.",
         "Each person maximizes own log utility holding others' contributions fixed."],
        ["Tested all eight contributor groups per state and found one consistent group in each.",
         "Checked individual feasibility, constrained best responses and the public good balance."])


if __name__ == "__main__":
    results = dict(E=exchange(), P=production(), Q=market_power(), S=minimum_needs(),
                   V=entry(), G=voluntary())
    print(json.dumps(results, ensure_ascii=False, allow_nan=False, indent=2))
