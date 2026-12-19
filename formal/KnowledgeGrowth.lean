import Std

/-!
# Knowledge investment and long-run growth

For σ = m/n > 0 the auxiliary variable z = g^σ is specified by z > 0
and z^n = g^m. Prices and growth need not be rational. Necessity uses only
ordered-field laws. Sufficiency takes a separate root-existence assumption.
-/

namespace EconSpec.KnowledgeGrowth
open Lean.Grind

variable {F : Type u} [Field F] [LE F] [LT F] [Std.IsLinearOrder F]
  [Std.LawfulOrderLT F] [OrderedRing F]

private theorem pos_pow {x : F} (hx : 0 < x) (k : Nat) : 0 < x^k := by
  induction k with
  | zero => rw [Semiring.pow_zero]; grind
  | succ k ih => rw [Semiring.pow_succ]; exact OrderedRing.mul_pos ih hx

private theorem strict_pow {x y : F} (hx : 0 ≤ x) (h : x < y) (k : Nat) :
    x^(k+1) < y^(k+1) := by
  induction k with
  | zero => simp only [Semiring.pow_succ, Semiring.pow_zero]; grind
  | succ k ih =>
    rw [Semiring.pow_succ x (k+1), Semiring.pow_succ y (k+1)]
    have := OrderedRing.mul_le_mul_of_nonneg_right (show x^(k+1) ≤ y^(k+1) by grind) hx
    have := OrderedRing.mul_lt_mul_of_pos_left h (pos_pow (show 0 < y by grind) (k+1))
    grind

private theorem power_lt {x y : F} {k : Nat} (hk : 0 < k) (hx : 0 ≤ x) (hy : 0 ≤ y) :
    x^k < y^k ↔ x < y := by
  obtain ⟨j, rfl⟩ := Nat.exists_eq_succ_of_ne_zero (show k ≠ 0 by omega)
  refine ⟨fun hp => ?_, fun h => strict_pow hx h j⟩
  by_cases h : y < x
  · have := strict_pow hy h j
    grind
  · grind

omit [LE F] [LT F] [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
private theorem one_power (k : Nat) : (1 : F)^k = 1 := by
  induction k with
  | zero => rw [Semiring.pow_zero]
  | succ k ih => rw [Semiring.pow_succ, ih]; grind

private theorem scale_lt {x y c : F} (hc : 0 < c) :
    x * c < y * c ↔ x < y := by
  refine ⟨fun hp => ?_, fun h => OrderedRing.mul_lt_mul_of_pos_right h hc⟩
  by_cases h : y < x
  · have := OrderedRing.mul_lt_mul_of_pos_right h hc
    grind
  · by_cases e : x = y <;> grind

private theorem scale_eq {x y c : F} (hc : 0 < c) :
    x * c = y * c ↔ x = y := by
  have := scale_lt (x := x) (y := y) hc
  have := scale_lt (x := y) (y := x) hc
  grind

private theorem divide {x c : F} (hc : 0 < c) : x / c * c = x := by
  rw [Field.div_eq_mul_inv]
  have := Field.mul_inv_cancel (show c ≠ 0 by grind)
  grind

/-- ω is survival. M is the social gross return. cutoff may be negative. -/
structure Base (F : Type u) where
  β : F
  ω : F
  α : F
  A : F
  ξ : F
  M : F
  cutoff : F

def Base.Valid (b : Base F) : Prop :=
  0 < b.β ∧ b.β < 1 ∧ 0 ≤ b.ω ∧ b.ω ≤ 1 ∧ 0 < b.α ∧ b.α < 1 ∧
  0 < b.A ∧ 0 < b.ξ ∧ b.M = b.ω + b.A * b.ξ ∧
  (1 - b.cutoff) * (1 - b.β * b.ω) = b.β * (b.α * b.A * b.ξ)

/-- r uses the replacement price. In the idle regime the traded price may be lower. -/
def Base.Policy (b : Base F) (τ r : F) : Prop :=
  0 ≤ τ ∧ τ < 1 ∧ (r - b.ω) * (1 - τ) = b.α * b.A * b.ξ

/-- Balanced growth, nonnegative research, free entry and the household Euler equation.
We test positive consumption and discounting separately from these conditions. -/
structure Tail (b : Base F) (τ : F) (m n : Nat) (g z p : F) : Prop where
  growth : 0 < g
  power : 0 < z
  rational : z^n = g^m
  investment : b.ω ≤ g
  price : 0 < p
  cap : b.ξ * p ≤ 1 - τ
  entry : (g - b.ω) * (1 - τ - b.ξ * p) = 0
  euler : p * z = b.β * (b.α * b.A + b.ω * p)

/-- C/K = (M-g)/ξ and the transversality ratio is βg/z. -/
def Viable (b : Base F) (τ : F) (m n : Nat) : Prop :=
  ∃ g z p, Tail b τ m n g z p ∧ g < b.M ∧ b.β * g < z

variable {b : Base F} {τ r g z p : F} {m n : Nat}

theorem returns (hb : b.Valid) (hr : b.Policy τ r) :
    b.ω < b.M ∧ b.ω < r ∧ 0 < 1 - b.β * b.ω ∧ 0 < b.β * r := by
  obtain ⟨hβ, _, _, _, hα, _, hA, hξ, _, _⟩ := hb
  obtain ⟨_, _, _⟩ := hr
  have := OrderedRing.mul_pos hA hξ
  have := OrderedRing.mul_pos (OrderedRing.mul_pos hα hA) hξ
  have := OrderedRing.mul_le_mul_of_nonneg_left (show b.ω ≤ 1 by grind) (show 0 ≤ b.β by grind)
  have := scale_lt (x := 0) (y := r - b.ω) (show 0 < 1 - τ by grind)
  have g : b.ω < r := by grind
  have := OrderedRing.mul_pos hβ (show 0 < r by grind)
  grind

/-- The exact net growth threshold, including the unit-return equality. -/
theorem threshold (hb : b.Valid) (hr : b.Policy τ r) :
    (1 < b.β * r ↔ b.cutoff < τ) ∧ (b.β * r = 1 ↔ τ = b.cutoff) := by
  have denom := (returns hb hr).2.2.1
  have h := congrArg (fun v => b.β * v) hr.2.2
  have net : 0 < 1 - τ := by have := hr.2.1; grind
  have ⟨_, _, _, _, _, _, _, _, _, hcut⟩ := hb
  have := scale_lt (x := 1) (y := b.β * r) net
  have := scale_lt (x := b.cutoff) (y := τ) denom
  have := scale_eq (x := b.β * r) (y := 1) net
  have := scale_eq (x := τ) (y := b.cutoff) denom
  grind

/-- Exact correction is unique for equalizing replacement and social returns. -/
theorem correction (hb : b.Valid) (hr : b.Policy τ r) :
    (r = b.M ↔ τ = 1 - b.α) ∧ (b.M < r ↔ 1 - b.α < τ) := by
  obtain ⟨_, _, _, _, _, _, hA, hξ, hm, _⟩ := hb
  obtain ⟨_, _, _⟩ := hr
  have h := congrArg (fun v => v * (1 - τ)) hm
  have a := OrderedRing.mul_pos hA hξ
  have net : 0 < 1 - τ := by grind
  have := scale_lt (x := b.M) (y := r) net
  have := scale_eq (x := r) (y := b.M) net
  have := scale_lt (x := 1 - b.α) (y := τ) a
  have := scale_eq (x := τ) (y := 1 - b.α) a
  grind

/-- Complementarity in growth and discounted return, with the price eliminated. -/
structure Reduced (b : Base F) (r : F) (m n : Nat) (g z : F) : Prop where
  growth : 0 < g
  power : 0 < z
  rational : z^n = g^m
  floor : b.ω ≤ g
  lower : b.β * r ≤ z
  branch : g = b.ω ∨ z = b.β * r

private theorem price_balance (hr : b.Policy τ r)
    (he : p * z = b.β * (b.α * b.A + b.ω * p)) :
    (z - b.β * r) * (b.ξ * p) = (1 - τ - b.ξ * p) * (b.β * (r - b.ω)) := by
  have := congrArg (fun v => v * b.ξ) he
  have := congrArg (fun v => v * b.β) hr.2.2
  grind

theorem reduce_tail (hb : b.Valid) (hr : b.Policy τ r) (t : Tail b τ m n g z p) :
    Reduced b r m n g z := by
  have balance := price_balance hr t.euler
  have k := OrderedRing.mul_pos hb.1 (show 0 < r - b.ω by have := returns hb hr; grind)
  have ⟨_, _, _, _, _, _, _, hξ, _, _⟩ := hb
  have d := OrderedRing.mul_pos hξ t.price
  have := OrderedRing.mul_nonneg (show 0 ≤ 1 - τ - b.ξ * p by have := t.cap; grind)
    (show 0 ≤ b.β * (r - b.ω) by grind)
  have := scale_lt (x := z - b.β * r) (y := 0) d
  refine ⟨t.growth, t.power, t.rational, t.investment, by grind, ?_⟩
  by_cases h : g = b.ω
  · exact .inl h
  · have := scale_eq (x := 1 - τ - b.ξ * p) (y := 0)
      (show 0 < g - b.ω by have := t.investment; grind)
    have := t.entry
    have hs : 1 - τ - b.ξ * p = 0 := by grind
    rw [hs] at balance
    have := scale_eq (x := z - b.β * r) (y := 0) d
    grind

theorem recover_price (hb : b.Valid) (hr : b.Policy τ r) (h : Reduced b r m n g z) :
    Tail b τ m n g z (b.β * (b.α * b.A) / (z - b.β * b.ω)) := by
  let u := b.β * (b.α * b.A) / (z - b.β * b.ω)
  have k := OrderedRing.mul_pos hb.1 (show 0 < r - b.ω by have := returns hb hr; grind)
  have d : 0 < z - b.β * b.ω := by have := h.lower; grind
  have e : u * (z - b.β * b.ω) = b.β * (b.α * b.A) := divide d
  have ⟨_, _, _, _, hα, _, hA, hξ, _, _⟩ := hb
  have pay := OrderedRing.mul_pos hb.1 (OrderedRing.mul_pos hα hA)
  have pos : 0 < u := by have := scale_lt (x := 0) (y := u) d; grind
  have euler : u * z = b.β * (b.α * b.A + b.ω * u) := by grind
  have balance := price_balance hr euler
  have := OrderedRing.mul_pos hξ pos
  have := OrderedRing.mul_nonneg (show 0 ≤ z - b.β * r by have := h.lower; grind)
    (show 0 ≤ b.ξ * u by grind)
  have := scale_lt (x := 1 - τ - b.ξ * u) (y := 0) k
  refine ⟨h.growth, h.power, h.rational, h.floor, pos, ?_, ?_, euler⟩
  · change b.ξ * u ≤ 1 - τ
    grind
  · change (g - b.ω) * (1 - τ - b.ξ * u) = 0
    rcases h.branch with h0|h1
    · rw [h0]; grind
    · rw [h1] at balance
      have := scale_eq (x := 1 - τ - b.ξ * u) (y := 0) k
      have hs : 1 - τ - b.ξ * u = 0 := by grind
      rw [hs]; grind

private theorem higher {x : F} (hb : b.Valid) (hr : b.Policy τ r)
    (hm : 0 < m) (hn : 0 < n) (h : Reduced b r m n g z) (hx : b.ω ≤ x) :
    x < g ↔ x^m < (b.β * r)^n := by
  have hω := hb.2.2.1
  have hd := (returns hb hr).2.2.2
  have hpow := power_lt hm (show 0 ≤ x by grind) (show 0 ≤ g by have := h.growth; grind)
  have bound : (b.β * r)^n ≤ g^m := by
    rw [← h.rational, ← Std.not_lt, power_lt hn (show 0 ≤ z by have := h.power; grind)
      (show 0 ≤ b.β * r by grind)]
    exact Std.not_lt.mpr h.lower
  constructor
  · intro hxg
    have hz : z = b.β * r := by have := h.branch; grind
    rw [← hz, h.rational]
    exact hpow.mpr hxg
  · exact fun hxg => hpow.mp (Std.lt_of_lt_of_le hxg bound)

private theorem lower {x : F} (hb : b.Valid) (hr : b.Policy τ r)
    (hm : 0 < m) (hn : 0 < n) (h : Reduced b r m n g z) (hx : b.ω < x) :
    g < x ↔ (b.β * r)^n < x^m := by
  have hω := hb.2.2.1
  have hd := (returns hb hr).2.2.2
  have hpow := power_lt hm (show 0 ≤ g by have := h.growth; grind) (show 0 ≤ x by grind)
  have bound : (b.β * r)^n ≤ g^m := by
    rw [← h.rational, ← Std.not_lt, power_lt hn (show 0 ≤ z by have := h.power; grind)
      (show 0 ≤ b.β * r by grind)]
    exact Std.not_lt.mpr h.lower
  constructor
  · exact fun hgx => Std.lt_of_le_of_lt bound (hpow.mpr hgx)
  · intro hgx
    rcases h.branch with h0|h1
    · rw [h0]; exact hx
    · rw [← h1, h.rational] at hgx
      exact hpow.mp hgx

/-- Research, positive net growth, consumption and discounting. At equality
the strict condition fails, including when survival is zero or one. -/
theorem classify (hb : b.Valid) (hr : b.Policy τ r) (hm : 0 < m) (hn : 0 < n)
    (t : Tail b τ m n g z p) :
    (b.ω < g ↔ b.ω^m < (b.β * r)^n) ∧
    (1 < g ↔ b.cutoff < τ) ∧
    (g < b.M ↔ (b.β * r)^n < b.M^m) ∧
    (b.β * g < z ↔ (b.β * r)^n < r^m) := by
  have h := reduce_tail hb hr t
  obtain ⟨hM, hi, _, hp⟩ := returns hb hr
  refine ⟨higher hb hr hm hn h (by grind), ?_, lower hb hr hm hn h hM, ?_⟩
  · rw [higher hb hr hm hn h hb.2.2.2.1, ← (threshold hb hr).1, one_power m]
    have := power_lt hn (show (0 : F) ≤ 1 by grind) (show 0 ≤ b.β * r by grind)
    rw [one_power] at this
    exact this
  · rw [← lower hb hr hm hn h hi]
    have h1 := OrderedRing.mul_lt_mul_of_pos_left hi hb.1
    have h2 := scale_lt (x := g) (y := r) hb.1
    have := h.lower
    rcases h.branch with h0|h3
    · rw [h0]; grind
    · rw [h3]; grind

/-- With full survival a low return may leave growth exactly at one. -/
theorem growth_boundary (hb : b.Valid) (hr : b.Policy τ r) (hm : 0 < m) (hn : 0 < n)
    (t : Tail b τ m n g z p) :
    (g < 1 ↔ b.ω < 1 ∧ τ < b.cutoff) ∧
    (g = 1 ↔ τ = b.cutoff ∨ (b.ω = 1 ∧ τ ≤ b.cutoff)) := by
  have upper := (classify hb hr hm hn t).2.1
  have lo := t.investment
  have bound := hb.2.2.2.1
  have hcut := threshold hb hr
  by_cases h : b.ω < 1
  · have hl := lower hb hr hm hn (reduce_tail hb hr t) h
    have hp := (returns hb hr).2.2.2
    have hd := power_lt hn (show 0 ≤ b.β * r by grind) (show (0 : F) ≤ 1 by grind)
    rw [one_power] at hl hd
    grind
  · grind

/-- The sole analytic hypothesis used for existence. The ordered field itself
need not supply logarithms, exponentials or arbitrary real powers. -/
def Roots (F : Type u) [Field F] [LT F] : Prop :=
  ∀ (k : Nat) (x : F), 0 < k → 0 < x → ∃ y : F, 0 < y ∧ y^k = x

theorem exists_tail (hb : b.Valid) (hr : b.Policy τ r) (hm : 0 < m) (hn : 0 < n)
    (roots : Roots F) : ∃ g z p, Tail b τ m n g z p := by
  have hp := (returns hb hr).2.2.2
  obtain ⟨g, hg, eq⟩ := roots m _ hm (pos_pow hp n)
  by_cases h : b.ω < g
  · have hred : Reduced b r m n g (b.β * r) :=
      ⟨hg, hp, eq.symm, by grind, by grind, .inr rfl⟩
    exact ⟨_, _, _, recover_price hb hr hred⟩
  · have hw : 0 < b.ω := by grind
    obtain ⟨z, hz, hzpow⟩ := roots n _ hn (pos_pow hw m)
    have hlo : b.β * r ≤ z := by
      rw [← Std.not_lt, ← power_lt hn (show 0 ≤ z by grind) (show 0 ≤ b.β * r by grind),
        hzpow, ← eq, power_lt hm (show 0 ≤ b.ω by grind) (show 0 ≤ g by grind)]
      exact h
    have hred : Reduced b r m n b.ω z := ⟨hw, hz, hzpow, by grind, hlo, .inl rfl⟩
    exact ⟨_, _, _, recover_price hb hr hred⟩

/-- Uniqueness refers to a constant-policy balanced tail only. -/
theorem unique_tail {g' z' p' : F} (hb : b.Valid) (hr : b.Policy τ r)
    (hm : 0 < m) (hn : 0 < n) (t : Tail b τ m n g z p) (t' : Tail b τ m n g' z' p') :
    g = g' ∧ z = z' ∧ p = p' := by
  have h := reduce_tail hb hr t
  have h' := reduce_tail hb hr t'
  have same : g = g' := by
    have := higher hb hr hm hn h t.investment
    have := higher hb hr hm hn h' t.investment
    have := higher hb hr hm hn h t'.investment
    have := higher hb hr hm hn h' t'.investment
    grind
  subst g'
  have price : z = z' := by
    have e : z^n = z'^n := t.rational.trans t'.rational.symm
    have hp : 0 ≤ z := by have := t.power; grind
    have hp' : 0 ≤ z' := by have := t'.power; grind
    have := power_lt hn hp hp'
    have := power_lt hn hp' hp
    grind
  subst z'
  have k := OrderedRing.mul_pos hb.1 (show 0 < r - b.ω by have := returns hb hr; grind)
  have d : 0 < z - b.β * b.ω := by have := h.lower; grind
  refine ⟨rfl, rfl, (scale_eq d).mp ?_⟩
  have := t.euler
  have := t'.euler
  grind

theorem necessary (hb : b.Valid) (hr : b.Policy τ r) (hm : 0 < m) (hn : 0 < n)
    (h : Viable b τ m n) : (b.β * r)^n < b.M^m ∧ (b.β * r)^n < r^m := by
  obtain ⟨_, _, _, t, good, finite⟩ := h
  obtain ⟨consumption, ratio⟩ := (classify hb hr hm hn t).2.2
  exact ⟨consumption.mp good, ratio.mp finite⟩

theorem viable_iff (hb : b.Valid) (hr : b.Policy τ r) (hm : 0 < m) (hn : 0 < n)
    (roots : Roots F) :
    Viable b τ m n ↔ (b.β * r)^n < b.M^m ∧ (b.β * r)^n < r^m := by
  refine ⟨necessary hb hr hm hn, fun h => ?_⟩
  obtain ⟨g, z, p, t⟩ := exists_tail hb hr hm hn roots
  obtain ⟨consumption, ratio⟩ := (classify hb hr hm hn t).2.2
  exact ⟨g, z, p, t, consumption.mpr h.1, ratio.mpr h.2⟩

/-- A high return alone is insufficient for viable positive net growth. -/
theorem positive_growth_iff (hb : b.Valid) (hr : b.Policy τ r) (hm : 0 < m) (hn : 0 < n)
    (roots : Roots F) :
    (∃ g z p, Tail b τ m n g z p ∧ g < b.M ∧ b.β * g < z ∧ 1 < g) ↔
    b.cutoff < τ ∧ (b.β * r)^n < b.M^m ∧ (b.β * r)^n < r^m := by
  rw [← viable_iff hb hr hm hn roots]
  constructor
  · rintro ⟨g,z,p,t,c,d,grow⟩
    exact ⟨(classify hb hr hm hn t).2.1.mp grow, g,z,p,t,c,d⟩
  · rintro ⟨grow,g,z,p,t,c,d⟩
    exact ⟨g,z,p,t,c,d,(classify hb hr hm hn t).2.1.mpr grow⟩

/-- Planner shadow price s = p/α works on either side of the entry boundary. -/
theorem planner (hb : b.Valid) (t : Tail b (1 - b.α) m n g z p) :
    0 < p / b.α ∧ b.ξ * (p / b.α) ≤ 1 ∧
    (g - b.ω) * (1 - b.ξ * (p / b.α)) = 0 ∧
    (p / b.α) * z = b.β * (b.A + b.ω * (p / b.α)) := by
  have ⟨_, _, _, _, ha, _, _, _, _, _⟩ := hb
  have e : p / b.α * b.α = p := divide ha
  have := t.price
  have := t.cap
  have := t.entry
  have := t.euler
  have := scale_lt (x := 0) (y := p / b.α) ha
  have := scale_lt (x := 1) (y := b.ξ * (p / b.α)) ha
  have entry := scale_eq (x := (g - b.ω) * (1 - b.ξ * (p / b.α))) (y := 0) ha
  have euler := scale_eq (x := p / b.α * z) (y := b.β * (b.A + b.ω * (p / b.α))) ha
  have := congrArg (fun v => b.ξ * v) e
  have := congrArg (fun v => (g - b.ω) * b.ξ * v) e
  have := congrArg (fun v => (z - b.β * b.ω) * v) e
  grind

/-- For two steady policies, a higher subsidy raises growth strictly just
when there is positive research under the higher subsidy. -/
theorem higher_rate {τ' r' g' z' p' : F} (hb : b.Valid) (hr : b.Policy τ r)
    (hr' : b.Policy τ' r') (hm : 0 < m) (hn : 0 < n)
    (t : Tail b τ m n g z p) (t' : Tail b τ' m n g' z' p') (hτ : τ < τ') :
    g ≤ g' ∧ (g < g' ↔ b.ω < g') := by
  have hi := (returns hb hr).2.1
  have hret : r < r' := by
    have := OrderedRing.mul_lt_mul_of_pos_left (show 1 - τ' < 1 - τ by grind)
      (show 0 < r - b.ω by grind)
    have := scale_lt (x := r) (y := r') (show 0 < 1 - τ' by have := hr'.2.1; grind)
    have := hr.2.2
    have := hr'.2.2
    grind
  have h := reduce_tail hb hr t
  have h' := reduce_tail hb hr' t'
  have hpow : (b.β * r)^n < (b.β * r')^n := by
    rw [power_lt hn (show 0 ≤ b.β * r by have := returns hb hr; grind)
      (show 0 ≤ b.β * r' by have := returns hb hr'; grind)]
    exact OrderedRing.mul_lt_mul_of_pos_left hret hb.1
  have lo := t.investment
  have lo' := t'.investment
  rcases h.branch with h0|h1
  · rw [h0]; grind
  · have eq : g^m = (b.β * r)^n := by rw [← h.rational, h1]
    have inc : g < g' := (higher hb hr' hm hn h' lo).mpr (eq.symm ▸ hpow)
    grind

/-- The exact inequalities in the units of the model's tail diagnostics. -/
theorem ratios (hb : b.Valid) (t : Tail b τ m n g z p) :
    (0 < (g - b.ω) / b.ξ ↔ b.ω < g) ∧
    (0 < (b.M - g) / b.ξ ↔ g < b.M) ∧
    (b.β * g / z < 1 ↔ b.β * g < z) := by
  have ⟨_, _, _, _, _, _, _, hξ, _, _⟩ := hb
  rw [← scale_lt (x := 0) (y := (g - b.ω) / b.ξ) hξ, divide hξ,
    ← scale_lt (x := 0) (y := (b.M - g) / b.ξ) hξ, divide hξ,
    ← scale_lt (x := b.β * g / z) (y := 1) t.power, divide t.power]
  grind

/-- Avoid specializing growth and price to rationals even for rational inputs. -/
structure Embed (F : Type u) [Field F] [LE F] [LT F] where
  val : Rat → F
  lt : ∀ x y, val x < val y ↔ x < y
  le : ∀ x y, val x ≤ val y ↔ x ≤ y
  zero : val 0 = 0
  one : val 1 = 1
  add : ∀ x y, val (x + y) = val x + val y
  sub : ∀ x y, val (x - y) = val x - val y
  mul : ∀ x y, val (x * y) = val x * val y

def Embed.lift (i : Embed F) (a : Base Rat) : Base F :=
  ⟨i.val a.β, i.val a.ω, i.val a.α, i.val a.A, i.val a.ξ, i.val a.M, i.val a.cutoff⟩

omit [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
private theorem Embed.pow (i : Embed F) (x : Rat) (k : Nat) :
    i.val (x^k) = (i.val x)^k := by
  induction k with
  | zero => rw [Rat.pow_zero, Semiring.pow_zero, i.one]
  | succ k ih => rw [Rat.pow_succ, Semiring.pow_succ (i.val x), i.mul, ih]

omit [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
theorem Embed.valid (i : Embed F) {a : Base Rat} (h : a.Valid) : (i.lift a).Valid := by
  unfold Base.Valid at *
  simp only [Embed.lift, ← i.zero, ← i.one, ← i.add, ← i.sub, ← i.mul, i.lt, i.le]
  obtain ⟨h1,h2,h3,h4,h5,h6,h7,h8,h9,h10⟩ := h
  exact ⟨h1,h2,h3,h4,h5,h6,h7,h8,congrArg i.val h9,congrArg i.val h10⟩

omit [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
theorem Embed.policy (i : Embed F) {a : Base Rat} {s R : Rat} (h : a.Policy s R) :
    (i.lift a).Policy (i.val s) (i.val R) := by
  unfold Base.Policy at *
  simp only [Embed.lift, ← i.zero, ← i.one, ← i.sub, ← i.mul, i.lt, i.le]
  exact ⟨h.1,h.2.1,congrArg i.val h.2.2⟩

structure Flags where
  active : Bool
  growing : Bool
  consumption : Bool
  discount : Bool
  deriving DecidableEq

def Flags.viable (f : Flags) : Bool := f.consumption && f.discount

def tests (a : Base Rat) (R : Rat) (m n : Nat) : Flags :=
  ⟨decide (a.ω^m < (a.β * R)^n), decide (1 < a.β * R),
   decide ((a.β * R)^n < a.M^m), decide ((a.β * R)^n < R^m)⟩

/-- A failed strict comparison rules out an admissible balanced path even
without root assumptions. A positive result assumes the required roots. -/
def Certified (b : Base F) (τ : F) (m n : Nat) (f : Flags) : Prop :=
  (∀ g z p, Tail b τ m n g z p →
    (b.ω < g ↔ f.active = true) ∧
    (1 < g ↔ f.growing = true) ∧
    (g < b.M ↔ f.consumption = true) ∧
    (b.β * g < z ↔ f.discount = true)) ∧
  (f.viable = false → ¬Viable b τ m n) ∧
  (Roots F → (Viable b τ m n ↔ f.viable = true)) ∧
  (Roots F → ((∃ g z p, Tail b τ m n g z p ∧ g < b.M ∧ b.β * g < z ∧ 1 < g) ↔
    (f.viable && f.growing) = true))

theorem certify (i : Embed F) {a : Base Rat} {s R : Rat} {f : Flags}
    (ha : a.Valid) (hs : a.Policy s R) (hm : 0 < m) (hn : 0 < n)
    (ok : tests a R m n = f) : Certified (i.lift a) (i.val s) m n f := by
  have hb := i.valid ha
  have hr := i.policy hs
  have check : ∀ g z p, Tail (i.lift a) (i.val s) m n g z p →
      ((i.lift a).ω < g ↔ f.active = true) ∧
      (1 < g ↔ f.growing = true) ∧
      (g < (i.lift a).M ↔ f.consumption = true) ∧
      ((i.lift a).β * g < z ↔ f.discount = true) := by
    intro g z p t
    rw [← ok]
    simp only [tests, decide_eq_true_eq]
    have result := classify hb hr hm hn t
    rw [← (threshold hb hr).1] at result
    simp only [Embed.lift, ← i.mul, ← i.pow, ← i.one, i.lt] at *
    exact result
  have good : f.viable = true ↔
      ((i.lift a).β * i.val R)^n < (i.lift a).M^m ∧
      ((i.lift a).β * i.val R)^n < (i.val R)^m := by
    rw [← ok]
    simp only [tests, Flags.viable, Bool.and_eq_true, decide_eq_true_eq, Embed.lift,
      ← i.mul, ← i.pow, i.lt]
  have iff_ok := fun roots => (viable_iff hb hr hm hn roots).trans good.symm
  refine ⟨check, ?_, iff_ok, ?_⟩
  · intro failed h
    have := good.mpr (necessary hb hr hm hn h)
    grind
  · intro roots
    rw [Bool.and_eq_true, ← iff_ok roots]
    constructor
    · rintro ⟨g,z,p,t,c,d,gr⟩
      exact ⟨⟨g,z,p,t,c,d⟩,(check g z p t).2.1.mp gr⟩
    · rintro ⟨⟨g,z,p,t,c,d⟩,gr⟩
      exact ⟨g,z,p,t,c,d,(check g z p t).2.1.mpr gr⟩

inductive Timing where
  | permanent | temporary | announced | announcedTemporary
  deriving DecidableEq

structure Plan where
  rate : Rat
  delay : Nat
  duration : Nat
  timing : Timing

def Plan.first (a : Plan) : Nat :=
  match a.timing with
  | .announced | .announcedTemporary => a.delay
  | _ => 0

def Plan.finite (a : Plan) : Bool :=
  match a.timing with
  | .temporary | .announcedTemporary => true
  | _ => false

def Plan.rateAt (a : Plan) (t : Nat) : Rat :=
  if a.first ≤ t ∧ (a.finite = false ∨ t < a.first + a.duration) then a.rate else 0

def Plan.start (a : Plan) : Nat :=
  if a.rate = 0 then 0 else a.first + (if a.finite then a.duration else 0)

def Plan.tailRate (a : Plan) : Rat := if a.finite then 0 else a.rate

/-- A finite subsidy is absent from every date of the tail. -/
theorem Plan.steady (a : Plan) (t : Nat) (ht : a.start ≤ t) : a.rateAt t = a.tailRate := by
  unfold Plan.start at ht
  unfold Plan.rateAt Plan.tailRate
  cases hf : a.finite <;> simp only [hf] at ht <;> split <;> grind

end EconSpec.KnowledgeGrowth

#print axioms EconSpec.KnowledgeGrowth.returns
#print axioms EconSpec.KnowledgeGrowth.threshold
#print axioms EconSpec.KnowledgeGrowth.correction
#print axioms EconSpec.KnowledgeGrowth.reduce_tail
#print axioms EconSpec.KnowledgeGrowth.recover_price
#print axioms EconSpec.KnowledgeGrowth.classify
#print axioms EconSpec.KnowledgeGrowth.growth_boundary
#print axioms EconSpec.KnowledgeGrowth.exists_tail
#print axioms EconSpec.KnowledgeGrowth.unique_tail
#print axioms EconSpec.KnowledgeGrowth.necessary
#print axioms EconSpec.KnowledgeGrowth.viable_iff
#print axioms EconSpec.KnowledgeGrowth.positive_growth_iff
#print axioms EconSpec.KnowledgeGrowth.planner
#print axioms EconSpec.KnowledgeGrowth.higher_rate
#print axioms EconSpec.KnowledgeGrowth.ratios
#print axioms EconSpec.KnowledgeGrowth.Embed.valid
#print axioms EconSpec.KnowledgeGrowth.Embed.policy
#print axioms EconSpec.KnowledgeGrowth.certify
#print axioms EconSpec.KnowledgeGrowth.Plan.steady
