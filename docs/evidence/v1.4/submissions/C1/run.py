#!/usr/bin/env python3
"""Solve six declarative EconSpec models and check the economic conditions independently."""

import json
import math
from fractions import Fraction as F
from pathlib import Path

from econspec import call_tool


def load(name):
    return json.loads(Path(name + ".json").read_text(encoding="utf-8"))


def require(condition, description):
    if not condition:
        raise ValueError(description)


def report(states, claims, assumptions, checks):
    values = {
        key + suffix: float(value)
        for suffix, fields in states.items()
        for key, value in fields.items()
    }
    return dict(values=values, claims=claims, assumptions=assumptions,
                status="solved", checks=checks)


def certified(arguments, tool, theorem):
    """Run the requested calculation and bind it to a fresh kernel check."""
    solution = call_tool(tool, arguments)
    proof = call_tool("check_certificate", arguments)
    require(proof["status"] == "checked" and proof["theorem"] == theorem,
            "Lean theorem check")
    require(proof["evidence"] == {"calculation": "verified", "theorem": "proved"},
            "Lean evidence")
    require(proof["toolchain"] == "leanprover/lean4:v4.24.0", "Lean toolchain")
    audit = proof["axioms"]
    allowed = {"Classical.choice", "propext", "Quot.sound"}
    require({theorem, "checked", "coefficients", "quantities"} <= audit.keys()
            and all(set(names) <= allowed for names in audit.values()), "Lean axiom audit")
    require(proof["solution"] == solution, "Certificate and calculation must agree")
    return solution, proof["binding"]


def recover(values):
    """Find a nearby rational witness for each numerical coordinate.

    Distinct fractions with denominators <= 10000 are at least 1e-8 apart.
    Accept only within 1e-11, then check the economic equations exactly.
    No model is solved here.
    """
    result = {}
    for name, value in values.items():
        raw = F(value)
        exact = raw.limit_denominator(10000)
        require(abs(exact - raw) <= F(1, 10**11), "Rational witness for " + name)
        result[name] = exact
    return result


def system(model):
    result = call_tool("solve_equilibrium", {"model": model})
    require(result["status"] == "candidate" and result["converged"]
            and result["checks"]["valid"], "EconSpec first-order candidate")
    verified = call_tool("verify_system", {"model": model, "candidate": result["candidate"]})
    require(verified["valid"], "System verification")
    return recover(result["candidate"]["values"])


def exchange():
    result, binding = certified(load("E"), "counterfactual", "EconSpec.certify")
    require(binding == {"a": "A", "b": "B", "x": "x", "y": "y"}, "Exchange roles")
    states = {}
    for suffix, key, transfer in [("0", "baseline", F(0)), ("1", "after", F(5, 4))]:
        sol = result[key]
        p, py = (F(sol["prices"][k]) for k in ("x", "y"))
        require(sol["checks"]["valid"] and p > 0 and py == 1, "Prices")
        bundles = sol["allocations"]
        norm = p / (p + py)
        for agent, share, x0, y0 in [("A", F(2, 5), 2, 7 + transfer),
                                      ("B", F(3, 4), 8, 3 - transfer)]:
            income = F(sol["incomes"][agent])
            x, y = (F(bundles[agent][k]) for k in ("x", "y"))
            require(x > 0 and y > 0 and p*x + y == income == p*x0 + y0,
                    "Post-transfer endowment budget")
            require(p*x == share*income and y == (1-share)*income, "Optimal shares")
            require(norm*x + (1-norm)*y == norm*x0 + (1-norm)*y0, "Rescaled budget")
        for good in ("x", "y"):
            require(sum(F(bundles[i][good]) for i in ("A", "B")) == 10, "Goods clearing")
        states[suffix] = dict(p=p, norm=norm, xa=F(bundles["A"]["x"]),
                              yb=F(bundles["B"]["y"]), ia=F(sol["incomes"]["A"]))
    before, after = states["0"], states["1"]
    require((after["p"]-before["p"])*((1-F(2, 5))*2 + (1-F(3, 4))*8)
            == F(5, 4)*(F(2, 5)-F(3, 4)), "Relative price effect")
    return report(states, [after["p"] > before["p"], after["xa"] > before["xa"]], [
        "A and B spend 2/5 and 3/4 on x. Their endowments are (2,7) and (8,3).",
        "Before trade B gives A 5/4 of y only in state 1. The price of y is one.",
    ], [
        "Lean 4.24.0 checked EconSpec.certify, its axiom report, the unique rational equilibria, demands and the price effect.",
        "Exact Python checks cover both markets, shares, post-transfer incomes, normalized budgets and the price change. Normalization and the gross x comparison are outside the Lean claim.",
    ])


def production():
    states = {}
    for suffix, labor, a in [("0", F(49, 9), F(18, 7)), ("1", F(9, 4), F(19, 5))]:
        sol, binding = certified({"model": load("P" + suffix)}, "solve_equilibrium",
                                 "EconSpec.Production.certify")
        require(binding["household"] == "worker" and binding["firm"] == "producer"
                and binding["factor"] == "labor" and binding["numeraire"] == "consumption"
                and F(binding["productivity"]) == a and F(binding["endowment"]) == labor,
                "Production roles and parameters")
        require(sol["checks"]["valid"] and sol["arithmetic"] == "exact", "Production check")
        h, y, profit = (F(sol["firms"]["producer"][k]) for k in ("input", "output", "profit"))
        w = F(sol["prices"]["labor"])
        income = F(sol["incomes"]["worker"])
        c = F(sol["allocations"]["worker"]["consumption"])
        require(w > 0 and F(sol["prices"]["consumption"]) == 1, "Real wage")
        require(h == labor and F(sol["allocations"]["worker"]["labor"]) == 0, "Labor")
        require(y > 0 and y**2 == a**2*h and 2*w*h == y, "Technology and marginal product")
        require(profit == y - w*h and c == income == w*labor + profit and c == y,
                "Dividends, budget and final output")
        states[suffix] = dict(w=w, y=y, profit=profit, income=income, c=c)
    return report(states, [states["1"][k] > states["0"][k] for k in ("w", "c")], [
        "The household supplies all labor, owns all profits and buys only consumption at price one.",
        "The firm maximizes a sqrt(h) minus wages. (Labor, a) is (49/9, 18/7) then (9/4, 19/5).",
    ], [
        "Lean 4.24.0 checked EconSpec.Production.certify and the axiom report for each state, including optimality, market clearing and uniqueness over rationals.",
        "Exact Python checks cover fixed labor, technology, marginal product, profit, dividends, household budget and goods clearing. The cross-state comparisons are in Python.",
    ])


def market_power():
    states = {}
    costs = (F(1), F(1, 10))
    for rule in ("n", "j"):
        fields = system(load("Q" + rule))
        quantities = (fields["q1"], fields["q2"])
        total = fields["total"]
        price = fields.pop("price")
        require(total == sum(quantities) and price == 1-total, "Inverse demand")
        for index, (q, k) in enumerate(zip(quantities, costs), 1):
            require(fields["profit" + str(index)] == price*q - k*q**2, "Operating profit")
            # One more sale lowers the price received on own or on all sales.
            derivative = price - (q if rule == "n" else total) - 2*k*q
            require(q >= 0 and derivative <= 0 and q*derivative == 0, "Profit KKT")
        require(fields["joint"] == fields["profit1"] + fields["profit2"], "Total profit")
        # Negative Jacobian of the simultaneous marginal profits, or negative
        # Hessian of joint profit. Both are symmetric 2 by 2 matrices.
        d1, d2 = [2*(1+k) for k in costs]
        cross = 1 if rule == "n" else 2
        require(d1 > 0 and d1*d2 > cross**2, "Positive definiteness")
        states[rule] = fields
    n, j = states["n"], states["j"]
    return report(states, [all(n[k] > j[k] for k in ("q1", "q2")),
                           n["profit1"] > j["profit1"]], [
        "Price equals one minus total output. Nonnegative quantities incur costs q1 squared and q2 squared divided by ten.",
        "In n each firm holds its rival's output fixed. In j a coalition chooses both outputs. Operating profits exclude transfers.",
    ], [
        "EconSpec verified first-order candidates. Nearby rational values exactly satisfy demand, operating accounts and nonnegative quantity KKT conditions.",
        "The negative marginal-profit Jacobian in n and negative joint Hessian in j have positive leading minors. This establishes strict own concavity and uniqueness in n, and a unique joint maximum in j. No Lean certificate.",
    ])


def minimum_needs():
    states = {}
    for suffix, sa in [("0", F(3, 2)), ("1", F(7, 2))]:
        model = load("S")
        model["parameters"]["sA"]["value"] = str(sa)
        fields = system(model)
        p = fields["p"]
        require(p > 0 and fields["py"] == 1, "Exchange numeraire")
        slope = F(0)
        for i, excess, x0, y0, s, b in [
                ("a", "u", 2, 10, sa, F(3, 5)),
                ("b", "v", 8, 2, F(1, 2), F(1, 4))]:
            x, y = fields["x"+i], fields["y"+i]
            require(x > s and y > 0 and x-s == fields[excess], "Subsistence and interiority")
            require(p*x + y == p*x0 + y0 and p*x0 + y0 > p*s, "Original budget")
            require(b*y == (1-b)*p*(x-s), "Marginal rate of substitution")
            slope += (1-b)*(x0-s)
        require(fields["xa"] + fields["xb"] == 10 and fields["ya"] + fields["yb"] == 12,
                "Gross goods clearing")
        require(slope > 0, "Positive coefficient of p in the value clearing equation")
        states[suffix] = {k: fields[k] for k in ("p", "xa", "ya", "xb", "yb")}
    return report(states, [states["1"][k] > states["0"][k] for k in ("p", "xb")], [
        "Endowments stay (2,10) and (8,2). The price of y is one.",
        "Households maximize log utility in excess x and y with x weights 3/5 and 1/4. A's minimum rises from 3/2 to 7/2, B's stays 1/2. Budgets include the full cost of x.",
    ], [
        "EconSpec verified first-order candidates. Rational witnesses exactly satisfy strict subsistence, original budgets, both marginal rates of substitution and both gross clearing conditions.",
        "Strict log concavity makes the household conditions sufficient. The coefficient of price in the linear value clearing equation is positive in both states, giving uniqueness. No Lean certificate.",
    ])


def voluntary():
    states = {}
    for transfer in (0, 2, 5):
        model = load("G")
        model["parameters"]["w1"]["value"] -= transfer
        model["parameters"]["w2"]["value"] += transfer
        fields = system(model)
        wealth = (9-transfer, 6+transfer, 2)
        public = fields["G"]
        gifts = [fields["g"+i] for i in "123"]
        require(sum(wealth) == 17 and public == 1 + sum(gifts), "Resources and free unit")
        for i, (w, a, g) in enumerate(zip(wealth, (1, 2, F(1, 2)), gifts), 1):
            c = fields["c"+str(i)]
            require(0 <= g < w and c == w - g, "Private budget")
            marginal = a/public - 1/c
            require(marginal <= 0 and g*marginal == 0, "Gift complementarity")
            require(-1/c**2 - a/public**2 < 0, "Strict own concavity")
        states[str(transfer)] = {k: fields[k] for k in ("g1", "g2", "g3", "G", "c1")}
    return report(states, [states[t]["G"] == states["0"]["G"] for t in ("2", "5")], [
        "Each transfer of 0, 2 or 5 from the first person to the second starts from wealth (9,6,2).",
        "Each chooses a nonnegative gift below own wealth. Utility is log remaining wealth plus (1,2,1/2) times log public provision respectively. One initial public unit is free.",
    ], [
        "EconSpec verified the first-order candidates. Rational witnesses exactly satisfy all budgets, total provision, zero marginal utility for contributors and nonpositive marginal utility for noncontributors.",
        "Strict own concavity makes these best responses. Each implied gift max(0, wealth minus G/a) is nonincreasing in G, so the aggregate fixed point is unique. Equality claims use exact fractions. No Lean certificate.",
    ])


def entry():
    solved = call_tool("solve_equilibrium", {"model": load("V")})
    require(solved["converged"] and solved["status"] == "verified"
            and solved["checks"]["valid"] and solved["reference_checks"]["labor_barrier"]["valid"],
            "Variety model and replacement rule")
    states, utility_power = {}, {}
    sigma, cost, share = F(7, 2), F(4, 5), F(9, 25)
    for rule, key, fee, compliance in [("f", "candidate", F(11, 4), F(5, 4)),
                                        ("r", "labor_barrier", F(0), F(4))]:
        market = solved[key]
        model = load("V")
        model["parameters"].update(entry_fee=str(fee), compliance_labor=str(compliance))
        check = call_tool("verify_varieties", {"model": model, "candidate": market})
        require(check["valid"], "Variety candidate for rule " + rule)
        fields = recover({k: v for k, v in market.items()
                          if k not in ("ces_quantity", "price_index", "utility", "W")})
        n, q, p = fields["varieties"], fields["output_per_firm"], fields["price"]
        outside, rebate, income = fields["outside"], fields["rebate"], fields["income"]
        labor = F(9, 2) + compliance + cost*q
        require(min(n, q, p, outside) > 0 and fields["wage"] == 1, "Market positivity")
        require(sigma > 1 and sigma*(p-cost) == p, "Constant elasticity pricing")
        require(p*q == labor + fee and fields["profit_per_firm"] == fields["total_profit"] == 0,
                "Free entry and ownership")
        require(rebate == fields["fee_revenue"] == n*fee and income == 1973 + rebate,
                "Fee refund and household income")
        require(fields["industry_labor"] == n*labor and n*labor + outside == 1973,
                "Real labor balance")
        require(fields["compliance_total"] == n*compliance, "Compliance labor")
        require(n*p*q == fields["spending"] == share*income and outside + n*p*q == income,
                "Goods markets and household budget")
        log_ces = math.log(q) + float(sigma/(sigma-1))*math.log(n)
        log_index = math.log(p) - math.log(n)/float(sigma-1)
        log_utility = (16*math.log(outside) + 9*log_ces)/25
        for actual, target in [(math.log(market["ces_quantity"]), log_ces),
                               (math.log(market["price_index"]), log_index),
                               (math.log(market["utility"]), log_utility),
                               (market["W"], log_utility)]:
            require(abs(actual-target) < 1e-12, "Unnormalized CES and welfare")
        # U^125 removes fractional powers and preserves the ordering of W.
        utility_power[rule] = outside**80 * q**45 * n**63
        states[rule] = dict(n=n, output=q, price=p, outside=outside, rebate=rebate, W=market["W"])
    higher = states["f"]["W"] > states["r"]["W"]
    require(higher == (utility_power["f"] > utility_power["r"]), "Exact welfare ordering")
    return report(states, [states["f"]["n"] == states["r"]["n"], higher], [
        "The household supplies 1973 labor, owns all firms and spends 9/25 on the unnormalized CES sector. The wage and outside price are one.",
        "A continuous mass of symmetric firms takes expenditure and the index as fixed. Elasticity is 7/2, fixed labor 9/2, unit labor 4/5 and compliance labor 5/4.",
        "Rule f refunds all 11/4 per firm. Rule r replaces the fee with 11/4 more labor. Entry is free under both rules.",
    ], [
        "EconSpec verified both markets. Rational witnesses exactly satisfy markup, zero profit, fee refunds, household spending and labor clearing. With elasticity above one the price derivative of profit changes from positive to negative.",
        "Python verified log CES quantity, price index and log utility within 1e-12. The welfare ordering also holds exactly for utility raised to 125. No Lean certificate.",
    ])


if __name__ == "__main__":
    solution = {"E": exchange(), "P": production(), "Q": market_power(),
                "S": minimum_needs(), "V": entry(), "G": voluntary()}
    print(json.dumps(solution, indent=2, allow_nan=False))
