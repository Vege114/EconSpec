"""Strict, lossless JSON ingress shared by local CLI and HTTP calls."""

import json
from decimal import Decimal, InvalidOperation

from .model import SpecError

MAX_INPUT = 4 * 1024 * 1024


def _unique(pairs: list[tuple[str, object]]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise SpecError("duplicate_key", "json", f"Repeated key {key!r}.")
        obj[key] = value
    return obj


def _invalid(token: str):
    raise SpecError("invalid_number", "json", f"{token} is not a JSON number.")


def decode_json(data: bytes) -> dict:
    if len(data) > MAX_INPUT:
        raise SpecError("input_too_large", "json", "Limit the request to 4 MiB.")
    try:
        value = json.loads(
            data.decode("utf-8-sig"),
            object_pairs_hook=_unique,
            parse_float=Decimal,
            parse_constant=_invalid,
        )
    except SpecError:
        raise
    except (ValueError, InvalidOperation, RecursionError) as exc:
        raise SpecError("invalid_json", "json", f"Expected UTF-8 JSON. {exc}") from exc
    if not isinstance(value, dict):
        raise SpecError("expected_object", "json", "Supply a JSON object.")
    return value


def encode_json(value: object, *, pretty: bool = False) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2 if pretty else None)
