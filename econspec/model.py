"""Typed, validated IR for static Cobb–Douglas exchange economies."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import lcm
from typing import Any

KIND = "exchange.cobb_douglas"
MAX_GOODS = 12
MAX_AGENTS = 32
# Bound the size of the exact elimination, even for adversarial coprime denominators.
MAX_LCM_BITS = 256
MAX_DIGITS = 18
NAME_PATTERN = r"^[^\s./\\\[\]\x00-\x1f\x7f]{1,48}$"
NUMBER_PATTERN = (
    r"^[+-]?(?:[0-9]+/[1-9][0-9]*|(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?)$"
)


class SpecError(ValueError):
    """An actionable error for both programmatic clients and researchers."""

    def __init__(self, code: str, path: str, message: str):
        self.code, self.path, self.message = code, path, message
        super().__init__(f"{path}: {message}")

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "path": self.path, "message": self.message}


def rational(value: Any, path: str, *, digits: int = MAX_DIGITS) -> Fraction:
    """Interpret decimals as written, never as binary floating point fractions."""
    try:
        if isinstance(value, bool):
            raise TypeError
        if isinstance(value, (int, Fraction)):
            result = Fraction(value)
        else:
            if not isinstance(value, (str, float, Decimal)):
                raise TypeError
            token = str(value)
            if len(token) > 2 * digits + 8 or not re.fullmatch(NUMBER_PATTERN, token):
                raise ValueError
            result = Fraction(token)
    except (TypeError, ValueError, ZeroDivisionError, OverflowError) as exc:
        raise SpecError(
            "invalid_number", path, "Use a finite decimal or a fraction such as '2/3'."
        ) from exc
    if max(abs(result.numerator), result.denominator) >= 10**digits:
        raise SpecError(
            "number_too_large", path, f"Use at most {digits} digits per reduced integer."
        )
    return result


def fields(
    value: Any, path: str, required: tuple[str, ...], optional: tuple[str, ...] = ()
) -> dict:
    """Require exactly these keys, including all goods in a keyed vector."""
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise SpecError("expected_object", path, "Expected an object with string keys.")
    for key in required:
        if key not in value:
            raise SpecError("missing_field", f"{path}.{key}", f"Provide {key!r}.")
    for key in value:
        if key not in required and key not in optional:
            raise SpecError("unexpected_field", f"{path}.{key}", "Remove this unsupported field.")
    return value


def identifier(value: Any, path: str) -> str:
    if (
        not isinstance(value, str)
        or not value.isprintable()
        or not re.fullmatch(NAME_PATTERN, value)
    ):
        raise SpecError(
            "invalid_id",
            path,
            "Use 1–48 visible characters without spaces, dots, /, \\ or brackets.",
        )
    return value


def _goods(names: tuple[str, ...], numeraire: str) -> None:
    if not isinstance(names, tuple) or not 2 <= len(names) <= MAX_GOODS:
        raise SpecError("goods_count", "model.goods", f"List 2–{MAX_GOODS} goods.")
    for i, good in enumerate(names):
        identifier(good, f"model.goods[{i}]")
        if good in names[:i]:
            raise SpecError("duplicate_good", f"model.goods[{i}]", "Good names must be unique.")
    if numeraire not in names:
        raise SpecError("unknown_numeraire", "model.numeraire", "Select one of the listed goods.")


@dataclass(frozen=True, slots=True)
class Agent:
    id: str
    shares: tuple[Fraction, ...]
    endowment: tuple[Fraction, ...]


@dataclass(frozen=True, slots=True)
class Economy:
    """All vectors follow goods order. A valid Economy is safe to pass to the solver."""

    goods: tuple[str, ...]
    numeraire: str
    agents: tuple[Agent, ...]

    def __post_init__(self) -> None:
        _goods(self.goods, self.numeraire)
        if not isinstance(self.agents, tuple) or not 1 <= len(self.agents) <= MAX_AGENTS:
            raise SpecError("agent_count", "model.agents", f"List 1–{MAX_AGENTS} households.")
        ids: set[str] = set()
        denominator = 1
        for i, agent in enumerate(self.agents):
            path = f"model.agents[{i}]"
            if not isinstance(agent, Agent):
                raise SpecError("invalid_agent", path, "Expected an Agent.")
            identifier(agent.id, f"{path}.id")
            if agent.id in ids:
                raise SpecError("duplicate_agent", f"{path}.id", "Agent IDs must be unique.")
            ids.add(agent.id)
            for key, row in (("shares", agent.shares), ("endowment", agent.endowment)):
                if not isinstance(row, tuple) or len(row) != len(self.goods):
                    raise SpecError(
                        "invalid_vector", f"{path}.{key}", "Provide one value per good."
                    )
                for good, q in zip(self.goods, row):
                    where = f"{path}.{key}.{good}"
                    if not isinstance(q, Fraction):
                        raise SpecError("invalid_type", where, "Use Fraction or call parse_model.")
                    rational(q, where)
                    denominator = lcm(denominator, q.denominator)
                    if denominator.bit_length() > MAX_LCM_BITS:
                        raise SpecError(
                            "model_too_precise",
                            where,
                            "Simplify denominators or use a common decimal precision.",
                        )
                    if key == "shares" and not 0 < q < 1:
                        raise SpecError(
                            "invalid_share", where, "Shares must be strictly between 0 and 1."
                        )
                    if key == "endowment" and q < 0:
                        raise SpecError(
                            "negative_endowment", where, "Endowments cannot be negative."
                        )
            if sum(agent.shares) != 1:
                raise SpecError(
                    "share_sum", f"{path}.shares", "Shares must sum exactly to 1. Try fractions."
                )
            if not any(agent.endowment):
                raise SpecError(
                    "zero_wealth", f"{path}.endowment", "Each household must own a positive amount."
                )
        for j, good in enumerate(self.goods):
            if not any(a.endowment[j] for a in self.agents):
                raise SpecError("zero_supply", f"model.goods[{j}]", f"No household owns {good!r}.")

    def to_dict(self) -> dict:
        return {
            "kind": KIND,
            "goods": list(self.goods),
            "numeraire": self.numeraire,
            "agents": [
                {
                    "id": a.id,
                    "shares": dict(zip(self.goods, map(str, a.shares))),
                    "endowment": dict(zip(self.goods, map(str, a.endowment))),
                }
                for a in self.agents
            ],
        }


def parse_model(raw: dict) -> Economy:
    """Decode an external specification. Reject unused assumptions and implicit defaults."""
    fields(raw, "model", ("goods", "numeraire", "agents"), ("kind",))
    if raw.get("kind", KIND) != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Only {KIND!r} is supported.")
    if not isinstance(raw["goods"], list):
        raise SpecError("expected_array", "model.goods", "Expected a list of good names.")
    goods = tuple(raw["goods"])
    _goods(goods, raw["numeraire"])
    agents = raw["agents"]
    if not isinstance(agents, list) or not 1 <= len(agents) <= MAX_AGENTS:
        raise SpecError("agent_count", "model.agents", f"List 1–{MAX_AGENTS} households.")
    parsed = []
    for i, item in enumerate(agents):
        path = f"model.agents[{i}]"
        fields(item, path, ("id", "shares", "endowment"))
        vectors = []
        for key in ("shares", "endowment"):
            row = fields(item[key], f"{path}.{key}", goods)
            vectors.append(tuple(rational(row[g], f"{path}.{key}.{g}") for g in goods))
        parsed.append(Agent(item["id"], *vectors))
    return Economy(goods, raw["numeraire"], tuple(parsed))
