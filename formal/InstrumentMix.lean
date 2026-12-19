import Std

/-!
# Subsidies, permits and data-income rights

The laws of entry and consumption are common functions. All results transport
solutions of static market equations. Existence, uniqueness, the choice of
capacity branch and floating-point approximations lie outside these results.
-/

namespace EconSpec.InstrumentMix
open Lean.Grind

variable {R : Type u} [Field R]

structure Base (R : Type u) where
  N : R
  θ : R
  γ : R
  η₁ : R
  η₂ : R
  χs : R
  χc : R
  φ : R

/-- Inputs to entry are N, θ, η₂, d, K₂. Inputs to consumption are
γ, η₁, N+entry, d, K₁. Their functional form is not used in the proof. -/
structure Laws (R : Type u) where
  entry : R → R → R → R → R → R
  consume : R → R → R → R → R → R

/-- The innovation subsidy rate τ is a separate argument. -/
structure Policy (R : Type u) where
  production : R
  purchase : R
  dataTax : R
  share : R
  cap : R
  publicShare : R

def Policy.retained (p : Policy R) := (1 - p.dataTax) * p.share
def Policy.clean (p : Policy R) := {p with purchase := 0, dataTax := 0, share := 1}

/-- The data expenditures P and E are net of the purchase subsidy.
P includes all product lines. Rents and tax payments are separate arguments. -/
structure Allocation (R : Type u) where
  s : R
  d : R
  K₁ : R
  K₂ : R
  n : R
  c : R
  w : R
  π : R
  pK : R
  P : R
  E : R

def Allocation.bill (x : Allocation R) := x.pK * x.K₂
def Allocation.storage (x : Allocation R) := x.w * x.s
def Allocation.value (x : Allocation R) (b : Base R) := x.π * x.n * (1 - b.η₂)
def Allocation.spent (x : Allocation R) (p : Policy R) (τ raw : R) :=
  p.production * (x.pK * x.K₁) + τ * x.bill + p.purchase * (x.storage + raw)

def Policy.receipts (p : Policy R) (raw : R) :=
  p.dataTax * p.share * raw + (1 - p.share) * raw

theorem data_rights (p : Policy R) (raw : R) :
    p.retained * raw + p.receipts raw = raw := by
  unfold Policy.retained Policy.receipts
  grind

/-- The data subsidy less the two public receipts is the exact difference
between storage plus private data income and the buyers' net data spending. -/
theorem data_gap (p : Policy R) (S raw : R) :
    S + p.retained * raw - (1 - p.purchase) * (S + raw) =
      p.purchase * (S + raw) - p.receipts raw := by
  have := data_rights p raw
  grind

variable [LE R] [LT R] [Std.IsLinearOrder R] [Std.LawfulOrderLT R] [OrderedRing R]

/-- Fixed real allocation, common technology and net sectoral expenditures. -/
structure Core (b : Base R) (F : Laws R) (production : R) (x : Allocation R) : Prop where
  spos : 0 < x.s
  dpos : 0 < x.d
  first : 0 < x.K₁
  second : 0 < x.K₂
  output : 0 < x.c
  wage : 0 < x.w
  price : 0 < x.pK
  entry : x.n = F.entry b.N b.θ b.η₂ x.d x.K₂
  consume : x.c = F.consume b.γ b.η₁ (b.N + x.n) x.d x.K₁
  data : x.s = b.χs * x.d
  labor : x.s + b.χc * (x.K₁ + x.K₂) = 1
  processor : x.pK = x.w * b.χc
  line : b.γ * (b.N + x.n) * x.π = x.c
  firmData : b.γ * x.P = (b.γ - 1) * b.η₁ * x.c
  firmCompute : b.γ * ((1 - production) * (x.pK * x.K₁)) = (b.γ - 1) * (1 - b.η₁) * x.c
  entrantData : x.E = x.π * x.n * b.η₂

/-- raw = p_d d, ξ is the permit price and T is a signed lump-sum tax.
Storage wages plus raw data revenue equal gross intermediary sales. -/
structure Market (b : Base R) (F : Laws R) (p : Policy R) (τ : R)
    (x : Allocation R) (raw ξ T : R) : Prop where
  core : Core b F p.production x
  rate : 0 ≤ τ
  net : τ < 1
  rawIncome : 0 ≤ raw
  intermediary : (1 - p.purchase) * (x.storage + raw) = x.P + x.E
  supply : p.retained * raw = x.c * b.φ * x.d * x.d
  innovation : (1 - τ) * x.bill + ξ * x.K₂ = x.value b
  capacity : x.K₂ ≤ p.cap
  permit : 0 ≤ ξ
  complementary : ξ * (p.cap - x.K₂) = 0
  fiscal : T + p.receipts raw + p.publicShare * (ξ * x.K₂) = x.spent p τ raw

variable {b : Base R} {F : Laws R} {p : Policy R} {x : Allocation R} {τ raw ξ T : R}

/-- Neither entry payments nor public receipts can be distributed twice.
The household budget follows from technology, optimal expenditures and
the government budget, without assuming that household identity. -/
theorem household_budget (h : Market b F p τ x raw ξ T) (hg : b.γ ≠ 0) :
    x.E + (1 - τ) * x.bill + ξ * x.K₂ = x.π * x.n ∧
    x.c + T = x.w + b.N * x.π + p.retained * raw + (1 - p.publicShare) * (ξ * x.K₂) := by
  have entrant : x.E + (1 - τ) * x.bill + ξ * x.K₂ = x.π * x.n := by
    have hi := h.innovation
    unfold Allocation.value at hi
    have := h.core.entrantData
    grind
  have sales : x.c = (b.N + x.n) * x.π + x.P + (1 - p.production) * (x.pK * x.K₁) := by
    have := h.core.line
    have := h.core.firmData
    have := h.core.firmCompute
    have eq : b.γ * (x.c - ((b.N + x.n) * x.π + x.P + (1 - p.production) * (x.pK * x.K₁))) = 0 := by
      grind
    have := congrArg (fun z => b.γ⁻¹ * z) eq
    have := Field.mul_inv_cancel hg
    grind
  have resources : x.storage + x.pK * x.K₁ + x.bill = x.w := by
    have := congrArg (fun z => x.w * z) h.core.labor
    unfold Allocation.storage Allocation.bill
    rw [h.core.processor]
    grind
  have cash := h.fiscal
  unfold Allocation.spent at cash
  have := h.intermediary
  have := data_rights p raw
  exact ⟨entrant, by grind⟩

/-- At the specified full-cap allocation the break-even cutoff may be
negative. This condition by itself does not determine any slack allocation. -/
def cutoff (b : Base R) (x : Allocation R) := 1 - x.value b / x.bill

theorem switch (hP : 0 < x.pK) (hK : 0 < x.K₂)
    (foc : (1 - τ) * x.bill + ξ * x.K₂ = x.value b) :
    ξ = (τ - cutoff b x) * x.pK ∧
    (0 ≤ ξ ↔ cutoff b x ≤ τ) ∧ (0 < ξ ↔ cutoff b x < τ) ∧
    (ξ = 0 ↔ τ = cutoff b x) := by
  have hb : 0 < x.bill := OrderedRing.mul_pos hP hK
  have cost : (τ - cutoff b x) * x.bill = ξ * x.K₂ := by
    have := Field.mul_inv_cancel (show x.bill ≠ 0 by grind)
    unfold cutoff
    rw [Field.div_eq_mul_inv]
    grind
  have eq : ξ = (τ - cutoff b x) * x.pK := by
    unfold Allocation.bill at cost
    have := congrArg (fun v => v * x.K₂⁻¹) cost
    have := Field.mul_inv_cancel (show x.K₂ ≠ 0 by grind)
    grind
  have hp := OrderedRing.mul_pos_iff (a := τ - cutoff b x) (b := x.pK)
  have hn := OrderedRing.mul_pos_iff (a := -(τ - cutoff b x)) (b := x.pK)
  have hn' : -(τ - cutoff b x) * x.pK = -ξ := by grind
  grind

theorem slack_zero (h : Market b F p τ x raw ξ T) (hs : x.K₂ < p.cap) :
    ξ = 0 := by
  have := Field.mul_inv_cancel (show p.cap - x.K₂ ≠ 0 by grind)
  have := congrArg (fun v => v * (p.cap - x.K₂)⁻¹) h.complementary
  grind

def extra (x : Allocation R) (τ τ' : R) := (τ' - τ) * x.bill
def newPrice (x : Allocation R) (τ τ' ξ : R) := ξ + (τ' - τ) * x.pK
def newTax (x : Allocation R) (p : Policy R) (τ τ' T : R) :=
  T + (1 - p.publicShare) * extra x τ τ'

/-- A finite increase or decrease in the subsidy preserves the full-cap
allocation exactly when the new rate clears the supporting threshold. -/
theorem full_support {τ' : R} (h : Market b F p τ x raw ξ T) (full : x.K₂ = p.cap)
    (lo : 0 ≤ τ') (hi : τ' < 1) :
    Market b F p τ' x raw (newPrice x τ τ' ξ) (newTax x p τ τ' T) ↔
      cutoff b x ≤ τ' := by
  have rent : newPrice x τ τ' ξ * x.K₂ - ξ * x.K₂ = extra x τ τ' := by
    unfold newPrice extra Allocation.bill
    grind
  have foc : (1 - τ') * x.bill + newPrice x τ τ' ξ * x.K₂ = x.value b := by
    have := h.innovation
    unfold extra at rent
    grind
  have price := (switch h.core.price h.core.second foc).2.1
  constructor
  · exact fun updated => price.mp updated.permit
  · intro threshold
    refine ⟨h.core, lo, hi, h.rawIncome, h.intermediary, h.supply, foc,
      h.capacity, price.mpr threshold, ?_, ?_⟩
    · rw [full]
      grind
    · have spend : x.spent p τ' raw - x.spent p τ raw = extra x τ τ' := by
        unfold Allocation.spent extra
        grind
      have := h.fiscal
      have := congrArg (fun z => p.publicShare * z) rent
      unfold newTax
      grind

theorem feasible {τ' : R} (h : Market b F p τ x raw ξ T) (full : x.K₂ = p.cap)
    (lo : 0 ≤ τ') (hi : τ' < 1) :
    (∃ price tax, Market b F p τ' x raw price tax) ↔ cutoff b x ≤ τ' := by
  constructor
  · rintro ⟨_, _, updated⟩
    exact (switch h.core.price h.core.second updated.innovation).2.1.mp updated.permit
  · intro ok
    exact ⟨_, _, (full_support h full lo hi).mpr ok⟩

/-- Keep the same real allocation and data income. The change in permit
payments exactly absorbs the extra subsidy. The public fraction of the
increment finances part of the outlay, the remaining fraction equals
both the incremental household rent and its incremental lump-sum tax. -/
structure Incidence (b : Base R) (F : Laws R) (p : Policy R) (τ τ' : R)
    (x : Allocation R) (raw ξ T : R) : Prop where
  after : Market b F p τ' x raw (newPrice x τ τ' ξ) (newTax x p τ τ' T)
  extraPos : 0 < extra x τ τ'
  priceRise : ξ < newPrice x τ τ' ξ
  netPrice : (1 - τ') * x.pK + newPrice x τ τ' ξ = (1 - τ) * x.pK + ξ
  subsidy : x.spent p τ' raw - x.spent p τ raw = extra x τ τ'
  rent : newPrice x τ τ' ξ * x.K₂ - ξ * x.K₂ = extra x τ τ'
  publicRent : p.publicShare * (newPrice x τ τ' ξ * x.K₂) -
    p.publicShare * (ξ * x.K₂) = p.publicShare * extra x τ τ'
  privateRent : (1 - p.publicShare) * (newPrice x τ τ' ξ * x.K₂) -
    (1 - p.publicShare) * (ξ * x.K₂) = newTax x p τ τ' T - T
  tax : newTax x p τ τ' T - T = (1 - p.publicShare) * extra x τ τ'
  burden : T ≤ newTax x p τ τ' T ∧ newTax x p τ τ' T ≤ T + extra x τ τ'
  allPublic : newTax x p τ τ' T = T ↔ p.publicShare = 1
  allPrivate : newTax x p τ τ' T = T + extra x τ τ' ↔ p.publicShare = 0

theorem raise_subsidy {τ' : R} (h : Market b F p τ x raw ξ T) (full : x.K₂ = p.cap)
    (increase : τ < τ') (net : τ' < 1)
    (lo : 0 ≤ p.publicShare) (hi : p.publicShare ≤ 1) :
    Incidence b F p τ τ' x raw ξ T := by
  have hd : 0 < τ' - τ := by grind
  have hp := OrderedRing.mul_pos hd h.core.price
  have hb : 0 < extra x τ τ' :=
    OrderedRing.mul_pos hd (OrderedRing.mul_pos h.core.price h.core.second)
  have rent : newPrice x τ τ' ξ * x.K₂ - ξ * x.K₂ = extra x τ τ' := by
    unfold newPrice extra Allocation.bill
    grind
  have spend : x.spent p τ' raw - x.spent p τ raw = extra x τ τ' := by
    unfold Allocation.spent extra
    grind
  have support := (switch h.core.price h.core.second h.innovation).2.1.mp h.permit
  have rate : 0 ≤ τ' := by have := h.rate; grind
  have next := (full_support h full rate net).mpr (by grind)
  have low := OrderedRing.mul_nonneg (show 0 ≤ 1 - p.publicShare by grind)
    (show 0 ≤ extra x τ τ' by grind)
  have high := OrderedRing.mul_nonneg lo (show 0 ≤ extra x τ τ' by grind)
  have zero := Field.mul_inv_cancel (show extra x τ τ' ≠ 0 by grind)
  refine ⟨next, hb, ?_, ?_, spend, rent, ?_, ?_, ?_, ?_, ?_, ?_⟩
  · unfold newPrice
    grind
  · unfold newPrice
    grind
  · have := congrArg (fun z => p.publicShare * z) rent
    grind
  · have := congrArg (fun z => (1 - p.publicShare) * z) rent
    unfold newTax
    grind
  · unfold newTax
    grind
  · unfold newTax
    grind
  · unfold newTax
    constructor
    · intro e
      have := congrArg (fun z => z * (extra x τ τ')⁻¹) e
      grind
    · intro e
      rw [e]
      grind
  · unfold newTax
    constructor
    · intro e
      have := congrArg (fun z => z * (extra x τ τ')⁻¹) e
      grind
    · intro e
      rw [e]
      grind

/-- Remove just the data instruments. The comparison keeps the compute
subsidies, capacity, permit price, sharing of rents and lump-sum tax. -/
theorem remove_data (h : Market b F p τ x raw ξ T) (hm : 0 < p.retained) :
    p.purchase * (x.storage + raw) = p.receipts raw ↔
    Market b F p.clean τ x (p.retained * raw) ξ T := by
  have gap := data_gap p x.storage raw
  have sale := h.intermediary
  constructor
  · intro he
    refine ⟨h.core, h.rate, h.net, ?_, ?_, ?_, h.innovation, h.capacity, h.permit,
      h.complementary, ?_⟩
    · exact OrderedRing.mul_nonneg (by grind) h.rawIncome
    · simp only [Policy.clean]
      grind
    · have := h.supply
      simp only [Policy.clean, Policy.retained] at *
      grind
    · have fiscal := h.fiscal
      unfold Allocation.spent at fiscal
      simp only [Policy.clean, Policy.receipts, Allocation.spent]
      grind
  · intro he
    have := he.intermediary
    simp only [Policy.clean] at this
    grind

/-- With full private data ownership and equal positive nominal rates,
the subsidy still covers storage wages that are absent from the tax base. -/
theorem equal_rates_fail (h : Market b F p τ x raw ξ T)
    (privateData : p.share = 1) (same : p.purchase = p.dataTax)
    (positive : 0 < p.dataTax) (below : p.dataTax < 1) :
    ¬ Market b F p.clean τ x (p.retained * raw) ξ T := by
  have hm : 0 < p.retained := by unfold Policy.retained; rw [privateData]; grind
  intro hc
  have gap := (remove_data h hm).mpr hc
  unfold Policy.receipts at gap
  rw [privateData, same] at gap
  have hw : 0 < x.storage := OrderedRing.mul_pos h.core.wage h.core.spos
  have := OrderedRing.mul_pos positive hw
  grind

/-- R₀ is raw data income before the data interventions. S is the fixed
storage wage bill. Keep the two compute interventions and permit regime. -/
def matchingRate (m S R₀ : R) := (1 - m) * R₀ / (m * S + R₀)

def Policy.matched (p : Policy R) (x : Allocation R) (R₀ : R) :=
  {p with purchase := matchingRate p.retained x.storage R₀}

theorem matched_rate {m S R₀ : R} (hm : 0 < m) (hu : m ≤ 1) (hs : 0 < S) (hr : 0 ≤ R₀) :
    0 ≤ matchingRate m S R₀ ∧ matchingRate m S R₀ < 1 ∧
    0 ≤ R₀ / m ∧ m * (R₀ / m) = R₀ ∧
    matchingRate m S R₀ * (S + R₀ / m) = (1 - m) * (R₀ / m) := by
  let D := m * S + R₀
  let σ := matchingRate m S R₀
  have hmS := OrderedRing.mul_pos hm hs
  have hp : 0 < D := by unfold D; grind
  have mul : σ * D = (1 - m) * R₀ := by
    have := Field.mul_inv_cancel (show D ≠ 0 by grind)
    change ((1 - m) * R₀ / D) * D = _
    rw [Field.div_eq_mul_inv]
    grind
  have bound : 0 ≤ σ ∧ σ < 1 := by
    have := OrderedRing.mul_nonneg (show 0 ≤ 1 - m by grind) hr
    have := OrderedRing.mul_nonneg (show 0 ≤ m by grind) hr
    have := OrderedRing.mul_pos_iff (a := -σ) (b := D)
    have := OrderedRing.mul_pos_iff (a := 1 - σ) (b := D)
    have lt : 0 < (1 - σ) * D := by unfold D at *; grind
    have le : -σ * D ≤ 0 := by grind
    grind
  have retained : m * (R₀ / m) = R₀ := by
    have := Field.mul_inv_cancel (show m ≠ 0 by grind)
    rw [Field.div_eq_mul_inv]
    grind
  have rawPos : 0 ≤ R₀ / m := by
    have := OrderedRing.mul_pos_iff (a := m) (b := -(R₀ / m))
    have h : m * -(R₀ / m) ≤ 0 := by grind
    grind
  refine ⟨bound.1, bound.2, rawPos, retained, ?_⟩
  change σ * (S + R₀ / m) = _
  have := congrArg (fun z => z * m⁻¹) mul
  have := Field.mul_inv_cancel (show m ≠ 0 by grind)
  unfold D at *
  rw [Field.div_eq_mul_inv]
  grind

/-- Construct a compensated policy at the same allocation. The result
also covers R₀=0, when the matching purchase subsidy is exactly zero. -/
theorem match_data {R₀ : R} (h : Market b F p.clean τ x R₀ ξ T)
    (hm : 0 < p.retained) (hu : p.retained ≤ 1) :
    0 ≤ (p.matched x R₀).purchase ∧ (p.matched x R₀).purchase < 1 ∧
    Market b F (p.matched x R₀) τ x (R₀ / p.retained) ξ T ∧
    (p.matched x R₀).purchase * (x.storage + R₀ / p.retained) =
      p.receipts (R₀ / p.retained) := by
  have hs : 0 < x.storage := OrderedRing.mul_pos h.core.wage h.core.spos
  obtain ⟨lo, hi, hr, retained, cost⟩ := matched_rate hm hu hs h.rawIncome
  have eq : matchingRate p.retained x.storage R₀ * (x.storage + R₀ / p.retained) =
      p.receipts (R₀ / p.retained) := by
    have := data_rights p (R₀ / p.retained)
    grind
  refine ⟨lo, hi, ?_, eq⟩
  refine ⟨h.core, h.rate, h.net, hr, ?_, ?_, h.innovation, h.capacity, h.permit,
    h.complementary, ?_⟩
  · have sale := h.intermediary
    simp only [Policy.clean] at sale
    simp only [Policy.matched]
    grind
  · have old := h.supply
    simp only [Policy.clean, Policy.retained] at old
    change p.retained * (R₀ / p.retained) = _
    grind
  · have old := h.fiscal
    simp only [Policy.clean, Policy.receipts, Allocation.spent] at old
    change T + p.receipts (R₀ / p.retained) + p.publicShare * (ξ * x.K₂) =
      x.spent (p.matched x R₀) τ (R₀ / p.retained)
    simp only [Allocation.spent, Policy.matched]
    grind

/-! ## An exact, independent example

Take N=1, θ=0, γ=2, η₁=η₂=1/2 and χs=χc=φ=1/4. The positive
technology values at this point satisfy n²=d K₂ and c²=(N+n)³ d K₁.
No implementation of fractional exponentiation over Rat is assumed.
-/

namespace Example

def base : Base Rat := ⟨1, 0, 2, 1/2, 1/2, 1/4, 1/4, 1/4⟩
def rules : Policy Rat := ⟨0, 2/5, 1/2, 1, 1, 1/2⟩
def point : Allocation Rat := ⟨1/4, 1, 2, 1, 1, 4, 2, 1, 1/2, 1, 1/2⟩

private theorem same_positive_root (a z : Rat) (ha : 0 < a) (hz : 0 < z)
    (eq : a * a = z * z) : a = z := by
  have := Field.mul_inv_cancel (show a + z ≠ 0 by grind)
  have product : (a - z) * (a + z) = 0 := by grind
  have := congrArg (fun n => n * (a + z)⁻¹) product
  grind

theorem exact_case (F : Laws Rat)
    (entry : let z := F.entry 1 0 (1/2) 1 1; 0 < z ∧ z * z = point.d * point.K₂)
    (consume : let z := F.consume 2 (1/2) 2 1 2; 0 < z ∧
      z * z = (base.N + point.n)^3 * point.d * point.K₁) :
    Market base F rules.clean (1/2) point 1 (1/4) (1/8) ∧
    rules.matched point 1 = rules ∧
    Market base F rules (1/2) point 2 (1/4) (1/8) ∧
    Market base F rules (3/4) point 2 (3/8) (3/16) ∧
    extra point (1/2) (3/4) = 1/8 := by
  have hn : point.n = F.entry 1 0 (1/2) 1 1 := by
    apply same_positive_root _ _ (by decide +kernel) entry.1
    rw [entry.2]
    decide +kernel
  have hc : point.c = F.consume 2 (1/2) (base.N + point.n) 1 2 := by
    rw [show base.N + point.n = 2 by decide +kernel]
    apply same_positive_root _ _ (by decide +kernel) consume.1
    rw [consume.2]
    decide +kernel
  have clean : Market base F rules.clean (1/2) point 1 (1/4) (1/8) := by
    constructor
    · constructor <;> first | exact hn | exact hc | decide +kernel
    all_goals decide +kernel
  have matchEq : rules.matched point 1 = rules := by
    unfold Policy.matched
    rw [show matchingRate rules.retained point.storage 1 = 2/5 by decide +kernel]
    rfl
  have matched := (match_data (p := rules) clean (by decide +kernel) (by decide +kernel)).2.2.1
  rw [matchEq, show 1 / rules.retained = 2 by decide +kernel] at matched
  have raised := (raise_subsidy (τ' := 3/4) matched (by decide +kernel) (by decide +kernel)
    (by decide +kernel) (by decide +kernel) (by decide +kernel)).after
  rw [show newPrice point (1/2) (3/4) (1/4) = 3/8 by decide +kernel,
      show newTax point rules (1/2) (3/4) (1/8) = 3/16 by decide +kernel] at raised
  exact ⟨clean, matchEq, matched, raised, by decide +kernel⟩

end Example

end EconSpec.InstrumentMix

#print axioms EconSpec.InstrumentMix.data_rights
#print axioms EconSpec.InstrumentMix.data_gap
#print axioms EconSpec.InstrumentMix.household_budget
#print axioms EconSpec.InstrumentMix.switch
#print axioms EconSpec.InstrumentMix.slack_zero
#print axioms EconSpec.InstrumentMix.full_support
#print axioms EconSpec.InstrumentMix.feasible
#print axioms EconSpec.InstrumentMix.raise_subsidy
#print axioms EconSpec.InstrumentMix.remove_data
#print axioms EconSpec.InstrumentMix.equal_rates_fail
#print axioms EconSpec.InstrumentMix.matched_rate
#print axioms EconSpec.InstrumentMix.match_data
#print axioms EconSpec.InstrumentMix.Example.exact_case
