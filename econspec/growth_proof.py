"""Exact rational tests and Lean proofs for the stationary knowledge economy."""

from __future__ import annotations

from fractions import Fraction

from . import knowledge_growth as growth
from . import proof as lean
from .model import SpecError
from .resources import bundled_dir

_LIBRARY = "KnowledgeGrowth"
_GENERAL = (
    "returns",
    "threshold",
    "correction",
    "reduce_tail",
    "recover_price",
    "classify",
    "growth_boundary",
    "exists_tail",
    "unique_tail",
    "necessary",
    "viable_iff",
    "positive_growth_iff",
    "planner",
    "higher_rate",
    "ratios",
    "Embed.valid",
    "Embed.policy",
    "certify",
    "Plan.steady",
)
_INSTANCE = (
    "parameters",
    "calibration",
    "coefficients",
    "stationary",
    "baseline",
    "permanent",
    "corrective",
    "checked",
    "growth_cutoff",
    "shadow_price",
)
_TIMING = {
    "announced_temporary": "announcedTemporary",
    "announced": "announced",
    "permanent": "permanent",
    "temporary": "temporary",
}
_RATES = {
    "baseline": "0",
    "permanent": "plan.rate",
    "corrective": "(1 - a.α)",
    "candidate": "plan.tailRate",
}
_FLAGS = ("active", "growth_above_one", "positive_consumption", "discount_below_one")


def _exact(m: growth.Growth) -> dict:
    """Keep all four strict comparisons independent of the path solver."""
    num, den = m.sigma.as_integer_ratio()
    if max(num, den) > 64:
        raise SpecError(
            "unsupported_proof",
            "model.parameters.sigma",
            "Use a positive reduced fraction with numerator and denominator at most 64.",
        )
    omega = 1 - m.depreciation
    social = omega + m.productivity * m.innovation_efficiency
    rent = m.alpha * m.productivity * m.innovation_efficiency
    cutoff = 1 - m.beta * rent / (1 - m.beta * omega)

    def scenario(rate):
        private = omega + rent / (1 - rate)
        discounted = m.beta * private
        power = discounted**den
        consumption = power < social**num
        discount = power < private**num
        viable = consumption and discount
        return {
            "rate": str(rate),
            "replacement_return": str(private),
            "discounted_return": str(discounted),
            "active": omega**num < power,
            "growth_above_one": discounted > 1,
            "positive_consumption": consumption,
            "discount_below_one": discount,
            "viable": viable,
            "viable_positive_growth": viable and discounted > 1,
        }

    return {
        "scope": "balanced_growth_tail",
        "omega": str(omega),
        "social_return": str(social),
        "growth_cutoff": str(cutoff),
        "corrective_rate": str(1 - m.alpha),
        "tail_start": m.tail_start,
        "candidate": scenario(m.rate_at(m.tail_start)),
        "baseline": scenario(Fraction(0)),
        "permanent": scenario(m.rate),
        "corrective": scenario(1 - m.alpha),
    }


def _source(m: growth.Growth, s: dict) -> str:
    """Interpolate canonical literals, bounded dates and package-owned identifiers only."""
    lit = lean._literal
    num, den = m.sigma.as_integer_ratio()
    args = (
        m.beta,
        s["omega"],
        m.alpha,
        m.productivity,
        m.innovation_efficiency,
        s["social_return"],
        s["growth_cutoff"],
    )
    constants = ", ".join(map(lit, args))
    declarations = []
    bindings = []
    cases = []
    for name, rate in _RATES.items():
        row = s[name]
        flags = ", ".join(str(row[key]).lower() for key in _FLAGS)
        theorem = "checked" if name == "candidate" else name
        declarations.extend(
            (
                f"def {name}R : Rat := {lit(row['replacement_return'])}",
                f"def {name}Flags : Flags := ⟨{flags}⟩",
            )
        )
        bindings.extend(
            (
                f"{rate} = {lit(row['rate'])}",
                f"a.β * {name}R = {lit(row['discounted_return'])}",
                f"{name}Flags.viable = {str(row['viable']).lower()}",
                f"({name}Flags.viable && {name}Flags.growing) = {str(row['viable_positive_growth']).lower()}",
            )
        )
        cases.append(f"""theorem {theorem} (i : Embed F) :
    Certified (i.lift a) (i.val {rate}) m n {name}Flags :=
  certify (R := {name}R) i calibration (by unfold Base.Policy; decide +kernel)
    parameters.1 parameters.2.1 (by decide +kernel)
""")
    decls = "\n".join(declarations)
    bound = " ∧\n    ".join(bindings)
    instances = "\n".join(cases)
    audit = "\n".join("#print axioms " + name for name in _INSTANCE)
    return f"""import KnowledgeGrowth
open Lean.Grind EconSpec.KnowledgeGrowth

def a : Base Rat := ⟨{constants}⟩
def plan : Plan := ⟨{lit(m.rate)}, {m.delay}, {m.duration}, .{_TIMING[m.timing]}⟩
def m : Nat := {num}
def n : Nat := {den}
{decls}

theorem parameters :
    0 < m ∧ 0 < n ∧ (m : Rat) / n = {lit(m.sigma)} ∧
    a.β = {lit(m.beta)} ∧ a.ω = 1 - {lit(m.depreciation)} ∧ a.α = {lit(m.alpha)} ∧
    a.A = {lit(m.productivity)} ∧ a.ξ = {lit(m.innovation_efficiency)} ∧
    0 < ({lit(m.initial_knowledge)} : Rat) ∧
    plan.rate = {lit(m.rate)} ∧ plan.timing = .{_TIMING[m.timing]} ∧
    plan.delay = {m.delay} ∧ plan.duration = {m.duration} ∧
    plan.start = {s["tail_start"]} ∧ plan.start < {m.periods} := by
  decide +kernel

theorem calibration : a.Valid := by
  unfold Base.Valid
  decide +kernel

theorem coefficients :
    a.M = {lit(s["social_return"])} ∧ a.cutoff = {lit(s["growth_cutoff"])} ∧
    1 - a.α = {lit(s["corrective_rate"])} ∧ correctiveR = a.M ∧
    {bound} := by
  decide +kernel

theorem stationary (t : Nat) (ht : {s["tail_start"]} ≤ t) :
    plan.rateAt t = {lit(s["candidate"]["rate"])} := by
  have start : plan.start = {s["tail_start"]} := by decide +kernel
  rw [plan.steady t (by rw [start]; exact ht)]
  decide +kernel

variable {{F : Type u}} [Field F] [LE F] [LT F] [Std.IsLinearOrder F]
  [Std.LawfulOrderLT F] [OrderedRing F]

{instances}
theorem growth_cutoff (i : Embed F) (τ r g z p : F)
    (h : (i.lift a).Policy τ r) (t : Tail (i.lift a) τ m n g z p) :
    1 < g ↔ i.val a.cutoff < τ :=
  (classify (i.valid calibration) h parameters.1 parameters.2.1 t).2.1

theorem shadow_price (i : Embed F) (g z p : F)
    (t : Tail (i.lift a) (1 - i.val a.α) m n g z p) :
    0 < p / i.val a.α ∧ i.val a.ξ * (p / i.val a.α) ≤ 1 ∧
    (g - i.val a.ω) * (1 - i.val a.ξ * (p / i.val a.α)) = 0 ∧
    (p / i.val a.α) * z = i.val a.β * (i.val a.A + i.val a.ω * (p / i.val a.α)) :=
  planner (i.valid calibration) t

{audit}
"""


def proof(model: dict, *, check: bool) -> dict:
    """A tail proof remains meaningful even if the path solver rejects the policy."""
    m = growth.parse(model)
    solution = _exact(m)
    source = _source(m, solution)
    formal = bundled_dir("formal")
    library = (formal / (_LIBRARY + ".lean")).read_text(encoding="utf-8")
    audits = ["EconSpec.KnowledgeGrowth." + name for name in _GENERAL] + list(_INSTANCE)
    result = {
        "library": _LIBRARY,
        "library_source": library,
        "source": source,
        "toolchain": (formal / "lean-toolchain").read_text().strip(),
        "status": "unchecked",
        "evidence": {"calculation": "verified", "theorem": "undetermined"},
        "theorem": "EconSpec.KnowledgeGrowth.certify",
        "binding": {
            "model": m.to_dict(),
            "theorems": audits,
            "variables": {
                "β": "beta",
                "ω": "1-depreciation",
                "α": "alpha",
                "A": "productivity",
                "ξ": "innovation_efficiency",
                "m/n": "sigma",
                "τ": "tail.rate",
                "r": "replacement_return",
                "M": "social_return",
                "g": "tail.growth_factor",
                "z": "g^sigma",
                "p": "tail.asset_price",
            },
        },
        "assumptions": [
            "Stationary policy, common constant consumption and knowledge growth, constant patent price.",
            "Euler and entry conditions with z > 0, z^n = g^m for sigma = m/n.",
            "An ordered field embedding of the model's exact rational inputs. Existence uses positive integer roots.",
            "Admissibility requires positive consumption and the discount ratio strictly below one.",
        ],
        "claim": (
            "The unique balanced tail satisfies exact tests for investment, net growth, "
            "consumption and discounting. Failing either admissibility test rules out a viable "
            "balanced tail. The corrective subsidy equalizes replacement and social returns "
            "and implements the planner's stationary first-order conditions. "
            "Transition paths, infinite sums and global welfare optimality are outside this proof."
        ),
        "compiled": growth.compile_problem(m),
        "solution": solution,
    }
    if check:
        combined = {
            "toolchain": result["toolchain"],
            "source": library + "\n" + source.removeprefix("import KnowledgeGrowth\n"),
            "binding": result["binding"],
        }
        checked = lean._check(combined, None, paper=True)
        result.update({k: checked[k] for k in ("status", "lean", "axioms")})
        result["evidence"]["theorem"] = "proved_conditional"
    return result
