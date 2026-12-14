"""Endowment transfers, comparative statics and bounded conjecture tests."""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from itertools import product

from .model import Economy, SpecError, fields, rational
from .solver import Solution, solve_equilibrium

MAX_AMOUNTS = 65
MAX_GRID = 17
CONDITIONS = ("any", "recipient_share_higher", "equal_shares", "recipient_share_lower")
EFFECTS = ("increases", "nondecreasing", "unchanged", "nonincreasing", "decreases")


@dataclass(frozen=True, slots=True)
class _Route:
    """Indices in the original model. Preference changes keep that ordering."""

    good: int
    donor: int
    recipient: int

    @classmethod
    def parse(cls, model: Economy, transfer: dict, *, with_amount: bool) -> _Route:
        keys = ("good", "from", "to") + (("amount",) if with_amount else ())
        fields(transfer, "transfer", keys)
        ids = tuple(a.id for a in model.agents)
        for key, choices in (("good", model.goods), ("from", ids), ("to", ids)):
            if transfer[key] not in choices:
                raise SpecError(
                    "unknown_reference", f"transfer.{key}", "Use a name from the model."
                )
        if transfer["from"] == transfer["to"]:
            raise SpecError("self_transfer", "transfer.to", "Choose two different households.")
        return cls(
            model.goods.index(transfer["good"]),
            ids.index(transfer["from"]),
            ids.index(transfer["to"]),
        )

    def apply(self, model: Economy, amount: Fraction, path: str = "transfer.amount") -> Economy:
        agents = list(model.agents)
        if not 0 <= amount <= agents[self.donor].endowment[self.good]:
            raise SpecError(
                "infeasible_transfer", path, "Transfer between zero and the donor's stock."
            )
        for i, delta in ((self.donor, -amount), (self.recipient, amount)):
            bundle = list(agents[i].endowment)
            bundle[self.good] += delta
            if not any(bundle):
                raise SpecError("zero_wealth", path, "The donor must retain positive wealth.")
            agents[i] = replace(agents[i], endowment=tuple(bundle))
        return replace(model, agents=tuple(agents))

    def is_numeraire_transfer(self, model: Economy) -> bool:
        return len(model.goods) == 2 and model.goods[self.good] == model.numeraire


def _price_changes(before: Solution, after: Solution) -> dict[str, str]:
    return {g: str(q - p) for g, p, q in zip(before.model.goods, before.prices, after.prices)}


def _identity(before: Solution, route: _Route) -> dict | None:
    """Analytic check independent of the price system, valid for any household count."""
    model = before.model
    if not route.is_numeraire_transfer(model):
        return None
    x = 1 - route.good
    numerator = sum(a.shares[x] * a.endowment[route.good] for a in model.agents)
    denominator = sum((1 - a.shares[x]) * a.endowment[x] for a in model.agents)
    gap = model.agents[route.recipient].shares[x] - model.agents[route.donor].shares[x]
    if numerator / denominator != before.prices[x]:
        raise ArithmeticError("Price system disagrees with the two-good identity.")
    return {
        "target": model.goods[x],
        "numerator_before": str(numerator),
        "denominator": str(denominator),
        "share_gap": str(gap),
        "slope": str(gap / denominator),
    }


def _check_change(identity: dict | None, changes: dict, amount: Fraction) -> None:
    if identity and Fraction(changes[identity["target"]]) != amount * Fraction(identity["slope"]):
        raise ArithmeticError("Solved transfer effect disagrees with the analytic price change.")


def counterfactual(model: Economy, transfer: dict) -> dict:
    """Re-solve a resource-conserving transfer, without mutating the baseline."""
    route = _Route.parse(model, transfer, with_amount=True)
    amount = rational(transfer["amount"], "transfer.amount")
    updated = route.apply(model, amount)
    before, after = solve_equilibrium(model), solve_equilibrium(updated)
    changes = _price_changes(before, after)
    identity = _identity(before, route)
    _check_change(identity, changes, amount)
    return {
        "model": model.to_dict(),
        "transfer": {**transfer, "amount": str(amount)},
        "model_after": updated.to_dict(),
        "baseline": before.to_dict(),
        "after": after.to_dict(),
        "price_changes": changes,
        "relative_price_changes": {
            g: str(q / p - 1) for g, p, q in zip(model.goods, before.prices, after.prices)
        },
        "two_good_identity": identity,
    }


def comparative_statics(model: Economy, transfer: dict, amounts: list) -> dict:
    """Solve every point relative to the same economy, never cumulatively."""
    route = _Route.parse(model, transfer, with_amount=False)
    if not isinstance(amounts, list) or not 1 <= len(amounts) <= MAX_AMOUNTS:
        raise SpecError("amount_count", "amounts", f"List 1–{MAX_AMOUNTS} transfer amounts.")
    before = solve_equilibrium(model)
    identity = _identity(before, route)
    points = []
    for i, raw in enumerate(amounts):
        path = f"amounts[{i}]"
        amount = rational(raw, path)
        after = solve_equilibrium(route.apply(model, amount, path))
        changes = _price_changes(before, after)
        _check_change(identity, changes, amount)
        points.append(
            {
                "amount": str(amount),
                "prices": dict(zip(model.goods, map(str, after.prices))),
                "price_changes": changes,
            }
        )
    return {
        "baseline_prices": dict(zip(model.goods, map(str, before.prices))),
        "two_good_identity": identity,
        "points": points,
    }


def _matches_condition(when: str, a: Fraction, b: Fraction) -> bool:
    return {
        "any": True,
        "recipient_share_higher": a > b,
        "equal_shares": a == b,
        "recipient_share_lower": a < b,
    }[when]


def _matches_effect(effect: str, change: Fraction) -> bool:
    return {
        "increases": change > 0,
        "nondecreasing": change >= 0,
        "unchanged": change == 0,
        "nonincreasing": change <= 0,
        "decreases": change < 0,
    }[effect]


def search_counterexample(model: Economy, transfer: dict, claim: dict, grid: list) -> dict:
    """Vary the two parties' non-numeraire shares over the Cartesian square of grid.

    Check the change by solving both equilibria, keeping endowments and any
    other households fixed. Prefer a strict reversal to a tie as a witness.
    """
    route = _Route.parse(model, transfer, with_amount=True)
    if not route.is_numeraire_transfer(model):
        raise SpecError(
            "unsupported_search", "transfer.good", "Transfer the numeraire in a two-good model."
        )
    amount = rational(transfer["amount"], "transfer.amount")
    if amount <= 0:
        raise SpecError(
            "nonpositive_transfer", "transfer.amount", "Search requires a positive transfer."
        )
    route.apply(model, amount)
    fields(claim, "claim", ("effect", "when"))
    if claim["effect"] not in EFFECTS:
        raise SpecError("unknown_effect", "claim.effect", f"Choose one of {EFFECTS}.")
    if claim["when"] not in CONDITIONS:
        raise SpecError("unknown_condition", "claim.when", f"Choose one of {CONDITIONS}.")
    if not isinstance(grid, list) or not 1 <= len(grid) <= MAX_GRID:
        raise SpecError("grid_size", "grid", f"List 1–{MAX_GRID} distinct shares.")
    values = [rational(q, f"grid[{i}]") for i, q in enumerate(grid)]
    if len(set(values)) != len(values) or not all(0 < q < 1 for q in values):
        raise SpecError("invalid_grid", "grid", "Use distinct shares strictly between 0 and 1.")
    x = 1 - route.good
    counts = {"increases": 0, "unchanged": 0, "decreases": 0}
    violations = 0
    witness = None
    largest = None
    for a, b in product(values, repeat=2):
        if not _matches_condition(claim["when"], a, b):
            continue
        agents = list(model.agents)
        for index, alpha in ((route.recipient, a), (route.donor, b)):
            shares = (alpha, 1 - alpha) if x == 0 else (1 - alpha, alpha)
            agents[index] = replace(agents[index], shares=shares)
        candidate = replace(model, agents=tuple(agents))
        before = solve_equilibrium(candidate)
        after = solve_equilibrium(route.apply(candidate, amount))
        change = after.prices[x] - before.prices[x]
        counts["increases" if change > 0 else "decreases" if change < 0 else "unchanged"] += 1
        if not _matches_effect(claim["effect"], change):
            violations += 1
            if largest is None or abs(change) > largest:
                witness, largest = candidate, abs(change)
    checked = sum(counts.values())
    if not checked:
        raise SpecError("empty_search", "grid", "No pair satisfies the specified condition.")
    return {
        "status": "counterexample" if witness else "no_counterexample_in_grid",
        "claim": dict(claim),
        "target": model.goods[x],
        "grid": list(map(str, values)),
        "checked": checked,
        "violations": violations,
        "directions": counts,
        "witness": counterfactual(witness, transfer) if witness else None,
    }
