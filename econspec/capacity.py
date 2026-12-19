"""Competitive equilibrium with leisure and a binding or slack labor cap.

Solve a one-owner allocation problem, decentralize its solution, then verify
the two price-taking agents' *separate* KKT systems and all market identities.
"""

from dataclasses import asdict, dataclass
from math import sqrt

from . import optimization as opt
from .data_compute import number
from .model import SpecError, fields

KIND = "equilibrium.capacity"
PARAMETERS = ("time", "productivity", "consumption_share", "capacity")
QUANTITIES = ("labor", "leisure", "food", "wage", "profit", "shadow", "budget_multiplier")


@dataclass(frozen=True)
class Economy:
    time: float
    productivity: float
    consumption_share: float
    capacity: float

    def to_dict(self) -> dict:
        return {"kind": KIND, "parameters": asdict(self)}


def parse(raw: dict) -> Economy:
    fields(raw, "model", ("kind", "parameters"))
    if raw["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    values = {}
    for key, value in fields(raw["parameters"], "model.parameters", PARAMETERS).items():
        path = f"model.parameters.{key}"
        x = number(value, path)
        lo, hi = (0.001, 0.999) if key == "consumption_share" else (0.001, 1000)
        if not lo <= x <= hi:
            raise SpecError("numeric_range", path, f"Use a value in [{lo}, {hi}].")
        values[key] = x
    return Economy(**values)


def _problem(source, start, objective, constraints):
    return opt.parse(
        {
            "kind": opt.KIND,
            "source": source,
            "variables": [{"id": k, "start": x, "lower": 0} for k, x in start.items()],
            "objective": objective,
            "constraints": constraints,
        }
    )


def _cap(m):
    return {
        "id": "capacity",
        "coefficients": {"labor": 1},
        "sense": "<=",
        "rhs": m.capacity,
        "source": "model.parameters.capacity",
    }


def _allocation(m: Economy):
    a = m.consumption_share
    return _problem(
        "Substitute food = productivity * sqrt(labor) into household utility",
        {"labor": min(m.capacity, m.time / 2), "leisure": m.time / 2},
        {"labor": {"log": a / 2}, "leisure": {"log": 1 - a}},
        [
            {
                "id": "time",
                "coefficients": {"labor": 1, "leisure": 1},
                "sense": "=",
                "rhs": m.time,
                "source": "model.parameters.time",
            },
            _cap(m),
        ],
    )


def _agents(m: Economy, wage: float, income: float):
    a = m.consumption_share
    household = _problem(
        "Household: consumption and leisure, with all firm profits",
        {"food": 1, "leisure": 1},
        {"food": {"log": a}, "leisure": {"log": 1 - a}},
        [
            {
                "id": "budget",
                "coefficients": {"food": 1, "leisure": wage},
                "sense": "<=",
                "rhs": income,
                "source": "wage * time + profit",
            }
        ],
    )
    firm = _problem(
        "Firm: sell food at unit price, pay wage for labor",
        {"labor": 1},
        {"labor": {"sqrt": m.productivity, "linear": -wage}},
        [_cap(m)],
    )
    return household, firm


def compile_problem(m: Economy) -> dict:
    return {
        "model": m.to_dict(),
        "numeraire": "food",
        "allocation": opt.compile_problem(_allocation(m)),
        "recovery": {
            "technology": "food = productivity * sqrt(labor)",
            "wage": "wage = (1-share) * food / (share * leisure)",
            "ownership": "income = wage * time + profit",
            "profit": "profit = food - wage * labor",
            "shadow": "shadow = allocation_capacity_multiplier / budget_multiplier",
        },
        "verification": "Generate household and firm problems at recovered prices and check KKT separately.",
    }


def verify(m: Economy, candidate: dict) -> dict:
    fields(candidate, "candidate", QUANTITIES)
    q = {k: number(candidate[k], f"candidate.{k}") for k in QUANTITIES}
    labor, leisure, food, wage, profit, shadow, mu = (q[k] for k in QUANTITIES)
    if min(labor, leisure, food, wage, profit, mu) <= 0 or max(map(abs, q.values())) > 1e12:
        return {"valid": False, "feasible": False, "reason": "positivity_or_range"}
    income = wage * m.time + profit
    try:
        household, firm = _agents(m, wage, income)
        consumer = opt.verify(
            household,
            {
                "values": {"food": food, "leisure": leisure},
                "multipliers": {"budget": mu, "lower.food": 0, "lower.leisure": 0},
            },
        )
        producer = opt.verify(
            firm,
            {"values": {"labor": labor}, "multipliers": {"capacity": shadow, "lower.labor": 0}},
        )
    except SpecError as exc:
        if exc.code != "numeric_range":
            raise
        return {"valid": False, "feasible": False, "reason": "numeric_range"}
    gaps = {
        "time_market": leisure + labor - m.time,
        "food_market": food - m.productivity * sqrt(labor),
        "profit": profit - (m.productivity * sqrt(labor) - wage * labor),
        "budget": food + wage * leisure - income,
    }
    feasible = (
        consumer["feasible"]
        and producer["feasible"]
        and max(map(abs, gaps.values())) <= opt.TOLERANCE
    )
    maximum = max(*map(abs, gaps.values()), consumer["max_residual"], producer["max_residual"])
    return {
        "valid": feasible and consumer["valid"] and producer["valid"],
        "feasible": feasible,
        "residuals": gaps,
        "max_residual": maximum,
        "household": consumer,
        "firm": producer,
        "problems": {
            "household": opt.compile_problem(household),
            "firm": opt.compile_problem(firm),
        },
    }


def solve(m: Economy) -> dict:
    allocation = opt.solve(_allocation(m))
    if not allocation["converged"]:
        return {
            "status": "not_converged",
            "converged": False,
            "allocation": allocation,
            "checks": {"valid": False},
        }
    x = allocation["candidate"]
    labor, leisure = x["values"]["labor"], x["values"]["leisure"]
    food = m.productivity * sqrt(labor)
    mu = m.consumption_share / food
    wage = x["multipliers"]["time"] / mu
    candidate = {
        "labor": labor,
        "leisure": leisure,
        "food": food,
        "wage": wage,
        "profit": food - wage * labor,
        "budget_multiplier": mu,
        "shadow": x["multipliers"]["capacity"] / mu,
    }
    checks = verify(m, candidate)
    valid = checks["valid"]
    return {
        "status": "equilibrium" if valid else "not_converged",
        "converged": valid,
        "candidate": candidate,
        "allocation": allocation,
        "checks": checks,
        "capacity_binding": "capacity" in allocation["checks"]["binding"],
    }
