"""Derive reported values from named, already verified experiment records.

Each leaf is a result path or a numeric constant. Paths traverse JSON containers
only. A reference documents the calculation, not its economic relevance.
"""

from __future__ import annotations

import math
import operator
import re
from decimal import Decimal

from . import delivery_sources
from .model import SpecError, fields, identifier, rational

MAX_FIELDS = 256
MAX_DEPTH = 16
MAX_NODES = 256
MAX_PATH = 512
_INDEX = re.compile(r"0|[1-9][0-9]{0,8}")
_BRACKET = re.compile(r"(?<=[^.\[])\[([0-9]+)\](?=[.\[]|$)")
_UNARY = {"log": math.log, "exp": math.exp, "abs": abs}
_BINARY = {"sub": operator.sub, "div": operator.truediv, "pow": math.pow}
_MANY = {"add": math.fsum, "mul": math.prod, "min": min, "max": max}


def _number(value, path):
    if isinstance(value, str):
        # Exact prices and wages may be much longer than individual model inputs.
        value = rational(value, path, digits=512)
    elif type(value) not in (int, float, Decimal):
        raise SpecError("invalid_number", path, "Select a numeric scalar or a fraction.")
    try:
        number = float(value)
        if not math.isfinite(number) or (number == 0 and value != 0):
            raise ValueError
        return number
    except (ValueError, ArithmeticError) as exc:
        raise SpecError("invalid_number", path, "Value outside floating-point range.") from exc


def _reference(records, ref, path):
    if len(ref) > MAX_PATH:
        raise SpecError("invalid_source", path, f"Limit result paths to {MAX_PATH} characters.")
    ref = _BRACKET.sub(r".\1", ref)
    name, *parts = ref.split(".")
    if not parts or not all(parts) or "[" in ref or "]" in ref:
        raise SpecError("invalid_source", path, "Use a record name followed by a result path.")
    if name not in records:
        raise SpecError("unknown_record", path, f"No record named {name!r}.")
    record = records[name]
    if record.get("tool") == "run_model" and parts[0] != "solution":
        raise SpecError("invalid_source", path, "Select a run_model output under solution.")
    relative = parts[1:] if record.get("tool") == "run_model" else parts
    if relative and (
        relative[0] in ("start", "solver", "iterations", "initial_guess", "tolerance")
        or relative[:2] == ["checks", "tolerance"]
    ):
        raise SpecError("invalid_source", path, "Use a solved quantity, not a solver diagnostic.")
    value = record["result"]
    for i, key in enumerate(parts):
        if isinstance(value, dict):
            if key in value:
                value = value[key]
                continue
            # Bound multipliers can have names such as 'lower.labor'.
            remaining = ".".join(parts[i:])
            if remaining in value:
                value = value[remaining]
                break
        elif isinstance(value, list) and _INDEX.fullmatch(key) and int(key) < len(value):
            value = value[int(key)]
            continue
        raise SpecError("unknown_result", path, f"Cannot resolve {ref!r} at {key!r}.")
    return _number(value, path), delivery_sources.reference(ref)


def _calculate(op, args, path):
    try:
        if op in _UNARY and len(args) == 1:
            value = _UNARY[op](*args)
        elif op in delivery_sources.COMPARISONS and len(args) == 2:
            value = float(delivery_sources.COMPARISONS[op](*args))
        elif op in _BINARY and len(args) == 2:
            value = _BINARY[op](*args)
        elif op in _MANY and len(args) >= 2:
            value = _MANY[op](args)
        else:
            raise TypeError
        if not math.isfinite(value) or (
            value == 0
            and (op == "exp" or (op in ("div", "pow") and args[0]) or (op == "mul" and all(args)))
        ):
            raise ArithmeticError
        return value
    except TypeError as exc:
        raise SpecError(
            "invalid_expression", path, "Check the operation and argument count."
        ) from exc
    except (ValueError, ArithmeticError) as exc:
        raise SpecError("invalid_expression", path, f"Undefined or out-of-range {op}.") from exc


def _evaluate(records, expr, path):
    remaining = MAX_NODES

    def visit(node, where, depth):
        nonlocal remaining
        remaining -= 1
        if depth > MAX_DEPTH or remaining < 0:
            raise SpecError("invalid_expression", where, "Simplify the source expression.")
        if isinstance(node, str):
            return _reference(records, node, where)
        if not isinstance(node, dict):
            value = _number(node, where)
            return value, delivery_sources.constant(value)
        fields(node, where, ("op", "args"))
        op, args = node["op"], node["args"]
        if not isinstance(op, str) or not isinstance(args, list) or not 1 <= len(args) <= 16:
            raise SpecError("invalid_expression", where, "Provide an operation and 1–16 arguments.")
        parts = [visit(arg, f"{where}.args[{i}]", depth + 1) for i, arg in enumerate(args)]
        value = _calculate(op, [v for v, _ in parts], where)
        return value, delivery_sources.combine(op, [form for _, form in parts], value)

    value, form = visit(expr, path, 0)
    return value, delivery_sources.records_used(form)


def resolve_values(records: dict, sources: dict) -> dict[str, float]:
    """Resolve result paths and JSON arithmetic, requiring evidence for each field.

    The prefixes base_ and alt_ select the exact record or, if absent, a
    member of its group, e.g. base_old and base_new for two alternatives.
    A single joint record may supply both when the model solves them together.
    """
    if not isinstance(records, dict) or not records:
        raise SpecError("missing_record", "records", "Supply named experiment records.")
    for name, record in records.items():
        identifier(name, "record")
        if not isinstance(record, dict) or not isinstance(record.get("result"), dict):
            raise SpecError("invalid_record", f"record.{name}", "Supply a complete result.")
    if not isinstance(sources, dict) or not 1 <= len(sources) <= MAX_FIELDS:
        raise SpecError("invalid_source", "sources", f"Provide 1–{MAX_FIELDS} source expressions.")
    values, referenced = {}, set()
    joint = records.keys() == {"joint"}
    for field, expr in sources.items():
        identifier(field, "sources")
        path = f"sources.{field}"
        values[field], used = _evaluate(records, expr, path)
        if not used:
            raise SpecError(
                "missing_source",
                path,
                "Derive the field from a result. Zero weights and cancelled terms do not count.",
            )
        if not joint and field.startswith(("base_", "alt_")):
            prefix = field.partition("_")[0]
            if prefix in records:
                matched = prefix in used
            else:
                matched = any(
                    name.startswith(prefix + "_") and len(name) > len(prefix) + 1 for name in used
                )
            if not matched:
                raise SpecError(
                    "wrong_scenario", path, f"Reference a result from the {prefix!r} scenario."
                )
        referenced.update(used)
    for name in records:
        if name not in referenced:
            raise SpecError(
                "unused_record", f"record.{name}", "No reported value uses this record."
            )
    return values
