"""Conditional OLG certificates from rational primitives and exact separating bounds."""

from __future__ import annotations

from fractions import Fraction

from . import olg
from . import proof as lean
from .resources import bundled_dir

_GENERAL = (
    "payg",
    "old_change",
    "old_sign",
    "old_equivalent",
    "lifetime_budget",
    "consumption",
    "product_optimum",
    "price_index",
    "equivalent_sign",
    "cohort_sign",
    "Inputs.wage_mono",
    "Inputs.gross_anti",
    "Inputs.required_mono",
    "Inputs.clearing",
    "impact_bounds",
    "Embed.valid",
    "Embed.brackets",
    "Embed.product_bound",
    "certify",
)
_INSTANCE = ("parameters", "calibration", "coefficients", "funding", "checked")
_EXTRA = ("baseline_box", "reform_box", "products", "separation", "impact_ce")
_MAX_DEGREE = 12


def _isolate(f):
    """Return *strict* dyadic bounds for a positive zero of an increasing function."""
    lo, hi = Fraction(1, 2), Fraction(2)
    for _ in range(65):
        if f(lo) < 0 < f(hi):
            break
        if f(lo) >= 0:
            lo, hi = lo / 2, hi / 2
        else:
            lo, hi = lo * 2, hi * 2
    else:
        return None
    for _ in range(20):
        mid = (lo + hi) / 2
        value = f(mid)
        if not value:
            radius = min(mid / 2**22, (hi - lo) / 4)
            return mid - radius, mid + radius
        if value < 0:
            lo = mid
        else:
            hi = mid
    return lo, hi


def _impact(m):
    """This search supplies witnesses only. The kernel checks every inequality afresh."""
    p, q = m.alpha.as_integer_ratio()
    missing = {"status": "unresolved", "sign": None}
    if m.beta != 1:
        return {**missing, "reason": "requires_equal_weights"}
    if q > _MAX_DEGREE:
        return {**missing, "reason": "degree_limit"}
    if m.payroll_tax == m.baseline_tax:
        return {**missing, "reason": "equal_rates"}
    G = 1 + m.population_growth
    B = (1 - m.alpha) * m.productivity
    D = m.alpha * m.productivity
    k = _isolate(lambda u: u**q - m.initial_capital)
    if k is None:
        return {**missing, "reason": "initial_root_range"}

    def gross(z):
        return 1 - m.depreciation + D / z ** (q - p)

    def case(tax):
        def net(u):
            return (1 - tax) * B * u**p

        def required(z):
            return 2 * G * z**q + G * tax * B * z**p / gross(z)

        lower = _isolate(lambda z: required(z) - net(k[0]))
        upper = _isolate(lambda z: required(z) - net(k[1]))
        if lower is None or upper is None:
            return None
        lo, hi = lower[0], upper[1]
        young_min = net(k[0]) - G * hi**q
        young_max = net(k[1]) - G * lo**q
        if young_min <= 0:
            return None
        return {
            "root": [str(lo), str(hi)],
            "product": [str(gross(hi) * young_min**2), str(gross(lo) * young_max**2)],
        }

    base, reform = case(m.baseline_tax), case(m.payroll_tax)
    if base is None or reform is None:
        return {**missing, "reason": "no_positive_enclosure"}
    left, right = map(Fraction, base["product"])
    low, high = map(Fraction, reform["product"])
    if right < low:
        sign = "positive"
    elif high < left:
        sign = "negative"
    else:
        return {**missing, "reason": "overlapping_bounds"}
    return {
        "status": "separated",
        "sign": sign,
        "initial_root": list(map(str, k)),
        "baseline": base,
        "reform": reform,
    }


def _source_impact(row):
    if row["status"] != "separated":
        return ""

    def pair(values):
        return "⟨" + ", ".join(map(lean._literal, values)) + "⟩"

    increase = row["sign"] == "positive"
    first, second = ("base", "reform") if increase else ("reform", "base")
    sign = "0 < e" if increase else "e < 0"
    projection = "1" if increase else "2.2"
    lower, upper = ("r", "b") if increase else ("b", "r")
    b_lo, b_hi = map(lean._literal, row["baseline"]["product"])
    r_lo, r_hi = map(lean._literal, row["reform"]["product"])
    return f"""
def initialBand : Band Rat := {pair(row["initial_root"])}
def baseBand : Band Rat := {pair(row["baseline"]["root"])}
def reformBand : Band Rat := {pair(row["reform"]["root"])}

theorem baseline_box : Brackets a a.base p q initialBand baseBand := by
  unfold Brackets
  decide +kernel

theorem reform_box : Brackets a a.reform p q initialBand reformBand := by
  unfold Brackets
  decide +kernel

theorem products :
    bound a a.base p q initialBand.lo baseBand.hi = {b_lo} ∧
    bound a a.base p q initialBand.hi baseBand.lo = {b_hi} ∧
    bound a a.reform p q initialBand.lo reformBand.hi = {r_lo} ∧
    bound a a.reform p q initialBand.hi reformBand.lo = {r_hi} := by
  decide +kernel

theorem separation :
    bound a a.{first} p q initialBand.hi {first}Band.lo <
    bound a a.{second} p q initialBand.lo {second}Band.hi := by
  decide +kernel

theorem impact_ce (i : Embed F) (u x₀ x₁ y₀ y₁ d₀ d₁ e : F)
    (hu : 0 < u) (init : u^q = i.val a.k)
    (h₀ : (i.lift a).Impact (i.val a.base) p q u x₀ y₀ d₀)
    (h₁ : (i.lift a).Impact (i.val a.reform) p q u x₁ y₁ d₁)
    (he : 0 < 1 + e) (ce : (1+e) * (1+e) * (y₀ * d₀) = y₁ * d₁) : {sign} := by
  have hb : a.β = 1 := by decide +kernel
  have b := certify i calibration hb (by decide +kernel) (by decide +kernel)
    baseline_box hu init h₀
  have r := certify i calibration hb (by decide +kernel) (by decide +kernel)
    reform_box hu init h₁
  have pos := OrderedRing.mul_pos h₀.2.young h₀.2.retired
  apply (equivalent_sign pos he ce).{projection}.mpr
  exact Std.lt_of_le_of_lt {upper}.2 (Std.lt_of_lt_of_le ((i.lt _ _).mpr separation) {lower}.1)
"""


def _source(m, result, names):
    lit = lean._literal
    p, q = m.alpha.as_integer_ratio()
    tax = m.payroll_tax
    base = m.baseline_tax
    inputs = (
        m.productivity,
        m.alpha,
        m.beta,
        1 - m.depreciation,
        1 + m.population_growth,
        m.initial_capital,
        base,
        tax,
    )
    constants = ", ".join(map(lit, inputs))
    sign, projection, relation, tactic = (
        ("0 < e", "1", "i.val a.base < i.val a.reform", "rw [i.lt]; decide +kernel")
        if tax > base
        else ("e < 0", "2.2", "i.val a.reform < i.val a.base", "rw [i.lt]; decide +kernel")
        if tax < base
        else (
            "e = 0",
            "2.1",
            "i.val a.base = i.val a.reform",
            "exact congrArg i.val (by decide +kernel)",
        )
    )
    audits = "\n".join("#print axioms " + name for name in names)
    return f"""import Pension
open Lean.Grind EconSpec.Pension

def a : Inputs Rat := ⟨{constants}⟩
def p : Nat := {p}
def q : Nat := {q}
def periods : Nat := {m.periods}

theorem parameters :
    0 < p ∧ p < q ∧ (p : Rat) / q = a.α ∧ a.α = {lit(m.alpha)} ∧
    a.A = {lit(m.productivity)} ∧ a.β = {lit(m.beta)} ∧
    a.ω = 1 - {lit(m.depreciation)} ∧ a.G = 1 + {lit(m.population_growth)} ∧
    a.k = {lit(m.initial_capital)} ∧ a.base = {lit(base)} ∧ a.reform = {lit(tax)} ∧
    periods = {m.periods} ∧ 0 < periods := by
  decide +kernel

theorem calibration : a.Valid := by
  unfold Inputs.Valid
  decide +kernel

theorem coefficients :
    a.G * (a.reform - a.base) = {lit(result["old_change_per_wage"])} ∧
    a.G * a.base = {lit(result["baseline_per_wage"])} ∧
    a.G * a.reform = {lit(result["policy_per_wage"])} := by
  decide +kernel

variable {{F : Type u}} [Field F] [LE F] [LT F] [Std.IsLinearOrder F]
  [Std.LawfulOrderLT F] [OrderedRing F]

omit [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
theorem funding (i : Embed F) (workers retirees w₀ w₁ : F)
    (pop : i.val a.G * retirees = workers) :
    workers * (i.val a.base * w₀) = retirees * (i.val a.G * (i.val a.base * w₀)) ∧
    workers * (i.val a.reform * w₁) = retirees * (i.val a.G * (i.val a.reform * w₁)) :=
  ⟨payg _ _ _ _ _ pop, payg _ _ _ _ _ pop⟩

theorem checked (i : Embed F) (Y e : F) (hy : 0 < Y)
    (ce : (1 + e) * old (i.lift a) (i.val a.base) Y = old (i.lift a) (i.val a.reform) Y) :
    {sign} := by
  apply (old_equivalent (i.valid calibration) hy ce).{projection}.mpr
  change {relation}
  {tactic}
{_source_impact(result["birth_zero"])}
{audits}
"""


def proof(model: dict, *, check: bool) -> dict:
    """Generate from validated economic inputs only, without solving a path."""
    m = olg.parse(model)
    G = 1 + m.population_growth
    change = G * (m.payroll_tax - m.baseline_tax)
    solution = {
        "scope": "payg_initial_retirees_and_impact_cohort",
        "population_factor": str(G),
        "baseline_per_wage": str(G * m.baseline_tax),
        "policy_per_wage": str(G * m.payroll_tax),
        "old_change_per_wage": str(change),
        "initial_old_sign": "positive" if change > 0 else "negative" if change < 0 else "zero",
        "birth_zero": _impact(m),
    }
    separated = solution["birth_zero"]["status"] == "separated"
    names = _INSTANCE + (_EXTRA if separated else ())
    audits = ["EconSpec.Pension." + name for name in _GENERAL] + list(names)
    source = _source(m, solution, names)
    formal = bundled_dir("formal")
    library = (formal / "Pension.lean").read_text(encoding="utf-8")
    data = {
        "library": "Pension",
        "library_source": library,
        "source": source,
        "toolchain": (formal / "lean-toolchain").read_text().strip(),
        "status": "unchecked",
        "theorem": "EconSpec.Pension.old_equivalent",
        "binding": {
            "model": m.to_dict(),
            "theorems": audits,
            "variables": {
                "α": "alpha",
                "A": "productivity",
                "β": "beta",
                "ω": "1-depreciation",
                "G": "1+population_growth",
                "k": "initial_capital",
                "base": "baseline_tax",
                "reform": "payroll_tax",
                "y": "young_consumption",
                "d": "retirement_consumption",
                "u^q": "capital[0]",
                "x₀^q": "baseline.path[0].next_capital",
                "x₁^q": "policy.path[0].next_capital",
                "p/q": "alpha",
            },
        },
        "evidence": {
            "calculation": "verified",
            "theorem": "undetermined",
            "birth_zero": "undetermined",
        },
        "assumptions": [
            "Exact ordered field with an embedding of rational inputs.",
            "Common positive initial output and inherited capital, competitive factor shares and payroll-funded benefits.",
            "Cohort conditions use positive consumption, positive returns, both budgets and the household Euler equation.",
            "For the impact sign only: beta=1 and a positive gross equivalent scaling the baseline consumption product to the policy product.",
        ],
        "claim": (
            "PAYG balance and the initial retirees' consumption-equivalent sign. "
            + (
                "Rational enclosures separate first-cohort products at this calibration. "
                if separated
                else "The first-cohort sign is unresolved by this certificate. "
            )
            + "No existence proof, other cohort or steady-state sign, logarithm implementation, "
            "continuous range or uniqueness of a crossing is certified."
        ),
        "compiled": olg.compile_problem(m),
        "solution": solution,
    }
    if check:
        checked = lean._check(
            {
                "toolchain": data["toolchain"],
                "source": library + "\n" + source.removeprefix("import Pension\n"),
                "binding": data["binding"],
            },
            None,
            paper=True,
        )
        data.update({k: checked[k] for k in ("status", "lean", "axioms")})
        data["evidence"]["theorem"] = "proved_conditional"
        if separated:
            data["evidence"]["birth_zero"] = "proved_conditional"
    return data
