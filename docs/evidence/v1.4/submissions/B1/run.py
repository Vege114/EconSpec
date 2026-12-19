#!/usr/bin/env python3
"""Six economic models using the public EconSpec 1.3.0 tool interface."""

import json
from fractions import Fraction
from math import isclose

from econspec import call_tool


def report(states, claims, assumptions, checks):
    values = {key + suffix: float(value)
              for suffix, state in states.items() for key, value in state.items()}
    return dict(values=values, claims=claims, assumptions=assumptions,
                status="solved", checks=checks)


def checked(result):
    if not result["checks"]["valid"] or not result.get("converged", True):
        raise ValueError("EconSpec did not verify the solution")
    return result


def solve(model):
    return checked(call_tool("solve_equilibrium", {"model": model}))


def exchange():
    model = {
        "kind": "exchange.cobb_douglas", "goods": ["x", "y"], "numeraire": "y",
        "agents": [
            {"id": "A", "shares": {"x": "2/5", "y": "3/5"},
             "endowment": {"x": 2, "y": 7}},
            {"id": "B", "shares": {"x": "3/4", "y": "1/4"},
             "endowment": {"x": 8, "y": 3}},
        ],
    }
    result = call_tool("counterfactual", {
        "model": model,
        "transfer": {"from": "B", "to": "A", "good": "y", "amount": "5/4"},
    })
    states = {}
    for suffix, scenario in [("0", "baseline"), ("1", "after")]:
        eq = checked(result[scenario])
        p = Fraction(eq["prices"]["x"])
        states[suffix] = dict(
            p=p, norm=p / (p + Fraction(eq["prices"]["y"])),
            xa=Fraction(eq["allocations"]["A"]["x"]),
            yb=Fraction(eq["allocations"]["B"]["y"]),
            ia=Fraction(eq["incomes"]["A"]),
        )
    a, b = states["0"], states["1"]
    return report(states, [b["p"] > a["p"], b["xa"] > a["xa"]], [
        "Price-taking households spend 2/5 and 3/4 of their endowment income on x.",
        "Starting bundles are (2,7) and (8,3). B transfers 5/4 of y to A before trade in state 1.",
        "Both goods clear with y priced at one. The normalized price divides p by p+1.",
    ], ["Exact EconSpec checks passed for budgets, shares, both markets and the numeraire in both states."])


def production():
    states = {}
    for suffix, labor, productivity in [("0", "49/9", "18/7"), ("1", "9/4", "19/5")]:
        model = {
            "kind": "static.competitive",
            "goods": ["labor", "good"], "markets": ["labor", "good"],
            "numeraire": "good", "resources": {"labor": labor},
            "households": [{
                "id": "owner", "endowment": {"labor": labor},
                "preferences": {"kind": "cobb_douglas", "shares": {"good": 1}},
            }],
            "firms": [{
                "id": "firm", "owners": {"owner": 1},
                "technology": {"kind": "sqrt", "input": "labor",
                               "output": "good", "productivity": productivity},
            }],
        }
        eq = solve(model)
        if eq["arithmetic"] != "exact":
            raise ValueError("Expected exact production results")
        firm = eq["firms"]["firm"]
        states[suffix] = dict(
            w=Fraction(eq["prices"]["labor"]), y=Fraction(firm["output"]),
            profit=Fraction(firm["profit"]), income=Fraction(eq["incomes"]["owner"]),
            c=Fraction(eq["allocations"]["owner"]["good"]),
        )
    a, b = states["0"], states["1"]
    return report(states, [b["w"] > a["w"], b["c"] > a["c"]], [
        "The household supplies all labor, owns the firm and spends wages and dividends on the sole consumption good priced at one.",
        "The competitive firm produces y = a * sqrt(h). The (labor, a) pairs are (49/9, 18/7) and (9/4, 19/5).",
    ], ["Exact EconSpec checks passed for technology, firm optimality, profit, ownership, budget and both markets."])


def variable(name, initial, domain="positive"):
    return {"id": name, "initial": initial, "domain": domain}


def equation(name, expression, check_only=False):
    row = {"id": name, "expression": expression}
    if check_only:
        row["check_only"] = True
    return row


def system(model, suffix, checks):
    result = solve({"kind": "economy.system", **model})
    if result["status"] != "candidate":
        raise ValueError("Expected one candidate in " + suffix)
    test = result["checks"]
    count = len(result["solver"]["attempts"])
    checks.append(f'{suffix} yielded one distinct candidate in {count} EconSpec attempts. '
                  f'First-order and equation checks passed with maximum normalized '
                  f'residual {test["residual"]:.3g} (tolerance {test["tolerance"]:g}).')
    return result["candidate"]["values"]


def market_power():
    profits = ["(1 - q1 - q2) * q1 - q1**2",
               "(1 - q1 - q2) * q2 - q2**2 / 10"]
    bounds = [equation("lower1", "q1 >= 0"), equation("lower2", "q2 >= 0")]
    arrangements = {
        "n": [{"id": f"firm{i}", "controls": [f"q{i}"],
               "objective": profits[i-1], "constraints": [bounds[i-1]]}
              for i in (1, 2)],
        "j": [{"id": "coalition", "controls": ["q1", "q2"],
               "objective": " + ".join(profits), "constraints": bounds}],
    }
    states, checks = {}, []
    for suffix, agents in arrangements.items():
        model = {
            "variables": [variable(k, 0.2, "real")
                          for k in ("q1", "q2", "total", "profit1", "profit2", "joint")],
            "agents": agents,
            "equations": [
                equation("volume", "total = q1 + q2"),
                equation("first", "profit1 = " + profits[0]),
                equation("second", "profit2 = " + profits[1]),
                equation("sumprofits", "joint = profit1 + profit2"),
            ],
        }
        states[suffix] = system(model, suffix, checks)
    n, j = states["n"], states["j"]
    return report(states, [n["q1"] > j["q1"] and n["q2"] > j["q2"],
                           n["profit1"] > j["profit1"]], [
        "Inverse demand is 1-q1-q2 and costs are q1 squared and q2 squared divided by ten.",
        "In n each firm chooses its nonnegative quantity holding the rival fixed. In j one decision maker chooses both to maximize summed profits.",
        "Each firm keeps its own operating profit for reporting, before any side payment.",
    ], checks + [
        "Checks include nonnegativity, complementary slackness and profits. Own profits are strictly concave in own quantity. Joint profit is a linear term minus (q1+q2)^2 and both strictly convex costs. The engine checks first-order conditions only.",
    ])


def minimum_needs():
    states, checks = {}, []
    for suffix, minimum in [("0", "3/2"), ("1", "7/2")]:
        model = {
            "parameters": {key: {"value": val, "domain": "positive"}
                           for key, val in {"sa": minimum, "sb": "1/2",
                                            "ba": "3/5", "bb": "1/4"}.items()},
            "variables": [variable("p", 1), variable("xa", 5), variable("ya", 6),
                          variable("xb", 5), variable("yb", 6)],
            "starts": [{"p": 0.5}, {"p": 2}],
            "agents": [
                {"id": "A", "controls": ["xa", "ya"],
                 "objective": "ba * log(xa - sa) + (1 - ba) * log(ya)",
                 "constraints": [equation("budget", "p * xa + ya = p * 2 + 10")]},
                {"id": "B", "controls": ["xb", "yb"],
                 "objective": "bb * log(xb - sb) + (1 - bb) * log(yb)",
                 "constraints": [equation("budget", "p * xb + yb = p * 8 + 2")]},
            ],
            "equations": [equation("marketx", "xa + xb = 2 + 8"),
                          equation("markety", "ya + yb = 10 + 2", check_only=True)],
        }
        states[suffix] = system(model, suffix, checks)
    a, b = states["0"], states["1"]
    return report(states, [b["p"] > a["p"], b["xb"] > a["xb"]], [
        "Each household maximizes b log(x-s) + (1-b) log(y), with b equal to 3/5 and 1/4. Minimum x rises from 3/2 to 7/2 for A and remains 1/2 for B.",
        "Both take p as given with y priced at one. Gross quantities cost the value of endowments (2,10) and (8,2).",
    ], checks + [
        "Budgets and x clearing enter the solve. EconSpec also checks y clearing and log domains. Strict concavity supports individual optimality. The engine supplies numerical first-order checks, with no equilibrium uniqueness proof.",
    ])


def entry():
    result = solve({
        "kind": "varieties.dixit_stiglitz",
        "parameters": {"labor": 1973, "share": "9/25", "sigma": "7/2",
                       "fixed_labor": "9/2", "marginal_labor": "4/5",
                       "compliance_labor": "5/4", "entry_fee": "11/4"},
    })
    tests = {"f": result["checks"], "r": result["reference_checks"]["labor_barrier"]}
    if result["status"] != "verified" or not tests["r"]["valid"]:
        raise ValueError("Entry markets did not pass verification")
    states = {}
    for suffix, key in [("f", "candidate"), ("r", "labor_barrier")]:
        eq = result[key]
        states[suffix] = dict(n=eq["varieties"], output=eq["output_per_firm"],
                              price=eq["price"], outside=eq["outside"],
                              rebate=eq["rebate"], W=eq["W"])
    f, r = states["f"], states["r"]
    return report(states, [f["n"] == r["n"], f["W"] > r["W"]], [
        "The household supplies 1973 labor, owns all firms and spends 9/25 of income on unnormalized CES varieties with elasticity 7/2. One labor produces one outside good. Its price and the wage equal one.",
        "Symmetric atomistic firms take spending and the index as fixed. Free entry allows continuous mass. Each firm's initial labor requirement is 9/2 + 5/4 + (4/5) * output.",
        "Rule f rebates the full 11/4 fee per firm. EconSpec's labor_barrier replaces that fee with 11/4 extra labor under r. W is natural log utility.",
    ], [
        "EconSpec checked CES demand, pricing, free entry, rebates, budget, markets and log welfare.",
        *(f'{s} passed with maximum normalized residual {t["residual"]:.3g} (tolerance {t["tolerance"]:g}).'
          for s, t in tests.items()),
    ])


def public_good():
    states, checks = {}, []
    for transfer in (0, 2, 5):
        wealth = (9 - transfer, 6 + transfer, 2)
        parameters = {f"w{i}": {"domain": "positive", "value": w}
                      for i, w in enumerate(wealth, 1)}
        provision = "1 + g1 + g2 + g3"
        agents = []
        for i, weight in enumerate(("1", "2", "(1/2)"), 1):
            agents.append({
                "id": f"person{i}", "controls": [f"g{i}"],
                "objective": f"log(w{i} - g{i}) + {weight} * log({provision})",
                "constraints": [equation("lower", f"g{i} >= 0")],
            })
        model = {
            "parameters": parameters,
            "variables": [variable(f"g{i}", 0, "real") for i in (1, 2, 3)]
                         + [variable("G", 1), variable("c1", wealth[0])],
            "starts": [{f"g{i}": w / 2 for i, w in enumerate(wealth, 1)}],
            "agents": agents,
            "equations": [equation("supply", "G = " + provision),
                          equation("consumption", "c1 = w1 - g1"),
                          equation("resources", "c1 + (w2-g2) + (w3-g3) + G = w1 + w2 + w3 + 1",
                                   check_only=True)],
        }
        suffix = str(transfer)
        states[suffix] = system(model, suffix, checks)
    return report(states, [isclose(states[s]["G"], states["0"]["G"],
                                   rel_tol=1e-9, abs_tol=1e-9) for s in ("2", "5")], [
        "Starting from (9,6,2), each state transfers its suffix amount from person 1 to person 2.",
        "Each person chooses a nonnegative gift taking other gifts as given. The private log term requires positive remaining wealth. Weights on log public supply are 1, 2 and 1/2.",
        "Supply includes one free external unit and all gifts.",
    ], checks + [
        "EconSpec checked gift bounds, complementarity, log domains, supply, consumption and resources. Each person's utility is strictly concave in their gift. The engine checks first-order conditions only.",
        "Total provision comparisons use relative and absolute tolerances of 1e-9.",
    ])


if __name__ == "__main__":
    print(json.dumps({"E": exchange(), "P": production(), "Q": market_power(),
                      "S": minimum_needs(), "V": entry(), "G": public_good()},
                     allow_nan=False, indent=2))
