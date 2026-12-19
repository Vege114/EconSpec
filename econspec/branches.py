"""Distinguish accounting identities from price and capacity inequalities."""

from .data_compute import TOL
from .extensions import run_extension
from .model import SpecError


def audit(scenario: dict) -> dict:
    if not isinstance(scenario, dict) or scenario.get("kind") not in ("resale", "synthesis"):
        raise SpecError("unsupported_branch", "scenario.kind", "Select resale or synthesis.")
    branches = {}
    for key, row in run_extension(scenario).items():
        price = row.get("price_passed", row.get("price_test_passed"))
        capacity = row.get("case_passed")
        available = row.get("available", True)
        tests = {
            "equalities": available and row["residual"] <= TOL,
            "price": price,
            "branch_condition": capacity,
        }
        failed = [name for name, passed in tests.items() if passed is False]
        branches[key] = {
            "status": (
                "unavailable" if not available else "rejected" if failed else "passed_checks"
            ),
            "tests": tests,
            "failed": failed,
            "candidate": row,
        }
    return {
        "branches": branches,
        "tolerance": TOL,
        "scope": "Only listed branch conditions are tested. Null means not applicable.",
    }
