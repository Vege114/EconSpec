"""Recompute a saved experiment from its inputs. No stored code is executed."""

from __future__ import annotations

import math
from dataclasses import replace
from decimal import Decimal
from sys import float_info

from . import (
    aiyagari,
    climate,
    dynamic,
    estimation,
    heckscher,
    instruments,
    knowledge_growth,
    melitz,
    network,
    olg,
    ramsey,
    romer,
    solow,
    system,
    trade,
    varieties,
)
from .analyses import ANALYSES
from .api import call_tool
from .model import SpecError, fields
from .policy import CANDIDATE_FIELDS
from .records import validate_record

_SUPPORTED = (
    *(entry.tool for entry in ANALYSES),
    "ask",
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
_MAX_NUMBER = Decimal.from_float(float_info.max)


def _in_float_range(value):
    if type(value) is Decimal:
        return value.is_finite() and value.copy_abs() <= _MAX_NUMBER
    return type(value) in (float, int) and -float_info.max <= value <= float_info.max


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
    # On the SDK -> JSON -> CLI route, a floating input is decoded as
    # Decimal. The compiled copy of the exact same primitive uses its
    # lossless decimal spelling. Never apply this rule to result values.
    if (
        type(saved) is Decimal
        and type(computed) is str
        and isinstance(model, dict)
        and model.get("kind") in (system.KIND, dynamic.KIND)
        and path.startswith("record.result.compiled.model.")
        and str(saved) == computed
    ):
        return
    # A browser serializes 1.0 as 1, and the CLI parses decimals losslessly.
    # Only the numeric backend produces floats. Leave exact strings unchanged.
    if isinstance(computed, float) and _in_float_range(saved):
        key = path.rsplit(".", 1)[-1]
        kind = model.get("kind") if isinstance(model, dict) else None
        if kind in (system.KIND, dynamic.KIND):
            # An equation id is a single user key even if it contains periods.
            # A constraint called "rate" is unrelated to the fiscal rate input.
            if ".compiled.model." in path or path.startswith(
                (
                    "record.result.model.",
                    "record.result.compiled.parameters.",
                    "record.result.parameters.",
                )
            ):
                matches = Decimal(str(saved)) == Decimal(str(computed))
            else:
                positive = ".candidate.values." in path and any(
                    v["id"] == key and v["domain"] == "positive" for v in model["variables"]
                )
                matches = math.isclose(
                    saved, computed, rel_tol=1e-12, abs_tol=0 if positive else 1e-13
                )
            if matches:
                return
            raise SpecError("replay_mismatch", path, "Saved system output changed.")
        funding_gap = (
            key == "tax" and path.startswith("record.result.cases[") and ".candidates[" in path
        )
        if (key in ("budget_slack", "capacity_slack", "relative_gap") or funding_gap) and (
            saved > 0,
            saved < 0,
        ) != (
            computed > 0,
            computed < 0,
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
        # Decimal backends publish deterministic levels.
        # Near the income, investment and discount boundaries, accepting a
        # small relative change in a gross factor can erase the net margin.
        if kind in (
            climate.KIND,
            knowledge_growth.KIND,
            olg.KIND,
            melitz.KIND,
            romer.KIND,
            solow.KIND,
        ):
            if Decimal(str(saved)) == Decimal(str(computed)):
                return
            raise SpecError("replay_mismatch", path, "The published dynamic path changed.")
        if kind == ramsey.KIND:
            # The series include signed investment and saving. Even a tiny
            # amount has an economically meaningful sign and may be exactly zero.
            level = (key.endswith("]") and (".candidate." in path or ".baseline." in path)) or (
                ".steady_state." in path and key != "euler_residual"
            )
        if kind in _ALLOCATION_ROOTS:
            level = _allocation_level(kind, path)
        # Budget equations can be named "budget", "household.budget" or
        # "households.A.budget". Only their residuals use the error tolerance.
        budget_residual = key == "budget" and ".residuals." in path
        if (
            (key in _EXACT_COORDINATES and not budget_residual and kind not in _ALLOCATION_ROOTS)
            or (key == "capacity" and ".switches[" not in path and ".residuals." not in path)
            or (
                kind == ramsey.KIND
                and (".compiled.model." in path or path.startswith("record.result.model."))
            )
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


def _audit_path(model, saved, path):
    if saved["candidate"] is None or not saved["checks"]["valid"]:
        return
    backend = {dynamic.KIND: dynamic, aiyagari.KIND: aiyagari, climate.KIND: climate}[model["kind"]]
    try:
        audit = backend.verify(backend.parse(model), saved["candidate"])
        if audit["valid"]:
            _compare(saved["checks"], audit, path + ".checks", model=model)
            return
    except SpecError:
        pass
    raise SpecError(
        "replay_mismatch",
        path + ".candidate",
        "The archived allocation fails its own independent checks.",
    )


def _audit_system(model, saved, path):
    """A small change in a level may produce a large first-order error."""
    problem = system.parse(model)
    points = (
        [(path, saved)]
        if saved["candidate"] is not None
        else [(f"{path}.candidates[{i}]", item) for i, item in enumerate(saved["candidates"])]
    )
    for prefix, point in points:
        try:
            check = system.verify(problem, point["candidate"])
            if check["valid"]:
                if "optimality" in point["checks"]:
                    _compare(
                        point["checks"]["optimality"],
                        check["optimality"],
                        f"{prefix}.checks.optimality",
                        model=model,
                    )
                continue
        except SpecError:
            pass
        raise SpecError(
            "replay_mismatch",
            f"{prefix}.candidate",
            "The saved candidate fails the original first-order or market conditions.",
        )


def _audit_ramsey(model, saved, path):
    # A small relative perturbation of the capital stock can overwhelm net
    # investment. Check the equations on the saved path as well as the new one.
    m = ramsey.parse(model)
    for side, scenario in (
        ("candidate", m),
        ("baseline", replace(m, productivity=m.baseline_productivity)),
    ):
        try:
            if ramsey.verify(scenario, saved[side])["valid"]:
                continue
        except SpecError:
            pass
        raise SpecError(
            "replay_mismatch", f"{path}.{side}", "The saved Ramsey path fails its own audit."
        )
    # Subtract the published binary64 levels, not a second platform's solve.
    for key, series in saved["candidate"].items():
        if not isinstance(series, list):
            continue
        diff = "delta_" + key
        for i, (x, y) in enumerate(zip(series, saved["baseline"][key], strict=True)):
            if float(saved["comparison"][diff][i]) != float(x) - float(y):
                raise SpecError(
                    "replay_mismatch",
                    f"{path}.comparison.{diff}[{i}]",
                    "The saved change does not match the two paths.",
                )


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
    model = args["review"]["model"] if name == "ask" and "review" in args else args.get("model")
    if name in ("run_model", "solve_equilibrium") and model.get("kind") == system.KIND:
        original = (
            saved.get("solution") if name == "run_model" and isinstance(saved, dict) else saved
        )
        old_solver = original.get("solver") if isinstance(original, dict) else None
        if isinstance(old_solver, dict) and "best_response_audit" not in old_solver:
            # Pre-v2.3 exports have neither an audit version nor per-agent
            # assessments. Missing evidence in versioned results must fail.
            current = computed["solution"] if name == "run_model" else computed
            current["solver"].pop("best_response_audit")
            for point in current.get("candidates", [current]):
                point["checks"].pop("optimality", None)
    _compare(saved, computed, "record.result", model=model)
    if name == "estimate_moments" and not estimation.verify(args, saved)["valid"]:
        raise SpecError(
            "replay_mismatch",
            "record.result",
            "The saved estimates or policy cases fail independent verification.",
        )
    if name == "test_proposition" and "observation" in args["comparison"]:
        from .dynamic_claim import audit_saved

        audit_saved(args, saved)
    if name in ("run_model", "solve_equilibrium"):
        audit = {
            ramsey.KIND: _audit_ramsey,
            system.KIND: _audit_system,
            dynamic.KIND: _audit_path,
            aiyagari.KIND: _audit_path,
            climate.KIND: _audit_path,
        }.get(args["model"].get("kind"))
        if audit:
            if name == "run_model":
                audit(args["model"], saved["solution"], "record.result.solution")
            else:
                audit(args["model"], saved, "record.result")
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
    if isinstance(record, dict) and "record" in record and "tool" not in record:
        from .delivery import verify_delivery

        return verify_delivery(record)
    return _recompute(record)[0]


def restore_research(record: dict) -> dict:
    """Rebuild a study from verified inputs using its original interpretation and template."""
    from .static_model import portable

    if record.get("tool") != "run_research":
        raise SpecError("unsupported_replay", "record.tool", "Expected a research record.")
    _, result = _recompute(record)
    return {**record, "arguments": portable(record["arguments"]), "result": result}
