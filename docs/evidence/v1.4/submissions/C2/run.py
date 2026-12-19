#!/usr/bin/env python3
"""Solve the local EconSpec models and audit their allocations independently.

For numerical candidates, reconstruct small rational witnesses from EconSpec's
values. Only report witnesses that pass the original economic conditions with
exact arithmetic. The CES index, aggregate and log utility are checked numerically.
"""

import json
from fractions import Fraction as F
from math import isclose, log
from pathlib import Path

from econspec import call_tool


def load(name):
    return json.loads(Path(f"{name}.json").read_text(encoding="utf-8"))


def require(condition, description):
    if not condition:
        raise ValueError(description)


def checked_certificate(args, solution, theorem):
    proof = call_tool("check_certificate", args)
    require(proof["status"] == "checked" and proof["theorem"] == theorem,
            "Lean certificate or theorem mismatch")
    require(proof["solution"] == solution and
            proof["evidence"] == {"calculation": "verified", "theorem": "proved"},
            "Proof does not certify the reported equilibrium")
    allowed = {"propext", "Classical.choice", "Quot.sound"}
    require({"checked", "quantities", "coefficients", theorem} <= proof["axioms"].keys()
            and all(set(a) <= allowed for a in proof["axioms"].values()), "Axiom audit")
    return proof["binding"]


def rational(x):
    """Propose a rational witness near a numerical component, subject to exact checks below."""
    y = F(x).limit_denominator(10_000)
    require(abs(F(x) - y) < F(1, 10**10), "No nearby rational witness")
    return y


def system(name):
    args = {"model": load(name)}
    result = call_tool("solve_equilibrium", args)
    require(result["converged"] and result["status"] == "candidate"
            and result["checks"]["valid"], f"Invalid or ambiguous candidate for {name}")
    candidate = result["candidate"]
    require(call_tool("verify_system", {**args, "candidate": candidate})["valid"],
            f"System verification failed for {name}")
    return {k: rational(x) for k, x in candidate["values"].items()}


def report(states, claims, assumptions, checks):
    return {
        "values": {name + suffix: float(x) for suffix, state in states.items()
                   for name, x in state.items()},
        "claims": claims, "assumptions": assumptions, "status": "solved", "checks": checks,
    }


def exchange():
    args = load("E")
    result = call_tool("counterfactual", args)
    binding = checked_certificate(args, result, "EconSpec.certify")
    require(binding == {"a": "A", "b": "B", "x": "x", "y": "y"}, "Transfer binding")
    states = {}
    for suffix, key, transfer in (("0", "baseline", F(0)), ("1", "after", F(5, 4))):
        r = result[key]
        p = F(r["prices"]["x"])
        require(r["checks"]["valid"] and p > 0 and F(r["prices"]["y"]) == 1, "Prices")
        x, y = {}, {}
        for person, share, ex, ey in (("A", F(2, 5), 2, 7 + transfer),
                                      ("B", F(3, 4), 8, 3 - transfer)):
            x[person], y[person] = (F(r["allocations"][person][g]) for g in ("x", "y"))
            income = F(r["incomes"][person])
            require(p * ex + ey == income == p * x[person] + y[person], "Exchange budget")
            require(min(x[person], y[person]) > 0 and
                    share * y[person] == (1 - share) * p * x[person], "Exchange tangency")
        require(sum(x.values()) == sum(y.values()) == 10, "Both exchange markets")
        norm = p / (p + 1)
        require(0 < norm < 1 and norm / (1 - norm) == p, "Price normalization")
        states[suffix] = dict(p=p, norm=norm, xa=x["A"], yb=y["B"], ia=F(r["incomes"]["A"]))
    a, b = states["0"], states["1"]
    return report(states, [b["p"] > a["p"], b["xa"] > a["xa"]], [
        "A and B take prices as given, with y priced at one and Cobb–Douglas x shares 2/5 and 3/4.",
        "Endowments start at (2,7) and (8,3). B gives A 5/4 of y before trade only in state 1.",
    ], [
        "Exact budgets, marginal rates of substitution and both market totals verify each allocation. Rescaling both prices preserves their ratio.",
        "Lean checked EconSpec.certify and its axiom report for both unique rational equilibria, the transfer effect, compiled coefficients, incomes and demands.",
        "Python compares gross x consumption and computes the price normalization. These steps and the Python implementation are outside the Lean proof.",
    ])


def production():
    states = {}
    for suffix, L, a in (("0", F(49, 9), F(18, 7)), ("1", F(9, 4), F(19, 5))):
        args = {"model": load("P" + suffix)}
        r = call_tool("solve_equilibrium", args)
        binding = checked_certificate(args, r, "EconSpec.Production.certify")
        require(binding["household"] == "worker" and binding["firm"] == "producer"
                and binding["factor"] == "labor" and binding["numeraire"] == "good"
                and F(binding["productivity"]) == a and F(binding["endowment"]) == L,
                "Production binding")
        require(r["checks"]["valid"] and r["arithmetic"] == "exact", "Production candidate")
        w, unit = (F(r["prices"][g]) for g in ("labor", "good"))
        h, y, profit = (F(r["firms"]["producer"][k]) for k in ("input", "output", "profit"))
        leisure, c = (F(r["allocations"]["worker"][g]) for g in ("labor", "good"))
        income = F(r["incomes"]["worker"])
        require(w > 0 and unit == 1 and h == L and leisure == 0 and y == c > 0, "Markets")
        require(y**2 == a**2 * h and 2 * w * h == y, "Technology and marginal product")
        require(profit == y - w * h and income == w * L + profit == c, "Profit and budget")
        states[suffix] = dict(w=w, y=y, profit=profit, income=income, c=c)
    a, b = states["0"], states["1"]
    return report(states, [b["w"] > a["w"], b["c"] > a["c"]], [
        "The household supplies all labor, owns the entire firm and values only the good priced at one.",
        "The price-taking firm produces a sqrt(h). Labor and productivity are (49/9,18/7) and (9/4,19/5).",
    ], [
        "Exact substitution verifies output, wage equal to marginal product, profits, full dividend income, budget exhaustion and both markets.",
        "Lean checked EconSpec.Production.certify and its axioms in each state, covering rational optimality, market clearing, compiled equations and uniqueness.",
        "The cross-state wage and consumption comparisons use exact Python fractions outside the Lean proofs.",
    ])


def market_power():
    states = {}
    costs = (F(1), F(1, 10))
    for suffix in ("n", "j"):
        v = system("Q" + suffix)
        q = v["q1"], v["q2"]
        price = v.pop("price")
        require(v["total"] == sum(q) and price == 1 - sum(q), "Quantity and demand")
        for i, (x, cost) in enumerate(zip(q, costs), 1):
            marginal = price - (x if suffix == "n" else sum(q)) - 2 * cost * x
            require(x >= 0 and marginal <= 0 and x * marginal == 0, "Quantity optimum")
            require(v[f"profit{i}"] == price * x - cost * x**2, "Operating profit")
        require(v["joint"] == v["profit1"] + v["profit2"], "Industry profit")
        # Negative of the marginal-profit Jacobian, symmetric in each regime.
        d1, d2 = (2 + 2 * k for k in costs)
        cross = 1 if suffix == "n" else 2
        require(d1 > 0 and d1 * d2 > cross**2, "Strict concavity of the potential")
        states[suffix] = v
    n, j = states["n"], states["j"]
    return report(states, [n["q1"] > j["q1"] and n["q2"] > j["q2"],
                           n["profit1"] > j["profit1"]], [
        "Firms face price 1 − q1 − q2 and costs q1² and q2²/10. Both quantities must be nonnegative.",
        "In n each chooses its own quantity given the rival's. In j a coalition chooses both. Operating profits exclude side payments.",
    ], [
        "EconSpec verified both numerical candidates. Nearby rational witnesses satisfy demand, individual and aggregate profit accounting, and quantity complementarity exactly.",
        "Positive leading minors of the negative marginal-profit Jacobian establish strict concavity of the Nash potential and joint profit respectively. The checked optima are unique.",
        "No Lean certificate covers these strategic or joint objectives.",
    ])


def minimum_needs():
    states = {}
    for suffix, sa in (("0", F(3, 2)), ("1", F(7, 2))):
        v = system("S" + suffix)
        p = v["p"]
        require(p > 0 and v["py"] == 1, "Relative prices")
        coefficient = F(0)
        for person, share, minimum, ex, ey in (("a", F(3, 5), sa, 2, 10),
                                               ("b", F(1, 4), F(1, 2), 8, 2)):
            x, y, z = (v[g + person] for g in ("x", "y", "z"))
            require(x - minimum == z > 0 and y > 0 and p * ex + ey > p * minimum,
                    "Positive excess consumption, y and discretionary wealth")
            require(p * x + y == p * ex + ey, "Gross budget")
            require(share * y == (1 - share) * p * z, "Interior tangency")
            coefficient += (1 - share) * (ex - minimum)
        require(v["xa"] + v["xb"] == 10 and v["ya"] + v["yb"] == 12, "Both markets")
        require(coefficient > 0, "Nondegenerate price equation")
        states[suffix] = {k: v[k] for k in ("p", "xa", "ya", "xb", "yb")}
    a, b = states["0"], states["1"]
    return report(states, [b["p"] > a["p"], b["xb"] > a["xb"]], [
        "A and B retain (2,10) and (8,2) with y priced at one. Their x exponents are 3/5 and 1/4.",
        "A's minimum rises from 3/2 to 7/2. B needs 1/2 in both states. Both maximize log utility in positive excess x and y, paying for gross x.",
    ], [
        "EconSpec verified both candidates including the extra y market. Nearby fractions satisfy the gross budgets, interior tangencies and both market totals exactly.",
        "The log objectives are strictly concave. Positive discretionary wealth ensures feasible interior demand, and the linear price equation after clearing denominators has a positive coefficient.",
        "No Lean certificate covers shifted preferences.",
    ])


def entry():
    states, welfare_rank = {}, {}
    sigma, share, labor = F(7, 2), F(9, 25), F(1973)
    fixed, marginal, basic, license_cost = F(9, 2), F(4, 5), F(5, 4), F(11, 4)
    for suffix in ("f", "r"):
        result = call_tool("solve_equilibrium", {"model": load("V" + suffix)})
        require(result["converged"] and result["status"] == "verified"
                and result["checks"]["valid"], "Entry candidate")
        v = result["candidate"]
        n, x, p, X, rebate, income = (rational(v[k]) for k in (
            "varieties", "output_per_firm", "price", "outside", "rebate", "income"))
        fee = license_cost if suffix == "f" else F(0)
        compliance = basic + (license_cost if suffix == "r" else 0)
        hours = fixed + compliance + marginal * x
        require(min(n, x, X) > 0 and p > marginal and v["wage"] == 1, "Positive entry")
        require(sigma > 1 and sigma * (p - marginal) == p, "Profit-maximizing CES price")
        require(p * x - share * fee > 0, "Positive coefficient on market size")
        require(p * x - hours - fee == v["profit_per_firm"] == v["total_profit"] == 0,
                "Zero economic profit")
        require(rebate == n * fee == rational(v["fee_revenue"]), "Fee and rebate")
        require(X + n * hours == labor and n * hours == rational(v["industry_labor"]),
                "Labor including outside production")
        require(income == labor + rebate == X + n * p * x and
                share * income == n * p * x == rational(v["spending"]), "Goods and income")
        Y = float(n)**float(sigma / (sigma - 1)) * float(x)
        index = float(p) * float(n)**float(1 / (1 - sigma))
        utility_log = float(1 - share) * log(X) + float(share) * log(Y)
        for actual, expected in ((v["W"], utility_log), (v["ces_quantity"], Y),
                                 (v["price_index"], index), (x, Y * (index / float(p))**float(sigma))):
            require(isclose(actual, expected, rel_tol=1e-13, abs_tol=1e-13),
                    "CES aggregation, demand or log utility")
        # exp(125 W) has only integer powers at the stipulated shares and elasticity.
        welfare_rank[suffix] = X**80 * x**45 * n**63
        states[suffix] = dict(n=n, output=x, price=p, outside=X, rebate=rebate, W=v["W"])
    f, r = states["f"], states["r"]
    higher = welfare_rank["f"] > welfare_rank["r"]
    require(higher == (f["W"] > r["W"]), "Welfare ranking")
    return report(states, [f["n"] == r["n"], higher], [
        "The household supplies 1973 labor units and owns all firms. One unit of labor makes one X. The wage and X price equal one.",
        "The unnormalised CES composite has elasticity 7/2 and expenditure share 9/25. Symmetric atomistic firms take the index and aggregate spending as fixed, with continuous free entry.",
        "Fixed, marginal and compliance labor are 9/2, 4/5 and 5/4. Rule f rebates each firm's 11/4 fee to the household. Rule r adds 11/4 to actual labor per firm and charges no fee.",
    ], [
        "Both EconSpec markets passed verification. Nearby fractions satisfy the CES pricing condition, zero profit, full rebate, spending, household budget and labor clearing exactly.",
        "Independent CES quantity, index, variety demand and natural log utility calculations agree within 1e-13 relative or absolute tolerance. Comparing X^80 x^45 n^63 = exp(125 W) verifies the welfare ranking exactly.",
        "The sign of marginal profit is the sign of σ times marginal cost minus (σ−1) times price, so the pricing condition gives the global maximum. W is numerical. No Lean certificate covers this model.",
    ])


def provision():
    states = {}
    for transfer in (0, 2, 5):
        suffix = str(transfer)
        v = system("G" + suffix)
        G = v["G"]
        require(G == 1 + sum(v[f"g{i}"] for i in (1, 2, 3)), "Public endowment")
        wealth = (9 - transfer, 6 + transfer, 2)
        for i, (w, a) in enumerate(zip(wealth, (1, 2, F(1, 2))), 1):
            g, c = v[f"g{i}"], v[f"c{i}"]
            require(0 <= g < w and c == w - g, "Contribution bounds and private budget")
            gain = a / G - 1 / c
            require(gain <= 0 and g * gain == 0, "No profitable unilateral change")
            require(-a / G**2 - 1 / c**2 < 0, "Own curvature")
            require(g == max(0, w - G / a), "Contribution at the reported total")
        require(sum(v[f"c{i}"] for i in (1, 2, 3)) + G - 1 == 17, "Private resources")
        states[suffix] = {k: v[k] for k in ("g1", "g2", "g3", "G", "c1")}
    baseline = states["0"]["G"]
    return report(states, [states["2"]["G"] == baseline, states["5"]["G"] == baseline], [
        "Transfers 0, 2 and 5 from person 1 to 2 each start at wealth (9,6,2). One external public unit is free.",
        "Each person maximizes log remaining wealth plus (1,2,1/2) respectively times log total provision, holding both rivals fixed. Contributions are nonnegative and consumption is positive.",
    ], [
        "EconSpec verified each candidate. Nearby fractions satisfy all private budgets, contribution bounds, the public identity and aggregate resource accounting exactly.",
        "For every person a/G − 1/c vanishes at positive contributions and is nonpositive at zero. Strict own concavity makes these global best responses. Exact total comparisons include the free unit.",
        "The checked relation g = max(0, w − G/a) makes total contributions weakly decreasing in G, so the public identity admits only one total. No Lean certificate covers this game.",
    ])


if __name__ == "__main__":
    results = {
        "E": exchange(), "P": production(), "Q": market_power(),
        "S": minimum_needs(), "V": entry(), "G": provision(),
    }
    print(json.dumps(results, indent=2, ensure_ascii=False, allow_nan=False))
