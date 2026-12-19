#!/usr/bin/env python3
"""Six declarative economics problems for the public EconSpec 1.3.0 API."""

from fractions import Fraction
import json
from math import isclose

from econspec import SpecError, call_tool


class Unresolved(Exception):
    """No unique checked result was returned for a required state."""


def add_state(values, suffix, **row):
    values.update({name + suffix: value for name, value in row.items()})


def answer(values, claims, assumptions, checks):
    return {
        "values": {key: float(number) for key, number in values.items()},
        "claims": claims,
        "assumptions": assumptions,
        "status": "solved",
        "checks": checks,
    }


def require_checks(result):
    if not result["checks"]["valid"]:
        raise Unresolved("EconSpec reported a failed equilibrium check.")


def exchange():
    model = {
        "kind": "exchange.cobb_douglas",
        "goods": ["x", "y"],
        "numeraire": "y",
        "agents": [
            {"id": "A", "shares": {"x": "2/5", "y": "3/5"},
             "endowment": {"x": 2, "y": 7}},
            {"id": "B", "shares": {"x": "3/4", "y": "1/4"},
             "endowment": {"x": 8, "y": 3}},
        ],
    }
    states = call_tool("counterfactual", {
        "model": model,
        "transfer": {"from": "B", "to": "A", "good": "y", "amount": "5/4"},
    })
    v = {}
    for suffix, name in [("0", "baseline"), ("1", "after")]:
        row = states[name]
        require_checks(row)
        px, py = (Fraction(row["prices"][good]) for good in ("x", "y"))
        add_state(v, suffix, p=px / py, norm=px / (px + py),
                  xa=Fraction(row["allocations"]["A"]["x"]),
                  yb=Fraction(row["allocations"]["B"]["y"]),
                  ia=Fraction(row["incomes"]["A"]) / py)
    return answer(
        v, [v["p1"] > v["p0"], v["xa1"] > v["xa0"]],
        ["A and B start with (2,7) and (8,3) and trade competitively with y as numeraire. Their Cobb-Douglas x shares are 2/5 and 3/4.",
         "In state 1 B transfers 5/4 units of y to A before trade. Quantities are gross consumption."],
        ["EconSpec counterfactual passed exact budget, demand, numeraire and both market checks in both states.",
         "The sum-one x price uses the same price vector rescaled by the sum of its components."],
    )


def production():
    v = {}
    for suffix, labor, productivity in [("0", "49/9", "18/7"), ("1", "9/4", "19/5")]:
        model = {
            "kind": "static.competitive",
            "goods": ["labor", "good"],
            "numeraire": "good",
            "resources": {"labor": labor},
            "households": [{
                "id": "owner",
                "preferences": {"kind": "cobb_douglas", "shares": {"good": 1}},
                "endowment": {"labor": labor},
            }],
            "firms": [{
                "id": "producer",
                "technology": {"kind": "sqrt", "input": "labor",
                               "output": "good", "productivity": productivity},
                "owners": {"owner": 1},
            }],
            "markets": ["labor", "good"],
        }
        row = call_tool("solve_equilibrium", {"model": model})
        require_checks(row)
        if row["arithmetic"] != "exact":
            raise Unresolved("The static competitive result was not exact.")
        firm = row["firms"]["producer"]
        add_state(v, suffix, w=Fraction(row["prices"]["labor"]),
                  y=Fraction(firm["output"]), profit=Fraction(firm["profit"]),
                  income=Fraction(row["incomes"]["owner"]),
                  c=Fraction(row["allocations"]["owner"]["good"]))
    return answer(
        v, [v["w1"] > v["w0"], v["c1"] > v["c0"]],
        ["The sole household supplies all labor, receives all profits and spends all income on consumption at price one.",
         "The competitive firm produces a sqrt(h). The (labor, a) pairs are (49/9, 18/7) and (9/4, 19/5)."],
        ["EconSpec passed exact checks of technology, firm optimality, profit, ownership, household demand and budget, and both markets in each state."],
    )


def variable(name, initial, domain="positive"):
    return {"id": name, "initial": initial, "domain": domain}


def condition(name, expression, check_only=False):
    row = {"id": name, "expression": expression}
    if check_only:
        row["check_only"] = True
    return row


def agent(name, controls, objective, *constraints):
    return {"id": name, "controls": controls, "objective": objective,
            "constraints": list(constraints)}


def system_solution(model, suffix, checks):
    result = call_tool("solve_equilibrium", {"model": model})
    if result["status"] != "candidate" or not result["converged"]:
        raise Unresolved(f"EconSpec returned {result['status']} for state {suffix}.")
    require_checks(result)
    point = result["candidate"]
    report = call_tool("verify_system", {"model": model, "candidate": point})
    if not report["valid"]:
        raise Unresolved(f"State {suffix} failed verify_system.")
    checks.append(f"State {suffix} passed verify_system with maximum scaled residual "
                  f"{report['residual']} at tolerance {report['tolerance']}.")
    return point["values"]


def market_power():
    v, checks = {}, []
    controls = ["q1", "q2"]
    bounds = [condition("lower1", "q1 >= 0"), condition("lower2", "q2 >= 0")]
    # Inverse demand enters each objective so the derivative includes price effects.
    pi1 = "(1 - q1 - q2) * q1 - q1**2"
    pi2 = "(1 - q1 - q2) * q2 - q2**2 / 10"
    for suffix, agents in [
        ("n", [agent("first", ["q1"], pi1, bounds[0]),
               agent("second", ["q2"], pi2, bounds[1])]),
        ("j", [agent("coalition", controls, f"({pi1}) + ({pi2})", *bounds)]),
    ]:
        model = {
            "kind": "economy.system",
            "variables": [variable(name, 0.2, "real")
                          for name in ("q1", "q2", "total", "profit1", "profit2", "joint")],
            "agents": agents,
            "equations": [
                condition("quantity", "total = q1 + q2"),
                condition("operating1", "profit1 = (1 - total) * q1 - q1**2"),
                condition("operating2", "profit2 = (1 - total) * q2 - q2**2 / 10"),
                condition("industry", "joint = profit1 + profit2"),
                condition("accounting", "joint = (1 - total) * total - q1**2 - q2**2 / 10", True),
            ],
        }
        add_state(v, suffix, **system_solution(model, suffix, checks))
    checks += [
        "EconSpec checks first-order conditions, nonnegativity, complementarity and operating profit identities numerically.",
        "Individual profits are strictly concave in own output. Joint revenue is concave and total cost is strictly convex, so joint profit is strictly concave. This makes the first-order conditions sufficient. The solver checks them numerically.",
    ]
    return answer(
        v, [v["q1n"] > v["q1j"] and v["q2n"] > v["q2j"],
            v["profit1n"] > v["profit1j"]],
        ["Nonnegative outputs face price 1 - q1 - q2. The firms' total costs are q1^2 and q2^2/10 respectively.",
         "In n each firm holds the rival's quantity fixed. In j one coalition chooses both quantities to maximize joint profit. Operating profits exclude side payments."],
        checks,
    )


def positive_parameters(**items):
    return {key: {"domain": "positive", "value": value} for key, value in items.items()}


def minimum_needs():
    v, checks = {}, []
    for suffix, need in [("0", "3/2"), ("1", "7/2")]:
        model = {
            "kind": "economy.system",
            "parameters": positive_parameters(sa=need, sb="1/2", ba="3/5", bb="1/4"),
            "variables": [variable("p", 1), variable("xa", 5), variable("ya", 6),
                          variable("xb", 5), variable("yb", 6)],
            "agents": [
                agent("A", ["xa", "ya"], "ba * log(xa - sa) + (1 - ba) * log(ya)",
                      condition("budget", "p * xa + ya = 2 * p + 10")),
                agent("B", ["xb", "yb"], "bb * log(xb - sb) + (1 - bb) * log(yb)",
                      condition("budget", "p * xb + yb = 8 * p + 2")),
            ],
            "equations": [
                condition("marketX", "xa + xb = 2 + 8"),
                condition("marketY", "ya + yb = 10 + 2", True),
            ],
            "starts": [{"p": 2, "xa": 7, "xb": 3, "ya": 3, "yb": 9}],
        }
        add_state(v, suffix, **system_solution(model, suffix, checks))
    checks += [
        "Both budgets, log domains, first-order conditions and x clearing were checked. EconSpec also tested y clearing as an omitted equation.",
        "Each log objective is strictly concave in its own bundle, so interior stationarity on the budget suffices. The numerical checks do not prove uniqueness of the equilibrium price.",
    ]
    return answer(
        v, [v["p1"] > v["p0"], v["xb1"] > v["xb0"]],
        ["A and B are price takers with endowments (2,10) and (8,2). Budgets use gross x and y quantities at prices (p,1).",
         "Log utilities weight x above subsistence by 3/5 and 1/4 respectively. A's minimum rises from 3/2 to 7/2 and B's stays at 1/2."],
        checks,
    )


def entry():
    v, checks = {}, []
    base = Fraction(5, 4)
    license_cost = Fraction(11, 4)
    for suffix, fee, compliance in [("f", license_cost, base), ("r", 0, base + license_cost)]:
        model = {
            "kind": "varieties.dixit_stiglitz",
            "parameters": {
                "labor": 1973, "share": "9/25", "sigma": "7/2",
                "fixed_labor": "9/2", "marginal_labor": "4/5",
                "entry_fee": str(fee), "compliance_labor": str(compliance),
            },
        }
        result = call_tool("solve_equilibrium", {"model": model})
        if result["status"] != "verified" or not result["converged"]:
            raise Unresolved(f"Entry rule {suffix} did not yield a verified market.")
        require_checks(result)
        market = result["candidate"]
        report = call_tool("verify_varieties", {"model": model, "candidate": market})
        if not report["valid"]:
            raise Unresolved(f"Entry rule {suffix} failed verify_varieties.")
        checks.append(f"Rule {suffix} passed verify_varieties with maximum scaled residual "
                      f"{report['residual']} at tolerance {report['tolerance']}.")
        add_state(v, suffix, n=market["varieties"], output=market["output_per_firm"],
                  price=market["price"], outside=market["outside"],
                  rebate=market["rebate"], W=market["W"])
    checks.append("EconSpec tested pricing, free entry, labor use, licensing and rebate accounts, the budget, goods clearing, CES demand, aggregation and log welfare.")
    return answer(
        v, [v["nf"] == v["nr"], v["Wf"] > v["Wr"]],
        ["The household supplies 1973 labor units and owns all firms. The outside good uses one labor per unit at wage and price one.",
         "The unnormalised CES composite has elasticity 7/2. Welfare is (16/25) ln X + (9/25) ln Y. Symmetric atomistic firms enter freely with continuous mass.",
         "Each variety uses 9/2 fixed labor plus 4/5 per unit and 5/4 compliance labor. The additional 11/4 is a fully rebated fee under f and real labor under r."],
        checks,
    )


def public_good():
    v, checks = {}, []
    people = (1, 2, 3)
    # Each contribution must affect the public good inside its owner's objective.
    total = "1 + g1 + g2 + g3"
    for transfer in (0, 2, 5):
        suffix = str(transfer)
        model = {
            "kind": "economy.system",
            "parameters": positive_parameters(w1=9 - transfer, w2=6 + transfer, w3=2,
                                              a1=1, a2=2, a3="1/2"),
            "variables": [variable(f"g{i}", 1, "real") for i in people]
                         + [variable("G", 4), variable("c1", 5)],
            "agents": [
                agent(f"person{i}", [f"g{i}"],
                      f"log(w{i} - g{i}) + a{i} * log({total})",
                      condition("lower", f"g{i} >= 0"))
                for i in people
            ],
            "equations": [
                condition("provision", f"G = {total}"),
                condition("consumption", "c1 = w1 - g1"),
                condition("resources", "c1 + (w2 - g2) + (w3 - g3) + G = 1 + w1 + w2 + w3", True),
            ],
            "starts": [{"g1": 0, "g2": 0, "g3": 0, "G": 1}],
        }
        add_state(v, suffix, **system_solution(model, suffix, checks))
    checks += [
        "EconSpec checked positive log arguments, nonnegative contributions, stationarity, multiplier signs, complementarity, public provision and the resource identity.",
        "Strict concavity in each own contribution makes the first-order conditions sufficient for best responses. EconSpec performs numerical checks only.",
        "Total provision is compared at relative and absolute tolerance 1e-10. In states 0 and 2 only people 1 and 2 give. Their interior conditions imply c1 = G and c2 = G/2, so their unchanged combined wealth fixes G. In state 5 only person 2 gives.",
    ]
    return answer(
        v, [isclose(v["G0"], v[key], rel_tol=1e-10, abs_tol=1e-10) for key in ("G2", "G5")],
        ["Starting from (9,6,2), transfer 0, 2 or 5 from person 1 to person 2 before simultaneous giving.",
         "Each person maximizes log(wealth minus own gift) plus a weight times log of total provision, holding the other gifts fixed. The weights are 1, 2 and 1/2.",
         "Nonnegative gifts leave strictly positive private consumption. One public unit is supplied for free."],
        checks,
    )


def main():
    problems = {"E": exchange, "P": production, "Q": market_power, "S": minimum_needs,
                "V": entry, "G": public_good}
    results = {}
    for key, solve in problems.items():
        try:
            results[key] = solve()
        except (Unresolved, SpecError) as exc:
            results[key] = {"values": {}, "claims": [None, None], "assumptions": [],
                            "status": "unresolved", "checks": [str(exc)]}
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
