"""Competitive equilibrium with leisure and a binding or slack labor cap.

Solve a one-owner allocation problem, decentralize its solution, then verify
the two price-taking agents' *separate* KKT systems and all market identities.
"""

from dataclasses import asdict, dataclass
from math import isclose, sqrt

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


def _agents(m: Economy, wage: float, income: float, scale: float):
    a = m.consumption_share
    household = _problem(
        "Household: consumption and leisure, with all firm profits",
        {"food": 1, "leisure": 1},
        {"food": {"log": a}, "leisure": {"log": 1 - a}},
        [
            {
                "id": "budget",
                "coefficients": {"food": scale, "leisure": scale * wage},
                "sense": "<=",
                "rhs": scale * income,
                "source": "wage * time + profit" if scale == 1 else "1000 * (wage * time + profit)",
            }
        ],
    )
    firm = _problem(
        "Firm: sell food at unit price, pay wage for labor",
        {"labor": 1},
        {"labor": {"sqrt": scale * m.productivity, "linear": -scale * wage}},
        [_cap(m)],
    )
    return household, firm


def _natural_labor(m: Economy) -> float:
    """Zero of the unconstrained marginal utility of labor, in model units."""
    return m.consumption_share * m.time / (2 - m.consumption_share)


def _refine_allocation(m: Economy) -> dict:
    """Polish the generated KKT solution when adjacent faces are close together.

    Near a switch, a small absolute residual can admit *both* active sets.
    Use the sign of the marginal utility at the cap to choose the face, then
    solve the two linear equalities on that face and check the original KKT.
    """
    problem = _allocation(m)
    result = opt.solve(problem)
    free = _natural_labor(m)
    binding = m.capacity <= free
    labor = min(m.capacity, free)
    leisure = m.time - labor
    a = m.consumption_share
    # Factor the difference before dividing to preserve small shadow prices.
    multiplier = (2 - a) * (free - labor) / (2 * labor * leisure)
    original = result["candidate"]
    if (
        result["converged"]
        and ("capacity" in result["checks"]["binding"]) == binding
        and isclose(original["values"]["labor"], labor, rel_tol=1e-13)
        and original["values"]["labor"] <= m.capacity
        and isclose(original["multipliers"]["capacity"], multiplier, rel_tol=1e-12)
    ):
        return result
    candidate = {
        "values": {"labor": labor, "leisure": leisure},
        "multipliers": {
            "time": (1 - a) / leisure,
            "capacity": multiplier,
            "lower.labor": 0.0,
            "lower.leisure": 0.0,
        },
    }
    checks = opt.verify(problem, candidate)
    checks["binding"] = ["capacity"] if binding else []
    result.update(
        candidate=candidate,
        checks=checks,
        converged=checks["valid"],
        status=checks["status"] if checks["valid"] else "not_converged",
    )
    result["solver"].update(
        refinement="analytic_capacity_kkt",
        termination="verified_kkt" if checks["valid"] else "no_verified_kkt_found",
    )
    return result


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
    # In the supported corner of low productivity and long time endowment,
    # the wage can be below the generic optimizer's coefficient floor. Use
    # thousandths of the consumption good and transform the two duals too.
    scale = 1000.0 if wage < 1e-9 else 1.0
    try:
        household, firm = _agents(m, wage, income, scale)
        consumer = opt.verify(
            household,
            {
                "values": {"food": food, "leisure": leisure},
                "multipliers": {"budget": mu / scale, "lower.food": 0, "lower.leisure": 0},
            },
        )
        producer = opt.verify(
            firm,
            {
                "values": {"labor": labor},
                "multipliers": {"capacity": scale * shadow, "lower.labor": 0},
            },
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
    # A near-zero complementarity product alone cannot distinguish a binding
    # cap with a positive multiplier from an infeasible, uncapped allocation.
    free = _natural_labor(m)
    correct_face = (
        labor <= m.capacity
        and isclose(labor, min(free, m.capacity), rel_tol=opt.TOLERANCE)
        and (shadow > 0 if m.capacity < free else shadow == 0)
    )
    if m.capacity < free and correct_face:
        # Compare the shadow in output units, without subtracting the two
        # nearly equal marginal values of labor.
        a = m.consumption_share
        expected = (
            m.productivity
            * (2 - a)
            * (free - m.capacity)
            / (2 * a * sqrt(m.capacity) * (m.time - m.capacity))
        )
        correct_face = isclose(shadow, expected, rel_tol=opt.TOLERANCE)
    feasible = (
        consumer["feasible"]
        and producer["feasible"]
        and labor <= m.capacity
        and max(map(abs, gaps.values())) <= opt.TOLERANCE
    )
    maximum = max(*map(abs, gaps.values()), consumer["max_residual"], producer["max_residual"])
    return {
        "valid": feasible and correct_face and consumer["valid"] and producer["valid"],
        "feasible": feasible,
        **({"reason": "capacity_regime"} if not correct_face else {}),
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
    allocation = _refine_allocation(m)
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
        "capacity_binding": m.capacity <= _natural_labor(m),
    }
