"""Independent reference for the orchard contracts, using only Python's standard library.

Run with python3 control.py > reference.json. All decisions and KKT tests use exact
rational arithmetic. Only welfare requires logarithms.

Use s[t] for end-of-year principal, s[-1] for the original deposit, and R[t] for
the payout on the preceding deposit. Include retirement as a consumption date
with R[T] = 1, y[T] = pension and s[T] = 0. A conjectured set of zero deposits
partitions dates 0,...,T into blocks [a,b]. At the start of a block, carry-in
is zero except for the original deposit in the first block.

For each block let p[a] = 1 and p[t] = p[t-1] / R[t]. Telescoping the budgets
gives sum(p[t]*c[t]) = W, the value of the block's resources at date a. If the
interior borrowing constraints are omitted, the concavity of log utility implies
the unique optimum spends p[t]*c[t] = W*d[t]/sum(d), d[t] = beta**(t-a)*w[t].
The resulting deposits follow from the cash budgets. Discard any block plan with
a negative deposit. The gain from relaxing the lower bound on s[t] by one unit,
expressed in date-t utility, is

    mu[t] = w[t]/c[t] - beta * R[t+1] * w[t+1]/c[t+1].

Nonnegativity and complementarity of these gains certify the optimum. The feasible
set is convex, utility is strictly concave in the entire consumption path, and
the budgets pin down deposits given that path. Thus any certified plan is unique.
"""

import json
from decimal import Decimal, localcontext
from fractions import Fraction as Q

BETA = Q("0.96")
INITIAL = Q("0.50")
INCOME = tuple(map(Q, "1.65 1.12 0.89 0.62 0.82 0.35".split()))
GROSS = tuple(map(Q, "1.02 1.05 1.01 1.04 1.03 1.00".split()))
WEIGHT = tuple(map(Q, "1.00 1.20 1.00 1.10 1.00 0.90".split()))
T = len(INCOME) - 1
CONTRACTS = {"A": Q("0.24"), "B": Q("3.24")}


def split_budget(income, mask):
    """Solve a sequence of unconstrained block problems ending with zero carry."""
    resources = list(income)
    resources[0] += GROSS[0] * INITIAL
    consumption = []
    a = 0
    for b in range(T + 1):
        if b < T and not mask & (1 << b):
            continue
        prices = [Q(1)]
        for t in range(a + 1, b + 1):
            prices.append(prices[-1] / GROSS[t])
        wealth = sum(p * y for p, y in zip(prices, resources[a:b + 1]))
        weights = [BETA ** (t - a) * WEIGHT[t] for t in range(a, b + 1)]
        unit = wealth / sum(weights)
        consumption.extend(unit * w / p for w, p in zip(weights, prices))
        a = b + 1
    return tuple(consumption)


def certify(income, consumption, mask):
    """Reconstruct cash and test primal feasibility and all dual conditions."""
    principal = INITIAL
    deposits = []
    for t, c in enumerate(consumption):
        if c <= 0:
            return None
        principal = GROSS[t] * principal + income[t] - c
        if t == T or mask & (1 << t):
            if principal != 0:
                raise ArithmeticError("Block budget failed at date %s" % t)
        if principal < 0:
            return None
        if t < T:
            deposits.append(principal)
    marginal = tuple(w / c for w, c in zip(WEIGHT, consumption))
    multipliers = tuple(marginal[t] - BETA * GROSS[t + 1] * marginal[t + 1]
                        for t in range(T))
    if any(mu < 0 or mu * s != 0 for s, mu in zip(deposits, multipliers)):
        return None
    return consumption, tuple(deposits), marginal, multipliers


def decimal(q):
    return Decimal(q.numerator) / Decimal(q.denominator)


def solve(amount):
    income = list(INCOME)
    income[3] += amount
    plans = set()
    for mask in range(1 << T):
        plan = certify(income, split_budget(income, mask), mask)
        if plan is not None:
            plans.add(plan)
    if len(plans) != 1:
        raise ArithmeticError("Expected exactly one certified allocation")
    c, s, marginal, mu = plans.pop()
    contributions = [decimal(BETA ** t * WEIGHT[t]) * decimal(c[t]).ln()
                     for t in range(T + 1)]
    path = []
    for t in range(T):
        opening = INITIAL if t == 0 else s[t - 1]
        path.append({
            "year": t,
            "opening_principal": opening,
            "income_including_contract": income[t],
            "cash": GROSS[t] * opening + income[t],
            "consumption": c[t],
            "saving": s[t],
            "slack": s[t],
            "multiplier": mu[t],
            "marginal_utility": marginal[t],
            "discounted_utility": contributions[t],
        })
    return {
        "contract_amount": amount,
        "path": path,
        "retirement_consumption": c[T],
        "retirement_discounted_utility": contributions[T],
        "welfare": sum(contributions),
        "binding_years": [t for t in range(T) if s[t] == 0],
        "strictly_binding_years": [t for t in range(T) if mu[t] > 0],
    }


def reference():
    contracts = {key: solve(amount) for key, amount in CONTRACTS.items()}
    a, b = contracts["A"], contracts["B"]
    switches = [t for t in range(T) if a["path"][t]["slack"] > 0
                and b["path"][t]["multiplier"] > 0]
    if not switches:
        raise ArithmeticError("No strictly slack to positive-multiplier transition")
    return {
        "question_sha256": "0235a50c15f21f8ef6328c31d81d1fc6c1d44f83fb5c63e8ab35b76965da4c22",
        "contracts": contracts,
        "B_minus_A": {
            "initial_consumption": b["path"][0]["consumption"] - a["path"][0]["consumption"],
            "welfare": b["welfare"] - a["welfare"],
            "slack_to_positive_multiplier_years": switches,
        },
    }


if __name__ == "__main__":
    with localcontext() as ctx:
        ctx.prec = 60
        print(json.dumps(reference(), default=float, allow_nan=False, indent=2))
