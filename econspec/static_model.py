"""A closed language for static competitive economies, with explicit property rights."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import lcm
from typing import Any

from .model import (
    MAX_AGENTS,
    MAX_GOODS,
    MAX_LCM_BITS,
    Agent,
    Economy,
    SpecError,
    fields,
    identifier,
    rational,
)

KIND = "static.competitive"
DOMAINS = ("positive", "nonnegative", "unit_interval", "real")
MAX_FIRMS = 32


def portable(value: Any) -> Any:
    """Keep decimal inputs lossless in records, including strings like '$A'."""
    if isinstance(value, (Fraction, Decimal)):
        return str(value)
    if isinstance(value, dict):
        return {k: portable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [portable(v) for v in value]
    return value


@dataclass(frozen=True, slots=True)
class Household:
    id: str
    shares: dict[str, Fraction]
    endowment: dict[str, Fraction]
    source: str


@dataclass(frozen=True, slots=True)
class Firm:
    id: str
    output: str
    productivity: Fraction
    owners: dict[str, Fraction]
    source: str


@dataclass(frozen=True, slots=True)
class StaticEconomy:
    goods: tuple[str, ...]
    numeraire: str
    factor: str | None
    households: tuple[Household, ...]
    firms: tuple[Firm, ...]
    resources: dict[str, Fraction]
    parameters: dict[str, Fraction]
    raw: dict

    def to_dict(self) -> dict:
        return portable(self.raw)

    def exchange(self) -> Economy:
        if self.firms:
            raise SpecError("has_production", "model.firms", "Use the production solver.")
        return Economy(
            self.goods,
            self.numeraire,
            tuple(
                Agent(h.id, tuple(h.shares.values()), tuple(h.endowment.values()))
                for h in self.households
            ),
        )


def _source(obj: dict, path: str) -> str:
    if "source" not in obj:
        return path
    value = obj["source"]
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise SpecError(
            "invalid_source", path + ".source", "Cite a page or equation in 1–500 characters."
        )
    return value


def _array(value: Any, path: str, minimum: int, maximum: int) -> list:
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise SpecError("invalid_count", path, f"Supply {minimum}–{maximum} entries.")
    return value


def _mapping(obj: Any, path: str) -> dict:
    if not isinstance(obj, dict) or not all(isinstance(k, str) for k in obj):
        raise SpecError("expected_object", path, "Use an object with named entries.")
    return obj


def parse(raw: dict) -> StaticEconomy:
    fields(
        raw,
        "model",
        ("kind", "goods", "numeraire", "resources", "households", "firms", "markets"),
        ("parameters", "source", "market_sources"),
    )
    if raw["kind"] != KIND:
        raise SpecError("unsupported_kind", "model.kind", f"Expected {KIND}.")
    _source(raw, "model")
    goods = tuple(_array(raw["goods"], "model.goods", 2, MAX_GOODS))
    for i, g in enumerate(goods):
        path = f"model.goods[{i}]"
        identifier(g, path)
        if g in goods[:i]:
            raise SpecError("duplicate_good", path, f"Duplicate good {g}.")
    if raw["numeraire"] not in goods:
        raise SpecError("unknown_numeraire", "model.numeraire", "Select one listed good.")
    markets = _array(raw["markets"], "model.markets", 0, MAX_GOODS)
    for i, g in enumerate(markets):
        if g not in goods or g in markets[:i]:
            raise SpecError("invalid_market", f"model.markets[{i}]", "List each good exactly once.")
    for g in goods:
        if g not in markets:
            raise SpecError(
                "missing_market", "model.markets", f"Missing clearing condition for {g}."
            )
    for g, source in fields(
        raw.get("market_sources", {}), "model.market_sources", (), goods
    ).items():
        _source({"source": source}, f"model.market_sources.{g}")

    parameters = {}
    used = set()
    denominator = 1

    def number(value: Any, path: str) -> Fraction:
        nonlocal denominator
        if isinstance(value, str) and value.startswith("$"):
            key = value[1:]
            if key not in parameters:
                raise SpecError("unknown_parameter", path, f"Undefined parameter {value}.")
            used.add(key)
            return parameters[key]
        q = rational(value, path)
        denominator = lcm(denominator, q.denominator)
        if denominator.bit_length() > MAX_LCM_BITS:
            raise SpecError("model_too_precise", path, "Simplify or share the denominators.")
        return q

    for key, param in _mapping(raw.get("parameters", {}), "model.parameters").items():
        path = f"model.parameters.{key}"
        identifier(key, path)
        fields(param, path, ("domain", "value"), ("source",))
        _source(param, path)
        domain = param["domain"]
        if domain not in DOMAINS:
            raise SpecError("unsupported_domain", path + ".domain", f"Use one of {DOMAINS}.")
        q = rational(param["value"], path + ".value")
        if (
            (domain == "positive" and q <= 0)
            or (domain == "nonnegative" and q < 0)
            or (domain == "unit_interval" and not 0 <= q <= 1)
        ):
            raise SpecError("out_of_domain", path + ".value", f"{key} must be in {domain}.")
        parameters[key] = number(q, path + ".value")

    def vector(obj: dict, path: str, keys: tuple = goods) -> dict[str, Fraction]:
        fields(obj, path, (), keys)
        result = {k: number(obj.get(k, 0), f"{path}.{k}") for k in keys}
        for key, value in result.items():
            if value < 0:
                raise SpecError("negative_quantity", f"{path}.{key}", "Use nonnegative entries.")
        return result

    resources = vector(raw["resources"], "model.resources")
    firms = _array(raw["firms"], "model.firms", 0, MAX_FIRMS)
    households = []
    ids = set()

    def actor(item: dict, path: str) -> str:
        name = identifier(item["id"], path + ".id")
        if name in ids:
            raise SpecError("duplicate_id", path + ".id", f"Actor {name} already exists.")
        ids.add(name)
        return name

    for i, h in enumerate(_array(raw["households"], "model.households", 1, MAX_AGENTS)):
        path = f"model.households[{i}]"
        fields(h, path, ("id", "preferences", "endowment"), ("source",))
        name = actor(h, path)
        pref = fields(h["preferences"], path + ".preferences", ("kind", "shares"))
        if pref["kind"] != "cobb_douglas":
            raise SpecError(
                "unsupported_preferences",
                path + ".preferences.kind",
                f"{name}: only cobb_douglas preferences are supported.",
            )
        shares = vector(pref["shares"], path + ".preferences.shares")
        if sum(shares.values()) != 1 or (not firms and not all(shares.values())):
            raise SpecError(
                "invalid_shares",
                path + ".preferences.shares",
                f"{name}: shares must sum to 1 and be strictly positive in pure exchange.",
            )
        endowment = vector(h["endowment"], path + ".endowment")
        households.append(Household(name, shares, endowment, _source(h, path)))

    owners = tuple(h.id for h in households)
    factor, producers = None, []
    for i, f in enumerate(firms):
        path = f"model.firms[{i}]"
        fields(f, path, ("id", "technology"), ("owners", "source"))
        name = actor(f, path)
        if "owners" not in f:
            raise SpecError("missing_owners", path + ".owners", f"Assign the profits of {name}.")
        ownership = vector(f["owners"], path + ".owners", owners)
        if sum(ownership.values()) != 1:
            raise SpecError(
                "ownership_sum", path + ".owners", f"Assign exactly 100% of {name} profits."
            )
        tech_path = path + ".technology"
        tech = _mapping(f["technology"], tech_path)
        if tech.get("kind") != "sqrt":
            raise SpecError(
                "unsupported_technology", tech_path + ".kind", f"{name}: use sqrt technology."
            )
        fields(tech, tech_path, ("kind", "input", "output", "productivity"))
        for k in ("input", "output"):
            if tech[k] not in goods:
                raise SpecError(
                    "unknown_good", tech_path + "." + k, f"{name}: select a listed good."
                )
        if factor is not None and tech["input"] != factor:
            raise SpecError(
                "multiple_factors", tech_path + ".input", f"{name}: use common input {factor}."
            )
        factor = tech["input"]
        if tech["output"] == factor:
            raise SpecError(
                "circular_technology", tech_path + ".output", f"{name} must produce a final good."
            )
        a = number(tech["productivity"], tech_path + ".productivity")
        if a <= 0:
            raise SpecError(
                "invalid_productivity", tech_path + ".productivity", f"{name}: A must be positive."
            )
        producers.append(Firm(name, tech["output"], a, ownership, _source(f, path)))

    for g in goods:
        allocated = sum(h.endowment[g] for h in households)
        if allocated != resources[g]:
            names = ", ".join(h.id for h in households if h.endowment[g])
            raise SpecError(
                "resource_mismatch",
                f"model.resources.{g}",
                f"{names or 'No household'} assigned {allocated} {g}, stock is {resources[g]}.",
            )
        if not factor or g == factor:
            if not allocated:
                raise SpecError("zero_supply", f"model.resources.{g}", f"No initial supply of {g}.")
        else:
            if allocated:
                raise SpecError(
                    "unsupported_stock", f"model.resources.{g}", "Only endow the common factor."
                )
            if not any(f.output == g for f in producers) or not any(
                h.shares[g] for h in households
            ):
                raise SpecError(
                    "inactive_market",
                    f"model.markets[{markets.index(g)}]",
                    f"{g} needs both a producer and positive household demand.",
                )
    for i, h in enumerate(households):
        if not any(h.endowment.values()) and not any(f.owners[h.id] for f in producers):
            raise SpecError(
                "zero_wealth",
                f"model.households[{i}].endowment",
                f"{h.id} needs an endowment or profit rights.",
            )
    for key in parameters:
        if key not in used:
            raise SpecError(
                "unused_parameter", f"model.parameters.{key}", f"Reference ${key} in this model."
            )
    return StaticEconomy(
        goods,
        raw["numeraire"],
        factor,
        tuple(households),
        tuple(producers),
        resources,
        parameters,
        portable(raw),
    )
