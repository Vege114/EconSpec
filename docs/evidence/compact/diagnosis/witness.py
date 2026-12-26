"""Post-study diagnostics for two public questions. Never included in simulator prompts.

These newly written examples probe what the two local certificate templates cover.
They do not supply missing participant evidence or change the archived scores.
"""

import json
from fractions import Fraction

from econspec import call_tool
from econspec.delivery import build_delivery, verify_delivery


def operation(op, x, y):
    return {"op": op, "args": [x, y]}


def plant(efficiency):
    return {
        "kind": "static.competitive",
        "goods": ["hours", "product"],
        "numeraire": "product",
        "markets": ["hours", "product"],
        "resources": {"hours": 25, "product": 0},
        "households": [
            {
                "id": "home",
                "endowment": {"hours": 25, "product": 0},
                "preferences": {"kind": "cobb_douglas", "shares": {"hours": 0, "product": 1}},
            }
        ],
        "firms": [
            {
                "id": "firm",
                "owners": {"home": 1},
                "technology": {
                    "kind": "sqrt",
                    "input": "hours",
                    "output": "product",
                    "productivity": efficiency,
                },
            }
        ],
    }


def production():
    models, sources = {}, {}
    costs = {"base": 1.15, "alt": 43}
    for label, fee in costs.items():
        quantities = []
        for i, a in enumerate((4, 5)):
            name = f"{label}_r{i}"
            models[name] = plant(a)
            source = f"{name}.solution."
            sources[f"{label}_w{i}"] = source + "prices.hours"
            sources[f"{label}_pi{i}"] = source + "firms.firm.profit"
            quantities.append(source + "allocations.home.product")
        additional = operation("sub", quantities[1], quantities[0])
        net = operation("sub", operation("div", additional, 1.13), fee)
        sources[label + "_gain"] = net
        sources[label + "_accept"] = operation("gt", net, 0)
    d = build_delivery(models, sources)
    v = d["values"]
    d["claims"] = [
        abs(v["alt_pi1"] - v["base_pi1"]) < 0.10 * abs(v["base_pi1"]),
        v["alt_gain"] > v["base_gain"],
    ]
    verify_delivery(d)
    checks = {}
    for label, fee in costs.items():
        test = {}
        for i, a in enumerate((4, 5)):
            p, profit = v[f"{label}_w{i}"], v[f"{label}_pi{i}"]
            test[f"labor_foc_{i}"] = 2 * p * 25**0.5 - a
            test[f"earnings_{i}"] = 25 * p + profit - a * 25**0.5
        test["gain"] = v[label + "_gain"] + fee - (5 - 4) * 25**0.5 / 1.13
        test["decision"] = v[label + "_accept"] - int((5 - 4) * 25**0.5 > 1.13 * fee)
        checks[label] = test
    d["independent"] = checks
    d["lean_request"] = {k: {"model": m} for k, m in models.items()}
    return d


def exchange():
    requests, models, sources = {}, {}, {}
    gifts = {"base": Fraction(1, 2), "alt": Fraction(7, 2)}
    for k, h in gifts.items():
        payment = h * Fraction(3, 2)
        # Apply the real good delivery exactly once before certifying the numeraire leg.
        m = {
            "kind": "exchange.cobb_douglas",
            "goods": ["x", "y"],
            "numeraire": "y",
            "agents": [
                {
                    "id": "a",
                    "shares": {"x": "73/100", "y": "27/100"},
                    "endowment": {"x": str(10 - h), "y": 6},
                },
                {
                    "id": "b",
                    "shares": {"x": "29/100", "y": "71/100"},
                    "endowment": {"x": str(5 + h), "y": 18},
                },
            ],
        }
        t = {"from": "b", "to": "a", "good": "y", "amount": str(payment)}
        requests[k] = {"model": m, "transfer": t}
        models[k] = call_tool("counterfactual", requests[k])["model_after"]
        s = k + ".solution."
        sources[k + "_p"] = s + "prices.x"
        sources[k + "_Ax"] = s + "allocations.a.x"
        sources[k + "_By"] = s + "allocations.b.y"
        sources[k + "_incomeA"] = s + "incomes.a"
        sources[k + "_net_y_A"] = operation("sub", s + "allocations.a.y", float(6 + payment))
    d = build_delivery(models, sources)
    v = d["values"]
    d["claims"] = [
        abs(v["alt_incomeA"] - v["base_incomeA"]) < 0.5 * abs(v["base_incomeA"]),
        v["alt_Ax"] > v["base_Ax"],
    ]
    verify_delivery(d)
    checks = {}
    for k, h in gifts.items():
        p, x, y, wealth, net = [
            v[k + "_" + field] for field in ("p", "Ax", "By", "incomeA", "net_y_A")
        ]
        a = p * (10 - h) + 6 + 1.5 * h
        b = p * (5 + h) + 18 - 1.5 * h
        checks[k] = {
            "contract": wealth - a,
            "a_demand": p * x - 0.73 * a,
            "b_demand": y - 0.71 * b,
            "x_clears": p * (15 - x) - 0.29 * b,
            "y_clears": 24 - y - 0.27 * a,
            "spot_trade": net + p * (x - (10 - h)),
        }
    d["independent"] = checks
    d["lean_request"] = requests
    return d


if __name__ == "__main__":
    for name, example in (("c14", production), ("c15", exchange)):
        d = example()
        print(
            name,
            json.dumps({k: d[k] for k in ("values", "claims", "independent")}, allow_nan=False),
        )
