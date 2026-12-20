import Std

/-!
# Pay-as-you-go pensions in an overlapping-generations economy

The initial retirees own the same stock under both permanent tax rates.
New cohorts may face different future prices. The utility comparison at
β = 1 uses products of positive consumptions, without evaluating logarithms.
-/

namespace EconSpec.Pension
open Lean.Grind

variable {F : Type u} [Field F] [LE F] [LT F] [Std.IsLinearOrder F]
  [Std.LawfulOrderLT F] [OrderedRing F]

private theorem cancel_pos {x y c : F} (hc : 0 < c) :
    x * c < y * c ↔ x < y := by
  refine ⟨fun h => ?_, fun h => OrderedRing.mul_lt_mul_of_pos_right h hc⟩
  by_cases h' : y < x
  · have := OrderedRing.mul_lt_mul_of_pos_right h' hc
    grind
  · by_cases h' : x = y <;> grind

private theorem cancel_eq {x y c : F} (hc : 0 < c) :
    x * c = y * c ↔ x = y := by
  have := cancel_pos (x := x) (y := y) hc
  have := cancel_pos (x := y) (y := x) hc
  grind

private theorem divide {x c : F} (hc : 0 < c) : x / c * c = x := by
  rw [Field.div_eq_mul_inv]
  have := Field.mul_inv_cancel (show c ≠ 0 by grind)
  grind

structure Inputs (F : Type u) where
  A : F
  α : F
  β : F
  ω : F
  G : F
  k : F
  base : F
  reform : F

def Inputs.Valid (m : Inputs F) : Prop :=
  0 < m.A ∧ 0 < m.α ∧ m.α < 1 ∧ 0 < m.β ∧ 0 ≤ m.ω ∧ m.ω ≤ 1 ∧
  0 < m.G ∧ 0 < m.k ∧ 0 ≤ m.base ∧ m.base < 1 ∧ 0 ≤ m.reform ∧ m.reform < 1

/-- Output per worker y is common at the reform date. Rental income equals αy. -/
def old (m : Inputs F) (τ y : F) : F :=
  m.G * (m.ω * m.k + m.α * y) + m.G * (τ * ((1 - m.α) * y))

omit [LE F] [LT F] [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
/-- The ratio of workers to retirees converts payroll contributions into pensions. -/
theorem payg (workers retirees G τ w : F) (pop : G * retirees = workers) :
    workers * (τ * w) = retirees * (G * (τ * w)) := by
  rw [← pop]
  grind

omit [LE F] [LT F] [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
theorem old_change (m : Inputs F) (y : F) :
    old m m.reform y - old m m.base y =
      (m.reform - m.base) * (m.G * ((1 - m.α) * y)) := by
  unfold old
  grind

theorem old_sign {m : Inputs F} (hm : m.Valid) {y : F} (hy : 0 < y) :
    0 < old m m.base y ∧
    (old m m.base y < old m m.reform y ↔ m.base < m.reform) ∧
    (old m m.base y = old m m.reform y ↔ m.base = m.reform) ∧
    (old m m.reform y < old m m.base y ↔ m.reform < m.base) := by
  obtain ⟨_, ha, _, _, ho, _, hg, hk, hb, _, _, _⟩ := hm
  have hw := OrderedRing.mul_pos (show 0 < 1 - m.α by grind) hy
  have hg' := OrderedRing.mul_pos hg hw
  have inc := OrderedRing.mul_pos ha hy
  have kept := OrderedRing.mul_nonneg ho (show 0 ≤ m.k by grind)
  have capital := OrderedRing.mul_pos hg (show 0 < m.ω*m.k + m.α*y by grind)
  have benefit := OrderedRing.mul_nonneg hb (show 0 ≤ m.G*((1-m.α)*y) by grind)
  have := cancel_pos (x := m.base) (y := m.reform) hg'
  have := cancel_pos (x := m.reform) (y := m.base) hg'
  have := cancel_eq (x := m.base) (y := m.reform) hg'
  unfold old
  grind

theorem old_equivalent {m : Inputs F} (hm : m.Valid) {y e : F} (hy : 0 < y)
    (ce : (1 + e) * old m m.base y = old m m.reform y) :
    (0 < e ↔ m.base < m.reform) ∧ (e = 0 ↔ m.base = m.reform) ∧
    (e < 0 ↔ m.reform < m.base) := by
  obtain ⟨h, _, _, _⟩ := old_sign hm hy
  have := cancel_pos (x := 1) (y := 1+e) h
  have := cancel_pos (x := 1+e) (y := 1) h
  have := cancel_eq (x := 1+e) (y := 1) h
  grind

/-- y is young consumption. d is the same cohort's retirement consumption
at the next date, purchased at gross return R, with next benefit b. -/
structure Choice (β τ w R b s y d : F) : Prop where
  gross : 0 < R
  young : 0 < y
  retired : 0 < d
  income : y + s = (1 - τ) * w
  pension : d = s * R + b
  euler : d = β * R * y

def wealth (τ w R b : F) : F := (1 - τ) * w + b / R

variable {β τ w R b s y d : F}

theorem lifetime_budget (h : Choice β τ w R b s y d) : y + d / R = wealth τ w R b := by
  have hb := divide (x := b) h.gross
  have hd := divide (x := d) h.gross
  have := congrArg (fun z => z * R) h.income
  have := h.pension
  apply (cancel_eq h.gross).mp
  unfold wealth
  grind

theorem consumption (h : Choice β τ w R b s y d) :
    (1 + β) * y = wealth τ w R b ∧ (1 + β) * d = β * R * wealth τ w R b := by
  have eu := h.euler
  have hd := divide (x := d) h.gross
  have hd' : d / R = β * y := (cancel_eq h.gross).mp (by grind)
  have budget := lifetime_budget h
  rw [hd'] at budget
  have := congrArg (fun z => β * R * z) budget
  grind

/-- At equal utility weights the stationary bundle strictly maximizes the
product among bundles exhausting the same present-value budget. -/
theorem product_optimum (h : Choice 1 τ w R b s y d) (x z : F)
    (hx : x + z / R = wealth τ w R b) :
    x * z ≤ y * d ∧ (x * z = y * d ↔ x = y ∧ z = d) := by
  have hr := h.gross
  have := h.euler
  have := congrArg (fun u => u * R) (hx.trans (lifetime_budget h).symm)
  have := divide (x := z) hr
  have := divide (x := d) hr
  have eq : z = d + (y-x) * R := by grind
  have gap : y*d - x*z = (y-x) * (y-x) * R := by rw [eq]; grind
  by_cases hxy : x = y
  · grind
  · have square : 0 < (y-x)*(y-x) := by
      by_cases hlt : x < y
      · have pos : 0 < y-x := by grind
        exact OrderedRing.mul_pos pos pos
      · have pos : 0 < x-y := by grind
        have := OrderedRing.mul_pos pos pos
        grind
    have := OrderedRing.mul_pos square hr
    grind

theorem price_index (h : Choice 1 τ w R b s y d) :
    4 * (y * d) = R * (wealth τ w R b * wealth τ w R b) := by
  have c := (consumption h).1
  rw [← c, h.euler]
  grind

/-- e is a relative change, so its gross factor is strictly positive. -/
theorem equivalent_sign {u v e : F} (hu : 0 < u) (he : 0 < 1 + e)
    (eq : (1+e) * (1+e) * u = v) :
    (0 < e ↔ u < v) ∧ (e = 0 ↔ u = v) ∧ (e < 0 ↔ v < u) := by
  have := cancel_pos (x := 1) (y := (1+e)*(1+e)) hu
  have := cancel_pos (x := (1+e)*(1+e)) (y := 1) hu
  have := cancel_eq (x := 1) (y := (1+e)*(1+e)) hu
  have := cancel_pos (x := 0) (y := e) (show 0 < 2+e by grind)
  have := cancel_pos (x := e) (y := 0) (show 0 < 2+e by grind)
  have := cancel_eq (x := e) (y := 0) (show 0 < 2+e by grind)
  grind

theorem cohort_sign {τ' w' R' b' s' y' d' e : F}
    (h : Choice 1 τ w R b s y d) (h' : Choice 1 τ' w' R' b' s' y' d')
    (he : 0 < 1 + e) (eq : (1+e) * (1+e) * (y*d) = y'*d') :
    (0 < e ↔ R * (wealth τ w R b * wealth τ w R b) <
      R' * (wealth τ' w' R' b' * wealth τ' w' R' b')) := by
  rw [← price_index h, ← price_index h']
  have := (equivalent_sign (OrderedRing.mul_pos h.young h.retired) he eq).1
  grind

/-! Rational enclosures for the impact cohort. With α = p/q we write
the inherited stock as u^q and the next stock as z^q. Then the wage
is (1-α) A u^p and next-period gross return is ω + α A / z^(q-p). -/

private theorem positive_power {x : F} (hx : 0 < x) (n : Nat) : 0 < x^n := by
  induction n with
  | zero => rw [Semiring.pow_zero]; grind
  | succ n ih => rw [Semiring.pow_succ]; exact OrderedRing.mul_pos ih hx

private theorem weak_power {x y : F} (hx : 0 < x) (h : x ≤ y) (n : Nat) : x^n ≤ y^n := by
  induction n with
  | zero => simp only [Semiring.pow_zero]; grind
  | succ n ih =>
    rw [Semiring.pow_succ, Semiring.pow_succ]
    have := OrderedRing.mul_le_mul_of_nonneg_right ih (show 0 ≤ x by grind)
    have := OrderedRing.mul_le_mul_of_nonneg_left h
      (Std.le_of_lt (positive_power (show 0 < y by grind) n))
    grind

private theorem div_le {x y a b : F} (hx : 0 ≤ x) (h : x ≤ y)
    (hb : 0 < b) (ha : b ≤ a) : x/a ≤ y/b := by
  have ha' : 0 < a := by grind
  have num : 0 ≤ y := by grind
  have pos : 0 ≤ y/b := by
    have := divide (x := y) hb
    have := cancel_pos (x := y/b) (y := 0) hb
    grind
  have := OrderedRing.mul_le_mul_of_nonneg_left ha pos
  have := divide (x := y) hb
  have := divide (x := x) ha'
  have := cancel_pos (x := y/b) (y := x/a) ha'
  grind

namespace Inputs

def wage (m : Inputs F) (p : Nat) (x : F) := (1 - m.α) * m.A * x^p

def gross (m : Inputs F) (p q : Nat) (z : F) := m.ω + m.α * m.A / z^(q-p)

def net (m : Inputs F) (τ : F) (p : Nat) (u : F) := (1 - τ) * m.wage p u

def payout (m : Inputs F) (τ : F) (p : Nat) (z : F) := m.G * (τ * m.wage p z)

/-- Required take-home pay when the two utility weights are equal. -/
def required (m : Inputs F) (τ : F) (p q : Nat) (z : F) :=
  m.G * z^q + m.G * z^q + m.payout τ p z / m.gross p q z

variable {m : Inputs F} {p q : Nat} {x z : F}

theorem wage_mono (hm : m.Valid) (hx : 0 < x) (hz : x ≤ z) (p : Nat) :
    0 < m.wage p x ∧ m.wage p x ≤ m.wage p z := by
  obtain ⟨hA, _, _, _, _, _, _, _, _, _, _, _⟩ := hm
  have positive := OrderedRing.mul_pos (show 0 < 1 - m.α by grind) hA
  exact ⟨OrderedRing.mul_pos positive (positive_power hx p),
    OrderedRing.mul_le_mul_of_nonneg_left (weak_power hx hz p) (by grind)⟩

theorem gross_anti (hm : m.Valid) (hx : 0 < x) (hz : x ≤ z) (p q : Nat) :
    0 < m.gross p q z ∧ m.gross p q z ≤ m.gross p q x := by
  obtain ⟨hA, ha, _, _, _, _, _, _, _, _, _, _⟩ := hm
  have num := OrderedRing.mul_pos ha hA
  have pos := positive_power (show 0 < z by grind) (q-p)
  have := div_le (show 0 ≤ m.α * m.A by grind) (Std.le_refl _)
    (positive_power hx (q-p)) (weak_power hx hz _)
  have := divide (x := m.α * m.A) pos
  have := cancel_pos (x := 0) (y := m.α * m.A / z^(q-p)) pos
  unfold gross
  grind

theorem required_mono (hm : m.Valid) (ht : 0 ≤ τ) (hx : 0 < x)
    (hz : x ≤ z) (p q : Nat) : m.required τ p q x ≤ m.required τ p q z := by
  have hg := hm.2.2.2.2.2.2.1
  obtain ⟨hw,hw'⟩ := wage_mono hm hx hz p
  obtain ⟨hr,hr'⟩ := gross_anti hm hx hz p q
  have hg' : 0 ≤ m.G := by grind
  have pos : 0 ≤ m.payout τ p x :=
    OrderedRing.mul_nonneg hg' (OrderedRing.mul_nonneg ht (by grind))
  have ord : m.payout τ p x ≤ m.payout τ p z :=
    OrderedRing.mul_le_mul_of_nonneg_left (OrderedRing.mul_le_mul_of_nonneg_left hw' ht) hg'
  have := div_le pos ord hr hr'
  have := OrderedRing.mul_le_mul_of_nonneg_left (weak_power hx hz q) hg'
  unfold required
  grind

/-- The four assumptions on the chosen trajectory do not involve a numerical root. -/
def Impact (m : Inputs F) (τ : F) (p q : Nat) (u z y d : F) : Prop :=
  0 < z ∧ Choice m.β τ (m.wage p u) (m.gross p q z) (m.payout τ p z) (m.G * z^q) y d

theorem clearing {u : F} (hb : m.β = 1) (h : m.Impact τ p q u z y d) :
    m.required τ p q z = m.net τ p u ∧ y = m.net τ p u - m.G * z^q ∧
    d = m.gross p q z * y := by
  have choice := h.2
  have := choice.income
  have := choice.euler
  have eq := (consumption choice).1
  unfold wealth at eq
  unfold required net
  grind

end Inputs

structure Band (F : Type u) where
  lo : F
  hi : F

def Brackets (m : Inputs F) (τ : F) (p q : Nat) (k z : Band F) : Prop :=
  0 < k.lo ∧ 0 < k.hi ∧ k.lo^q < m.k ∧ m.k < k.hi^q ∧ 0 < z.lo ∧ 0 < z.hi ∧
  m.required τ p q z.lo < m.net τ p k.lo ∧
  m.net τ p k.hi < m.required τ p q z.hi ∧
  0 < m.net τ p k.lo - m.G * z.hi^q

/-- For a lower bound use the lower wage and the upper future capital.
For an upper bound use the upper wage and the lower future capital. -/
def bound (m : Inputs F) (τ : F) (p q : Nat) (u z : F) : F :=
  let c := m.net τ p u - m.G * z^q
  c * (m.gross p q z * c)

private theorem product_mono {a b r s : F} (ha : 0 < a) (hb : a ≤ b)
    (hr : 0 < r) (hs : r ≤ s) : a * (r*a) ≤ b * (s*b) := by
  have a0 : 0 ≤ a := by grind
  have b0 : 0 ≤ b := by grind
  have s0 : 0 ≤ s := by grind
  have := OrderedRing.mul_le_mul_of_nonneg_right hs a0
  have := OrderedRing.mul_le_mul_of_nonneg_left hb s0
  have step : r * a ≤ s * b := by grind
  have := OrderedRing.mul_le_mul_of_nonneg_left step a0
  have := OrderedRing.mul_le_mul_of_nonneg_right hb (OrderedRing.mul_nonneg s0 b0)
  grind

theorem impact_bounds {m : Inputs F} {p q : Nat} {k z : Band F} {u x : F}
    (hm : m.Valid) (hb : m.β = 1) (ht : 0 ≤ τ) (ht' : τ < 1)
    (box : Brackets m τ p q k z) (hu : 0 < u) (init : u^q = m.k)
    (h : m.Impact τ p q u x y d) :
    bound m τ p q k.lo z.hi ≤ y*d ∧ y*d ≤ bound m τ p q k.hi z.lo := by
  obtain ⟨kl,kh,kl',kh',zl,zh,zl',zh',positive⟩ := box
  have lo : k.lo ≤ u := by
    by_cases cmp : u ≤ k.lo
    · have c := weak_power hu cmp q
      rw [init] at c
      exact False.elim ((Std.not_lt.mpr c) kl')
    · grind
  have hi : u ≤ k.hi := by
    by_cases cmp : k.hi ≤ u
    · have c := weak_power kh cmp q
      rw [init] at c
      exact False.elim ((Std.not_lt.mpr c) kh')
    · grind
  have netlo : m.net τ p k.lo ≤ m.net τ p u :=
    OrderedRing.mul_le_mul_of_nonneg_left (Inputs.wage_mono hm kl lo p).2 (by grind)
  have nethi : m.net τ p u ≤ m.net τ p k.hi :=
    OrderedRing.mul_le_mul_of_nonneg_left (Inputs.wage_mono hm hu hi p).2 (by grind)
  obtain ⟨eq,cons,ret⟩ := Inputs.clearing hb h
  have hx := h.1
  have xl : z.lo ≤ x := by
    by_cases cmp : x ≤ z.lo
    · have := Inputs.required_mono hm ht hx cmp p q; grind
    · grind
  have xh : x ≤ z.hi := by
    by_cases cmp : z.hi ≤ x
    · have := Inputs.required_mono hm ht zh cmp p q; grind
    · grind
  have hg : 0 ≤ m.G := by have := hm.2.2.2.2.2.2.1; grind
  have := OrderedRing.mul_le_mul_of_nonneg_left (weak_power zl xl q) hg
  have := OrderedRing.mul_le_mul_of_nonneg_left (weak_power hx xh q) hg
  obtain ⟨rl,rl'⟩ := Inputs.gross_anti hm hx xh p q
  obtain ⟨rh,rh'⟩ := Inputs.gross_anti hm zl xl p q
  rw [ret]
  exact ⟨product_mono positive (by grind) rl rl', product_mono h.2.young (by grind) rh rh'⟩

/-- The certificate checks rational inequalities. This interface specifies
how those inequalities transfer to the field containing the equilibrium. -/
structure Embed (F : Type u) [Field F] [LE F] [LT F] where
  val : Rat → F
  lt : ∀ x y, val x < val y ↔ x < y
  le : ∀ x y, val x ≤ val y ↔ x ≤ y
  zero : val 0 = 0
  one : val 1 = 1
  add : ∀ x y, val (x + y) = val x + val y
  sub : ∀ x y, val (x - y) = val x - val y
  mul : ∀ x y, val (x * y) = val x * val y
  div : ∀ x y, val (x / y) = val x / val y

namespace Embed

def lift (i : Embed F) (m : Inputs Rat) : Inputs F :=
  ⟨i.val m.A,i.val m.α,i.val m.β,i.val m.ω,i.val m.G,i.val m.k,i.val m.base,i.val m.reform⟩

def band (i : Embed F) (z : Band Rat) : Band F := ⟨i.val z.lo,i.val z.hi⟩

omit [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
private theorem pow (i : Embed F) (x : Rat) (k : Nat) :
    i.val (x^k) = (i.val x)^k := by
  induction k with
  | zero => rw [Rat.pow_zero, Semiring.pow_zero, i.one]
  | succ k ih => rw [Rat.pow_succ, Semiring.pow_succ (i.val x), i.mul, ih]

omit [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
theorem valid (i : Embed F) {a : Inputs Rat} (h : a.Valid) : (i.lift a).Valid := by
  unfold Inputs.Valid at *
  simp only [lift, ← i.zero, ← i.one, i.lt, i.le]
  exact h

omit [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
theorem brackets (i : Embed F) {a : Inputs Rat} {t : Rat} {p q : Nat} {k z : Band Rat}
    (h : Brackets a t p q k z) : Brackets (i.lift a) (i.val t) p q (i.band k) (i.band z) := by
  unfold Brackets Inputs.required Inputs.gross Inputs.payout Inputs.net Inputs.wage at *
  simp only [lift, band, ← i.zero, ← i.one, ← i.pow, ← i.mul, ← i.sub, ← i.add, ← i.div, i.lt]
  exact h

omit [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
theorem product_bound (i : Embed F) (a : Inputs Rat) (t : Rat) (p q : Nat) (k z : Rat) :
    bound (i.lift a) (i.val t) p q (i.val k) (i.val z) = i.val (bound a t p q k z) := by
  simp only [bound, Inputs.gross, Inputs.net, Inputs.wage, lift,
    ← i.one, ← i.pow, ← i.mul, ← i.sub, ← i.add, ← i.div]

end Embed

theorem certify (i : Embed F) {a : Inputs Rat} {t : Rat} {p q : Nat} {k z : Band Rat}
    {u x : F} (hm : a.Valid) (hb : a.β = 1) (ht : 0 ≤ t) (ht' : t < 1)
    (box : Brackets a t p q k z) (hu : 0 < u) (init : u^q = i.val a.k)
    (h : (i.lift a).Impact (i.val t) p q u x y d) :
    i.val (bound a t p q k.lo z.hi) ≤ y*d ∧ y*d ≤ i.val (bound a t p q k.hi z.lo) := by
  have eq : (i.lift a).β = 1 := by simp only [Embed.lift, hb, i.one]
  have rate : 0 ≤ i.val t := by rw [← i.zero, i.le]; exact ht
  have net : i.val t < 1 := by rw [← i.one, i.lt]; exact ht'
  rw [← i.product_bound, ← i.product_bound]
  exact impact_bounds (i.valid hm) eq rate net (i.brackets box) hu init h

end EconSpec.Pension

#print axioms EconSpec.Pension.payg
#print axioms EconSpec.Pension.old_change
#print axioms EconSpec.Pension.old_sign
#print axioms EconSpec.Pension.old_equivalent
#print axioms EconSpec.Pension.lifetime_budget
#print axioms EconSpec.Pension.consumption
#print axioms EconSpec.Pension.product_optimum
#print axioms EconSpec.Pension.price_index
#print axioms EconSpec.Pension.equivalent_sign
#print axioms EconSpec.Pension.cohort_sign
#print axioms EconSpec.Pension.Inputs.wage_mono
#print axioms EconSpec.Pension.Inputs.gross_anti
#print axioms EconSpec.Pension.Inputs.required_mono
#print axioms EconSpec.Pension.Inputs.clearing
#print axioms EconSpec.Pension.impact_bounds
#print axioms EconSpec.Pension.Embed.valid
#print axioms EconSpec.Pension.Embed.brackets
#print axioms EconSpec.Pension.Embed.product_bound
#print axioms EconSpec.Pension.certify
