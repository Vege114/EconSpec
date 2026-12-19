"""Conditional instrument-mix certificates and separately audited numerical comparisons."""

from __future__ import annotations

import math
from dataclasses import replace
from fractions import Fraction

from . import data_compute as dc
from . import instruments as mix
from . import proof as lean
from .model import SpecError, rational
from .resources import bundled_dir

_LIBRARY = "InstrumentMix"
_GENERAL = (
    "data_rights",
    "data_gap",
    "household_budget",
    "switch",
    "slack_zero",
    "full_support",
    "feasible",
    "raise_subsidy",
    "remove_data",
    "equal_rates_fail",
    "matched_rate",
    "match_data",
    "Example.exact_case",
)
_INSTANCE = (
    "parameters",
    "coefficients",
    "checked",
    "threshold",
    "support",
    "removal",
    "compensated",
)
_BASE = ("N", "theta", "gamma", "eta1", "eta2", "chi_s", "chi_c", "phi")
_POLICY = (
    "production_compute",
    "data_purchase",
    "data_income_tax",
    "household_data_share",
    "innovation_capacity",
    "public_rent_share",
)


def _unsupported(message):
    return SpecError("unsupported_proof", "model.innovation_capacity", message)


def _precision(path):
    return SpecError("precision_loss", path, "The binary64 intervention cannot resolve this wedge.")


def _rational_inputs(model, m):
    """Read written literals independently of the numerical solver's binary64 values."""
    stored = m.to_dict()
    sources = (
        ("base.parameters.", _BASE, model["base"]["parameters"], stored["base"]["parameters"]),
        ("subsidies.", mix.SUBSIDIES, model.get("subsidies", {}), stored["subsidies"]),
        ("", mix.OPTIONS, model, stored),
    )
    q = {}
    for prefix, keys, raw, defaults in sources:
        for k in keys:
            path = "model." + prefix + k
            q[k] = rational(raw.get(k, defaults[k]), path, digits=64)
            if k in (
                *mix.SUBSIDIES,
                "data_income_tax",
                "public_rent_share",
                "household_data_share",
                "eta1",
                "eta2",
                "gamma",
            ) and not math.isclose(float(1 - q[k]), 1 - defaults[k], rel_tol=dc.TOL):
                raise _precision(path)
    m0 = (1 - q["data_income_tax"]) * q["household_data_share"]
    if not math.isclose(float(1 - m0), 1 - m.retained_share, rel_tol=dc.TOL):
        raise _precision("model.household_data_share")
    raised = (1 + q["innovation_compute"]) / 2
    if not m.subsidies.innovation_compute < float(raised) < 1:
        raise _precision("model.subsidies.innovation_compute")
    a = 1 / q["gamma"]
    qp, qi, qd = (1 - q[name] for name in mix.SUBSIDIES)
    reduced = {
        "A": (1 - a) * q["eta1"] / qd,
        "B": (1 - a) * (1 - q["eta1"]) / qp,
        "C": a * q["eta2"] / qd,
        "D": a * (1 - q["eta2"]) / qi,
        "H": q["phi"] / (m0 * q["chi_s"] ** 2),
        "m": m0,
        "j_cap": q["chi_c"] * q["innovation_capacity"],
    }
    if reduced["j_cap"] >= 1:
        raise _unsupported("Full capacity must leave labor for production and storage.")
    return q, reduced, raised


def _source(q, reduced, raised):
    """Only canonical rational literals cross into the fixed Lean template."""
    v = {k: lean._literal(value) for k, value in {**q, **reduced}.items()}
    base = ", ".join(v[k] for k in _BASE)
    policy = ", ".join(v[k] for k in _POLICY)
    audits = "\n".join("#print axioms " + k for k in _INSTANCE)
    return f"""import InstrumentMix
open EconSpec.InstrumentMix

def b : Base Rat := ⟨{base}⟩
def p : Policy Rat := ⟨{policy}⟩
def rate : Rat := {v["innovation_compute"]}
def raised : Rat := {lean._literal(raised)}

theorem parameters :
    0 < b.N ∧ 0 ≤ b.θ ∧ b.θ ≤ 1 ∧ 1 < b.γ ∧
    0 < b.η₁ ∧ b.η₁ < 1 ∧ 0 < b.η₂ ∧ b.η₂ < 1 ∧
    0 < b.χs ∧ 0 < b.χc ∧ 0 ≤ b.φ ∧
    0 ≤ p.production ∧ p.production < 1 ∧ 0 ≤ p.purchase ∧ p.purchase < 1 ∧
    0 ≤ p.dataTax ∧ p.dataTax < 1 ∧ 0 < p.share ∧ p.share ≤ 1 ∧
    0 < p.cap ∧ b.χc * p.cap < 1 ∧ 0 ≤ p.publicShare ∧ p.publicShare ≤ 1 ∧
    0 < p.retained ∧ p.retained ≤ 1 ∧ 0 ≤ rate ∧ rate < raised ∧ raised < 1 := by
  decide +kernel

theorem coefficients :
    b.N = {v["N"]} ∧ b.θ = {v["theta"]} ∧ b.γ = {v["gamma"]} ∧
    b.χs = {v["chi_s"]} ∧ b.χc = {v["chi_c"]} ∧
    p.share = {v["household_data_share"]} ∧ p.publicShare = {v["public_rent_share"]} ∧
    p.purchase = {v["data_purchase"]} ∧ p.retained = {v["m"]} ∧
    b.χc * p.cap = {v["j_cap"]} ∧ raised = (1 + rate) / 2 ∧
    (1 - 1/b.γ) * b.η₁ / (1-p.purchase) = {v["A"]} ∧
    (1 - 1/b.γ) * (1-b.η₁) / (1-p.production) = {v["B"]} ∧
    (1/b.γ) * b.η₂ / (1-p.purchase) = {v["C"]} ∧
    (1/b.γ) * (1-b.η₂) / (1-rate) = {v["D"]} ∧
    b.φ / (p.retained * b.χs * b.χs) = {v["H"]} := by
  decide +kernel

variable (F : Laws Rat) (x : Allocation Rat) (raw ξ T : Rat)

theorem checked (before : Market b F p rate x raw ξ T) (full : x.K₂ = p.cap) :
    (∀ τ' : Rat, rate < τ' → τ' < 1 → Incidence b F p rate τ' x raw ξ T) ∧
    Incidence b F p rate raised x raw ξ T := by
  have all : ∀ τ' : Rat, rate < τ' → τ' < 1 → Incidence b F p rate τ' x raw ξ T :=
    fun _ inc net => raise_subsidy before full inc net (by decide +kernel) (by decide +kernel)
  exact ⟨all, all raised (by decide +kernel) (by decide +kernel)⟩

theorem threshold (h : Market b F p rate x raw ξ T) :
    ξ = (rate - cutoff b x) * x.pK ∧
    (0 ≤ ξ ↔ cutoff b x ≤ rate) ∧ (0 < ξ ↔ cutoff b x < rate) ∧
    (ξ = 0 ↔ rate = cutoff b x) :=
  switch h.core.price h.core.second h.innovation

theorem support (h : Market b F p rate x raw ξ T) (full : x.K₂ = p.cap)
    (τ' : Rat) (lo : 0 ≤ τ') (hi : τ' < 1) :
    (∃ price tax, Market b F p τ' x raw price tax) ↔ cutoff b x ≤ τ' :=
  feasible h full lo hi

theorem removal (h : Market b F p rate x raw ξ T) :
    p.purchase * (x.storage + raw) = p.receipts raw ↔
      Market b F p.clean rate x (p.retained * raw) ξ T :=
  remove_data h (by decide +kernel)

theorem compensated (h : Market b F p.clean rate x raw ξ T) :
    0 ≤ (p.matched x raw).purchase ∧ (p.matched x raw).purchase < 1 ∧
    Market b F (p.matched x raw) rate x (raw / p.retained) ξ T ∧
    (p.matched x raw).purchase * (x.storage + raw / p.retained) =
      p.receipts (raw / p.retained) :=
  match_data h (by decide +kernel) (by decide +kernel)

{audits}
"""


def _pair_check(before, after, extra):
    errors = {}
    for k in (*dc.QUANTITIES, "p_Kc", "w", "p_D1_net", "p_D2_net", "household_profit"):
        extra[k] = (before[k], after[k])
    for key, (lhs, rhs) in extra.items():
        if not math.isfinite(lhs) or not math.isfinite(rhs):
            raise SpecError("numeric_range", "model", "Unresolved comparison.")
        floor = 1.0 if key in ("log_c", "W", "tax") else 0.0
        scale = max(floor, abs(lhs), abs(rhs))
        errors[key] = lhs / scale - rhs / scale if scale else 0.0
    residual = max(map(abs, errors.values()))
    if residual > dc.TOL:
        raise SpecError("numeric_range", "model", "The numerical comparison failed its audit.")
    return {"valid": True, "residual": residual, "residuals": errors, "tolerance": dc.TOL}


def _run(m):
    candidate = mix.solve_market(m)
    checks = mix.verify(m, candidate)
    if not checks["valid"]:
        raise SpecError("numeric_range", "model", "The illustrative market failed its audit.")
    return {"model": m.to_dict(), "candidate": candidate, "checks": checks}


def _raise(m, z, raised):
    after = _run(replace(m, subsidies=replace(m.subsidies, innovation_compute=float(raised))))
    row = after["candidate"]
    if row["capacity_branch"] != "binding" or after["checks"]["near_switch"]:
        raise _precision("model.innovation_capacity")
    change = float(raised) - m.subsidies.innovation_compute
    amount = change * z["compute_bill"]
    public = m.public_rent_share * amount
    private = (1 - m.public_rent_share) * amount
    marginal = z["pi"] * z["delta_N"] * (1 - m.base.eta2)
    cutoff = 1 - marginal / z["compute_bill"]
    if not math.isfinite(cutoff) or not 0 < amount:
        raise _precision("model.innovation_capacity")
    checks = _pair_check(
        z,
        row,
        {
            "permit": (row["permit_price"], z["permit_price"] + change * z["p_Kc"]),
            "effective_price": (row["p_Kc2"] + row["permit_price"], z["p_Kc2"] + z["permit_price"]),
            "entry_cost": (z["entry_cost"], row["entry_cost"]),
            "subsidy": (row["subsidy"], z["subsidy"] + amount),
            "rent": (row["capacity_rent"], z["capacity_rent"] + amount),
            "public": (row["public_rent"], z["public_rent"] + public),
            "private": (row["household_rent"], z["household_rent"] + private),
            "tax": (row["tax"], z["tax"] + private),
        },
    )
    return {
        "after": after,
        "cutoff": cutoff,
        "extra": amount,
        "deltas": {
            key: row[key] - z[key]
            for key in (
                "subsidy",
                "permit_price",
                "capacity_rent",
                "public_rent",
                "household_rent",
                "tax",
                "d",
                "K_c2",
                "W",
            )
        },
        "comparison_checks": checks,
    }


def _match(m, z, retained):
    clean = _run(
        replace(
            m,
            subsidies=replace(m.subsidies, data_purchase=0),
            data_income_tax=0,
            household_data_share=1,
        )
    )
    before = clean["candidate"]
    storage = Fraction(str(before["w"])) * Fraction(str(before["L_s"]))
    income = Fraction(str(before["raw_data_revenue"]))
    exact = (1 - retained) * income / (retained * storage + income)
    rate = float(exact)
    if rate >= 1 or bool(exact) != bool(rate):
        raise _precision("model.subsidies.data_purchase")
    matched = _run(replace(m, subsidies=replace(m.subsidies, data_purchase=rate)))
    row = matched["candidate"]
    checks = _pair_check(
        before,
        row,
        {
            "data_gap": (row["data_subsidy"], row["data_tax"] + row["public_data_revenue"]),
            "data_income": (before["household_data_income"], row["household_data_income"]),
            "tax": (before["tax"], row["tax"]),
            "permit": (before["permit_price"], row["permit_price"]),
        },
    )
    return {
        "clean": clean,
        "matched": matched,
        "matching_rate": rate,
        "input_gap": z["data_subsidy"] - z["data_tax"] - z["public_data_revenue"],
        "comparison_checks": checks,
    }


def proof(model: dict, *, check: bool) -> dict:
    """Bind the exact inputs and conditional market implications to a capped model."""
    m = mix.parse(model)
    if m.innovation_capacity is None:
        raise _unsupported("Provide a finite innovation capacity for the permit theorem.")
    q, reduced, raised = _rational_inputs(model, m)
    solution = mix.solve(m)
    if solution["checks"]["capacity_branch"] != "binding" or solution["checks"]["near_switch"]:
        raise _unsupported(
            "Use a capacity with a positive rent clearly separated from the switching point."
        )
    candidate = solution["candidate"]
    formal = bundled_dir("formal")
    library = (formal / (_LIBRARY + ".lean")).read_text(encoding="utf-8")
    source = _source(q, reduced, raised)
    audits = ["EconSpec.InstrumentMix." + name for name in _GENERAL] + list(_INSTANCE)
    result = {
        "library": _LIBRARY,
        "library_source": library,
        "source": source,
        "toolchain": (formal / "lean-toolchain").read_text().strip(),
        "status": "unchecked",
        "evidence": {"calculation": "verified", "theorem": "undetermined"},
        "theorem": "EconSpec.InstrumentMix.raise_subsidy",
        "binding": {
            "parameters": {k: str(v) for k, v in q.items()},
            "coefficients": {k: str(v) for k, v in reduced.items()},
            "raised_rate": str(raised),
            "theorems": audits,
            "variables": {
                "τ": "subsidies.innovation_compute",
                "raw": "raw_data_revenue",
                "ξ": "permit_price",
                "T": "tax",
                "x.s": "L_s",
                "x.d": "d",
                "x.K₁": "K_c1",
                "x.K₂": "K_c2",
                "x.n": "delta_N",
                "x.c": "c",
                "x.π": "pi",
                "x.w": "w",
                "x.pK": "p_Kc",
                "x.P": "(N+delta_N)*p_D1_net*d",
                "x.E": "p_D2_net*d",
                "x.storage": "w*L_s",
                "x.bill": "compute_bill",
                "x.value": "pi*delta_N*(1-eta2)",
            },
        },
        "assumptions": [
            "Market equations, common entry and consumption functions, and a signed lump-sum tax.",
            "Only the innovation subsidy changes in the permit theorem. Initial innovation use equals the physical cap.",
            "Data compensation starts from full private data ownership, zero data tax and no purchase subsidy. Compute policies and the cap stay fixed.",
        ],
        "claim": (
            "A higher innovation subsidy admits the same full-cap allocation with extra permit rent equal to extra spending. "
            "The matching data subsidy restores the reference allocation. These are conditional algebraic statements. "
            "The numerical roots, capacity branch and uniqueness are not certified."
        ),
        "compiled": mix.compile_problem(m),
        "solution": solution,
        "illustrations": {
            "permit": _raise(m, candidate, raised),
            "data": _match(m, candidate, reduced["m"]),
        },
    }
    if check:
        # Use the bundled multi-theorem checker on the complete fresh source.
        # The exported two-file form keeps the import for independent compilation.
        combined = {
            "toolchain": result["toolchain"],
            "source": library + "\n" + source.removeprefix("import InstrumentMix\n"),
            "binding": result["binding"],
        }
        checked = lean._check(combined, None, paper=True)
        result.update({k: checked[k] for k in ("status", "lean", "axioms")})
        result["evidence"]["theorem"] = "proved_conditional"
    return result
