"""Build and replay evidence for new AI deliveries, independently of protocol v2."""

from copy import deepcopy
from decimal import Decimal
from math import isclose

from .api import call_tool
from .delivery_prompt import validate_task
from .delivery_review import review_usage
from .delivery_values import _number, resolve_values
from .model import SpecError, fields, identifier
from .replay import _recompute

MAX_SCENARIOS = 16
_RECORD_KEYS = ("tool", "arguments", "result")
_TOOLS = ("run_model", "solve_equilibrium")


def _names(items):
    if not isinstance(items, dict) or not 1 <= len(items) <= MAX_SCENARIOS:
        raise SpecError("invalid_scenarios", "record", "Provide 1–16 named scenarios.")
    for name in items:
        identifier(name, "record")
        if name in _RECORD_KEYS:
            raise SpecError("reserved_name", f"record.{name}", "Choose a scenario name.")
    return items


def _records(raw):
    if isinstance(raw, list):
        if len(raw) != 2:
            raise SpecError("ambiguous_records", "record", "Use [base, alt] or a named object.")
        raw = {"base": raw[0], "alt": raw[1]}
    elif isinstance(raw, dict) and any(k in raw for k in _RECORD_KEYS):
        raw = {"joint": raw}
    return _names(raw)


def _check_solution(name, record):
    result = record["result"]
    solution = result["solution"] if record["tool"] == "run_model" else result
    checks = solution.get("checks")
    if (
        solution.get("converged") is False
        or solution.get("status") in ("rejected", "not_converged", "failed")
        or (isinstance(checks, dict) and checks.get("valid") is False)
    ):
        raise SpecError("invalid_solution", f"record.{name}", "Check the model and convergence.")


def _replay_all(raw):
    verified = {}
    for name, record in _records(raw).items():
        path = f"record.{name}"
        fields(record, path, _RECORD_KEYS, ("format_version",))
        if record["tool"] not in _TOOLS:
            raise SpecError(
                "unsupported_record_tool",
                path + ".tool",
                "Supply a run_model or solve_equilibrium record, not a Python tool log.",
            )
        fields(record["arguments"], path + ".arguments", ("model",))
        try:
            # Resolve paths against freshly recomputed results, even for a saved
            # number that falls inside the record comparison tolerance.
            _, result = _recompute(record)
        except SpecError as exc:
            suffix = exc.path.removeprefix("record.")
            raise SpecError(exc.code, f"{path}.{suffix}", exc.message) from exc
        verified[name] = {**record, "result": result}
        _check_solution(name, verified[name])
    return verified


def replay_records(record) -> dict:
    """Check just the model records. This does not establish the origin of answers."""
    verified = _replay_all(record)
    return {"status": "records_replayed", "records": _tools(verified)}


def _tools(records):
    return {name: record["tool"] for name, record in records.items()}


def _claims(claims, path):
    if not isinstance(claims, list) or any(x is not None and type(x) is not bool for x in claims):
        raise SpecError("invalid_claims", path, "Supply an array of booleans or nulls.")
    return list(claims)


def _portable(expr):
    # CLI decimal constants stay numeric. Strings have a different meaning (paths).
    if isinstance(expr, Decimal):
        return _number(expr, "sources")
    if isinstance(expr, dict):
        return {k: _portable(v) for k, v in expr.items()}
    if isinstance(expr, list):
        return [_portable(v) for v in expr]
    return expr


def build_delivery(models: dict, sources: dict, claims=None) -> dict:
    """Solve every model and derive all reported values without a user-supplied answer."""
    records = {}
    for name, model in _names(models).items():
        try:
            records[name] = call_tool("export_experiment", {"model": model})
        except SpecError as exc:
            raise SpecError(exc.code, f"models.{name}.{exc.path}", exc.message) from exc
        _check_solution(name, records[name])
    values = resolve_values(records, sources)
    return {
        "record": records,
        "sources": _portable(sources),
        "values": values,
        "claims": _claims([] if claims is None else claims, "claims"),
    }


def _compare_values(values, computed, path):
    fields(values, path, tuple(computed))
    for name, value in values.items():
        key = f"{path}.{name}"
        if type(value) not in (int, float, Decimal):
            raise SpecError("invalid_number", key, "Provide a finite JSON number.")
        actual = _number(value, key)
        target = _number(computed[name], key)
        if (actual > 0, actual < 0) != (target > 0, target < 0) or not isclose(
            actual, target, abs_tol=1e-9, rel_tol=1e-8
        ):
            raise SpecError("value_mismatch", key, "Value differs from the replayed calculation.")


def verify_delivery(
    delivery: dict, *, expected: dict | None = None, task: dict | None = None
) -> dict:
    """Check numerical provenance and optionally compare to a separate first receipt."""
    fields(delivery, "delivery", ("record", "sources", "values", "claims"))
    claims = _claims(delivery["claims"], "claims")
    if task is not None:
        validate_task(task)
        fields(delivery["values"], "values", tuple(task["fields"]))
        if len(task["claims"]) != len(claims):
            raise SpecError("claim_count", "claims", "Answer each proposition in order.")
    records = _replay_all(delivery["record"])
    values = resolve_values(records, delivery["sources"])
    _compare_values(delivery["values"], values, "values")
    if expected is not None:
        fields(expected, "receipt", ("values", "claims"))
        _compare_values(expected["values"], delivery["values"], "receipt.values")
        if _claims(expected["claims"], "receipt.claims") != claims:
            raise SpecError("claim_mismatch", "receipt.claims", "Claims differ from the receipt.")
    return {
        "status": "reproduced",
        "records": _tools(records),
        "values": values,
        "claims": claims,
        "task_checked": task is not None,
        "receipt_checked": expected is not None,
    }


def review_delivery(
    delivery: dict, *, expected: dict, assessment: dict, task: dict | None = None
) -> dict:
    """Combine replay with a separate reviewer's findings, never a self-attestation."""
    fields(expected, "receipt", ("values", "claims"))
    fields(
        assessment,
        "review",
        ("arm", "source", "self_check"),
        ("independent", "certificate_required", "certificate_valid"),
    )
    if assessment["arm"] == "C" and "certificate_required" not in assessment:
        raise SpecError(
            "missing_field",
            "review.certificate_required",
            "Specify whether this case requires a certificate.",
        )
    replay = verify_delivery(delivery, expected=expected, task=task)
    return {**review_usage(**assessment), "assessment": deepcopy(assessment), "replay": replay}
