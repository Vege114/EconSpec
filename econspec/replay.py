"""Recompute a saved experiment from its inputs. No stored code is executed."""

from __future__ import annotations

import math
from decimal import Decimal

from .api import call_tool
from .model import SpecError, fields

_SUPPORTED = (
    "run_model",
    "run_benchmarks",
    "test_proposition",
    "audit_branches",
    "counterfactual",
    "search_counterexample",
    "solve_equilibrium",
    "compile_model",
    "check_lean",
    "check_certificate",
    "export_certificate",
    "scan_data_compute",
    "solve_extension",
    "check_paper_lean",
)


def _compare(saved, computed, path: str) -> None:
    """Find a discrepancy, keeping JSON booleans distinct from integers."""
    # A browser serializes 1.0 as 1, and the CLI parses decimals losslessly.
    # Only the numeric backend produces floats. Leave exact strings unchanged.
    if (
        isinstance(computed, float)
        and type(saved) in (float, Decimal, int)
        and -1e308 <= saved <= 1e308
        and math.isclose(saved, computed, rel_tol=1e-12, abs_tol=1e-13)
    ):
        return
    if type(saved) is type(computed):
        if isinstance(computed, dict) and saved.keys() == computed.keys():
            for key in computed:
                _compare(saved[key], computed[key], f"{path}.{key}")
            return
        if isinstance(computed, list) and len(saved) == len(computed):
            for i, item in enumerate(computed):
                _compare(saved[i], item, f"{path}[{i}]")
            return
        if not isinstance(computed, (list, dict)) and saved == computed:
            return
    raise SpecError("replay_mismatch", path, "Saved output differs from the recomputed result.")


def replay(record: dict) -> dict:
    """Recompute economics and certificates. Matching records do not establish authorship."""
    fields(record, "record", ("tool", "arguments", "result"), ("comparative_statics",))
    name, args, saved = record["tool"], record["arguments"], record["result"]
    if name not in _SUPPORTED:
        raise SpecError("unsupported_replay", "record.tool", "Use a record exported by the lab.")
    if "comparative_statics" in record and name != "counterfactual":
        raise SpecError(
            "unexpected_field", "record.comparative_statics", "Expected a transfer experiment."
        )
    computed = call_tool(name, args)
    report = {"status": "reproduced", "tool": name}
    if name in ("check_lean", "check_paper_lean", "check_certificate"):
        # The Lean version string contains a platform-specific target. Verify the
        # proof, bindings and axiom reports, and disclose both toolchain strings.
        if not isinstance(saved, dict) or not isinstance(saved.get("lean"), str):
            raise SpecError("missing_field", "record.result.lean", "Missing Lean version.")
        report.update(recorded_lean=saved["lean"], current_lean=computed["lean"])
        saved = {**saved, "lean": computed["lean"]}
    _compare(saved, computed, "record.result")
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
    return report
