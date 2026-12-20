"""Self-contained model families with independent candidate checkers.

Every model accepted here participates in the same validation, compilation,
solver and portable experiment contracts. Candidate checkers do not solve.
"""

from dataclasses import dataclass
from types import ModuleType

from . import (
    aiyagari,
    automation,
    climate,
    dynamic,
    heckscher,
    incidence,
    instruments,
    knowledge_growth,
    melitz,
    network,
    new_keynesian,
    olg,
    ramsey,
    romer,
    solow,
    system,
    trade,
    varieties,
)


@dataclass(frozen=True, slots=True)
class Family:
    backend: ModuleType
    tool: str
    description: str

    @property
    def kind(self):
        return self.backend.KIND

    def run(self, name: str, model: dict) -> dict:
        parsed = self.backend.parse(model)
        if name == "validate_model":
            return {"valid": True, "model": parsed.to_dict()}
        if name == "compile_model":
            return self.backend.compile_problem(parsed)
        return self.backend.solve(parsed)


FAMILIES = (
    Family(
        climate,
        "verify_climate",
        "Check sector emissions, carbon-tax revenue, household rebates, investment and damage paths for both policies.",
    ),
    Family(
        romer,
        "verify_romer",
        "Check growth, production, patent prices, human capital assignment and research-subsidy finance at balanced growth.",
    ),
    Family(
        solow,
        "verify_solow",
        "Check production, replacement, consumption, capital transitions, both positive steady states, and golden-rule capital.",
    ),
    Family(
        aiyagari,
        "verify_aiyagari",
        "Check household policies against every feasible continuation segment, stationarity, assets and interest-rate clearing.",
    ),
    Family(
        dynamic,
        "verify_dynamic",
        "Re-evaluate conditional Euler equations, constraints, state inheritance, terminal utility and every market at each observed history.",
    ),
    Family(
        melitz,
        "verify_melitz",
        "Check firm selection, both zero-profit thresholds, free entry, productivity, resource use and welfare.",
    ),
    Family(
        new_keynesian,
        "verify_new_keynesian",
        "Audit Calvo price adjustment, policy feedback, local determinacy and both impulse responses against an independent closed form.",
    ),
    Family(
        automation,
        "verify_automation",
        "Check task-level labor and AI costs, licenses, permits, income and household budgets over exact fractions.",
    ),
    Family(
        knowledge_growth,
        "verify_knowledge_growth",
        "Check a knowledge path, household, firm, asset and government accounts, investment corners, Euler equations, balanced tail and infinite utility.",
    ),
    Family(
        ramsey,
        "verify_ramsey",
        "Check consumption, saving, prices, Euler equations, production, terminal preferences and finite-horizon welfare along the given productivity path.",
    ),
    Family(
        olg,
        "verify_olg",
        "Check two overlapping-generation paths, pay-as-you-go budgets, savings, stationary allocations and welfare changes by cohort.",
    ),
    Family(
        system,
        "verify_system",
        "Check an economic system candidate against the original objectives, constraints, equations and omitted markets. This does not prove optimality.",
    ),
    Family(
        instruments,
        "verify_instruments",
        "Check three subsidies, income tax, data ownership, permit rents and physical capacity.",
    ),
    Family(
        incidence,
        "verify_incidence",
        "Check each household's optimal sharing, income, ownership, tax burden and market clearing.",
    ),
    Family(
        network,
        "verify_network",
        "Check a multi-input production network, including intermediate usage, dividends and prices.",
    ),
    Family(
        heckscher,
        "verify_factor_trade",
        "Check each country's factor use, complementary production conditions and world goods clearing.",
    ),
    Family(
        trade,
        "verify_trade",
        "Check tariffs, iceberg losses, cross-border data licenses and country budgets.",
    ),
    Family(
        varieties,
        "verify_varieties",
        "Check markups, entry, variety choice, household income, unit costs and resources.",
    ),
)
BY_KIND = {family.kind: family for family in FAMILIES}
CHECKERS = {
    family.tool: (
        family.description,
        {"model": family.backend.MODEL_SCHEMA, "candidate": family.backend.CANDIDATE_SCHEMA},
        family.backend.parse,
        family.backend.verify,
    )
    for family in FAMILIES
}
CHECKERS["verify_constrained_planner"] = (
    "Check the planner's resource choices, shadow value and innovation compute cap.",
    {"model": instruments.MODEL_SCHEMA, "candidate": instruments.PLANNER_SCHEMA},
    instruments.parse,
    instruments.verify_planner,
)
