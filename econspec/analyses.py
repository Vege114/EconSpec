"""Registrations shared by the CLI, tool registry, report writer and replay."""

from collections.abc import Callable
from dataclasses import dataclass

from . import choice, enclosures, estimation, financing, portfolio, regions
from .records import make_record


@dataclass(frozen=True, slots=True)
class Analysis:
    name: str
    tool: str
    export: str
    description: str
    schema: dict
    run: Callable[[dict], dict]

    def call(self, spec: dict, *, record: bool) -> dict:
        result = self.run(spec)
        return make_record(self.tool, spec, result) if record else result


ANALYSES = (
    Analysis(
        "estimate",
        "estimate_moments",
        "export_estimation",
        "Recover synthetic parameters, estimate weighted moments from annual accounts, "
        "evaluate held-out years and check pension welfare under alternative assumptions.",
        estimation.SCHEMA,
        estimation.run,
    ),
    Analysis(
        "regions",
        "scan_regions",
        "export_regions",
        "Scan two or three policy axes. Inspect verified witnesses and bracketed sign changes. "
        "Revised claims concern only the sampled grid.",
        regions.SCHEMA,
        regions.run,
    ),
    Analysis(
        "choose",
        "choose_policy",
        "export_choice",
        "Numerically select a subsidy rate subject to a budget. Compare the baseline "
        "optimum with the worst-case candidate across the supplied parameter perturbations.",
        choice.SCHEMA,
        choice.run,
    ),
    Analysis(
        "portfolio",
        "compare_portfolio",
        "export_portfolio",
        "Compare subsidies, data ownership, income taxes and permit rents under shocks. "
        "Rank a finite policy menu under a gross or net fiscal cap.",
        portfolio.SCHEMA,
        portfolio.run,
    ),
    Analysis(
        "finance",
        "finance_policy",
        "export_financing",
        "Search for data-income tax rates that finance a subsidy with endogenous sales. "
        "Compare welfare under lump-sum and distortionary finance at each capacity.",
        financing.SCHEMA,
        financing.run,
    ),
    Analysis(
        "enclose",
        "certify_box",
        "export_box",
        "Bound policy effects on closed parameter boxes. Check coverage, limits and unresolved leaves.",
        enclosures.SCHEMA,
        enclosures.run,
    ),
)
BY_COMMAND = {a.name: a for a in ANALYSES}
BY_TOOL = {name: a for a in ANALYSES for name in (a.tool, a.export)}
