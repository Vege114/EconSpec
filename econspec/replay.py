"""Recompute a saved experiment from its inputs. No stored code is executed."""

from __future__ import annotations

import math
from decimal import Decimal

from . import heckscher, instruments, network, system, trade, varieties
from .analyses import ANALYSES
from .api import call_tool
from .model import SpecError, fields
from .policy import CANDIDATE_FIELDS
from .records import validate_record

_SUPPORTED = (
    *(entry.tool for entry in ANALYSES),
    "run_model",
    "run_research",
    "check_fiscal_lean",
    "export_fiscal_lean",
    "run_benchmarks",
    "run_trials",
    "reproduce_paper",
    "comparative_statics",
    "test_proposition",
    "audit_branches",
    "counterfactual",
    "search_counterexample",
    "solve_equilibrium",
    "compile_model",
    "check_lean",
    "check_certificate",
    "export_certificate",
    "export_cover",
    "check_cover",
    "scan_data_compute",
    "solve_extension",
    "check_paper_lean",
)


# These inputs are copied verbatim after conversion to binary64. Fiscal entries
# that are zero by construction must also stay zero, even for tiny subsidies.
_EXACT_COORDINATES = {
    "rate",
    "focus_rate",
    "eta1",
    "eta2",
    "phi",
    "chi_s",
    "chi_c",
    "gamma",
    "theta",
    "N",
    *instruments.SUBSIDIES,
    *instruments.OPTIONS,
    "government_balance",
    "budget",
    "precision",
}
# Unit-free residuals and signed log utilities can have cancellation near zero.
# Prices, quantities and transfers may genuinely be many orders below one.
_LEVELS = {
    *CANDIDATE_FIELDS,
    *instruments.ACCOUNTS,
    "shadow_value",
    "gross",
    "net",
    "max_gross",
    "max_net",
    "max_subsidy",
    "labor_income",
    "data_income",
    "delta_subsidy",
    "delta_capacity_rent",
    "capacity",
    "tax_base",
    "revenue",
} - {"log_c", "W"}


_ALLOCATION_ROOTS = {
    network.KIND: ("candidate",),
    trade.KIND: ("candidate", "open", "restricted", "duty_free"),
    varieties.KIND: ("candidate", "baseline", "labor_barrier", "planner"),
    heckscher.KIND: ("candidate",),
}


def _allocation_level(kind, path):
    # Scope by the actual result structure: e.g. "open.countries" contains
    # quantities, whereas "reference_checks.open" contains residuals.
    relative = path.removeprefix("record.result.").removeprefix("solution.")
    parts = relative.split(".")
    if kind == heckscher.KIND:
        if parts[0] == "autarky":
            parts = parts[1:]
        elif parts[0] == "counterfactuals":
            parts = parts[2:]
    if not parts or parts[0] not in _ALLOCATION_ROOTS[kind]:
        return False
    if kind == network.KIND:
        return True
    if kind == heckscher.KIND and parts[1:2] == ["prices"]:
        return True
    return parts[-1] not in ("W", "net_exports", "residual")


def _compare(saved, computed, path: str, *, model=None) -> None:
    """Find a discrepancy, keeping JSON booleans distinct from integers."""
    # A browser serializes 1.0 as 1, and the CLI parses decimals losslessly.
    # Only the numeric backend produces floats. Leave exact strings unchanged.
    if (
        isinstance(computed, float)
        and type(saved) in (float, Decimal, int)
        and -1e308 <= saved <= 1e308
    ):
        key = path.rsplit(".", 1)[-1]
        kind = model.get("kind") if isinstance(model, dict) else None
        user_field = kind == system.KIND and any(
            f".{group}." in path for group in ("values", "multipliers", "objectives", "parameters")
        )
        funding_gap = (
            key == "tax" and path.startswith("record.result.cases[") and ".candidates[" in path
        )
        if (
            not user_field
            and (key in ("budget_slack", "capacity_slack", "relative_gap") or funding_gap)
            and (
                saved > 0,
                saved < 0,
            )
            != (
                computed > 0,
                computed < 0,
            )
        ):
            # Subtracting nearly equal amounts loses relative accuracy. The monetary
            # levels are still checked separately, and the side of the cap matters.
            raise SpecError("replay_mismatch", path, "The constraint margin changed sign.")
        level = (
            key in _LEVELS
            and ".differences." not in path
            and ".residuals." not in path
            and not funding_gap
        )
        if kind in _ALLOCATION_ROOTS:
            level = _allocation_level(kind, path)
        if user_field:
            level = ".values." in path and any(
                v["id"] == key and v["domain"] == "positive" for v in model["variables"]
            )
        if (
            (key in _EXACT_COORDINATES and not user_field and kind not in _ALLOCATION_ROOTS)
            or (
                key == "capacity"
                and not user_field
                and ".switches[" not in path
                and ".residuals." not in path
            )
            or (user_field and ".parameters." in path)
            or (level and computed == 0)
            or (path.startswith("record.result.axes[") and ".values[" in path)
        ):
            if Decimal(str(saved)) == Decimal(str(computed)):
                return
        elif math.isclose(
            saved,
            computed,
            rel_tol=1e-12,
            abs_tol=0 if level else 1e-13,
        ):
            return
    if type(saved) is type(computed):
        if isinstance(computed, dict) and saved.keys() == computed.keys():
            for key in computed:
                _compare(saved[key], computed[key], f"{path}.{key}", model=model)
            return
        if isinstance(computed, list) and len(saved) == len(computed):
            for i, item in enumerate(computed):
                _compare(saved[i], item, f"{path}[{i}]", model=model)
            return
        if not isinstance(computed, (list, dict)) and saved == computed:
            return
    raise SpecError("replay_mismatch", path, "Saved output differs from the recomputed result.")


def _recompute(record: dict) -> tuple[dict, dict]:
    version = validate_record(record)
    name, args, saved = record["tool"], record["arguments"], record["result"]
    if name not in _SUPPORTED:
        raise SpecError("unsupported_replay", "record.tool", "Use a record exported by the lab.")
    if "comparative_statics" in record and name != "counterfactual":
        raise SpecError(
            "unexpected_field", "record.comparative_statics", "Expected a transfer experiment."
        )
    if name == "run_research" and version == "1":
        # Historical releases did not distinguish the focus from the entire grid.
        from .research import run

        fields(args, "arguments", ("plan",))
        computed = run(args["plan"], legacy=True)
    else:
        computed = call_tool(name, args)
    report = {"status": "reproduced", "tool": name}
    if name in (
        "check_lean",
        "check_paper_lean",
        "check_certificate",
        "check_fiscal_lean",
        "check_cover",
    ):
        # The Lean version string contains a platform-specific target. Verify the
        # proof, bindings and axiom reports, and disclose both toolchain strings.
        if not isinstance(saved, dict) or not isinstance(saved.get("lean"), str):
            raise SpecError("missing_field", "record.result.lean", "Missing Lean version.")
        report.update(recorded_lean=saved["lean"], current_lean=computed["lean"])
        saved = {**saved, "lean": computed["lean"]}
    _compare(saved, computed, "record.result", model=args.get("model"))
    if "comparative_statics" in record:
        curve = record["comparative_statics"]
        try:
            amounts = [point["amount"] for point in curve["points"]]
        except (KeyError, TypeError) as exc:
            raise SpecError(
                "invalid_curve", "record.comparative_statics", "Missing curve points."
            ) from exc
        route = {k: v for k, v in args["transfer"].items() if k != "amount"}
        scan = call_tool(
            "comparative_statics", {"model": args["model"], "transfer": route, "amounts": amounts}
        )
        _compare(curve, scan, "record.comparative_statics")
        report["points"] = len(amounts)
    return report, computed


def replay(record: dict) -> dict:
    """Recompute economics and certificates. Matching records do not establish authorship."""
    return _recompute(record)[0]


def restore_research(record: dict) -> dict:
    """Rebuild a study from verified inputs using its original interpretation and template."""
    from .static_model import portable

    if record.get("tool") != "run_research":
        raise SpecError("unsupported_replay", "record.tool", "Expected a research record.")
    _, result = _recompute(record)
    return {**record, "arguments": portable(record["arguments"]), "result": result}
