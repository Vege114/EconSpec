"""Instantiate Production.lean from a parsed, solved one-sector model."""

from fractions import Fraction
from math import isqrt

from .model import SpecError
from .proof import _literal
from .static_model import StaticEconomy


def production_instance(model: StaticEconomy, solution: dict, system: dict) -> str:
    """Use a fresh solve and compile_static(model) or its reduced_system."""
    if len(model.firms) != 1 or len(model.households) != 1 or len(model.goods) != 2:
        raise SpecError("unsupported_proof", "model", "Use one household, one firm and two goods.")
    household, firm = model.households[0], model.firms[0]
    factor, good = model.factor, firm.output
    tech = model.raw["firms"][0]["technology"]
    if tech.get("kind") != "sqrt" or set(tech) != {"kind", "input", "output", "productivity"}:
        raise SpecError("unsupported_proof", "model.firms[0].technology", "Use unbounded sqrt.")
    if model.numeraire != good:
        raise SpecError("unsupported_proof", "model.numeraire", "Normalize the final good price.")
    if household.shares[good] != 1 or firm.owners[household.id] != 1:
        raise SpecError(
            "unsupported_proof",
            "model.households[0]",
            "The household consumes only the final good and receives all profits.",
        )
    e = household.endowment[factor]
    if any(isqrt(n) ** 2 != n for n in (e.numerator, e.denominator)):
        raise SpecError(
            "unsupported_proof",
            f"model.households[0].endowment.{factor}",
            "An exact rational equilibrium requires a rational square root of the endowment.",
        )
    if solution["arithmetic"] != "exact":
        raise SpecError("unsupported_proof", "model", "The Lean instance requires rational values.")
    system = system.get("reduced_system", system)
    if system["goods"] != [good] or system["dropped_market"] != factor:
        raise SpecError("unsupported_proof", "model.goods", "Unexpected ordering of reduced rows.")
    bundle = solution["allocations"][household.id]
    plan = solution["firms"][firm.id]
    # The only owner receives the entire reported profit. Record this separately
    # so the kernel checks the ownership coefficient and the income identity.
    dividend = firm.owners[household.id] * Fraction(plan["profit"])
    values = (
        solution["prices"][factor],
        solution["prices"][good],
        plan["input"],
        plan["output"],
        plan["profit"],
        dividend,
        solution["incomes"][household.id],
        bundle[factor],
        bundle[good],
    )
    coefficients = (
        system["matrix"][0][0],
        system["rhs"][0],
        system["productivity_squared"][good],
        system["profit_shares"][household.id][good],
    )

    def record(items):
        return "⟨" + ", ".join(map(_literal, items)) + "⟩"

    return f"""import Production
open EconSpec.Production

def model : Model := {record((firm.productivity, e))}
def solution : State := {record(values)}
def reduced : EconSpec.Production.System := {record(coefficients)}

theorem coefficients : model.compile = reduced := by decide +kernel
theorem quantities : reduced.Holds solution := by decide +kernel
theorem checked : model.Certificate solution reduced :=
  certify model solution reduced (by decide +kernel) coefficients quantities

#print axioms checked
#print axioms coefficients
#print axioms quantities
"""
