import Std

/-!
# An exact, normalized two-good exchange economy

All quantities and prices in this file are rational. The price of the second
good is one. We prove the demand formula for the integer-power representation
of Cobb–Douglas utility and characterize all positive-price equilibria. We
then transfer τ units of the second good from consumer B to consumer A.
-/

namespace EconSpec

structure Consumer where
  α : Rat
  x : Rat
  y : Rat

structure Economy where
  a : Consumer
  b : Consumer

def Consumer.Valid (i : Consumer) : Prop :=
  0 < i.α ∧ i.α < 1 ∧ 0 ≤ i.x ∧ 0 ≤ i.y ∧ 0 < i.x + i.y

def Economy.Valid (e : Economy) : Prop :=
  e.a.Valid ∧ e.b.Valid ∧ 0 < e.a.x + e.b.x ∧ 0 < e.a.y + e.b.y

def Consumer.income (i : Consumer) (p : Rat) : Rat := p * i.x + i.y
def Consumer.demandX (i : Consumer) (p : Rat) : Rat := i.α * i.income p / p
def Consumer.demandY (i : Consumer) (p : Rat) : Rat := (1 - i.α) * i.income p

def Economy.Clears (e : Economy) (p : Rat) : Prop :=
  e.a.demandX p + e.b.demandX p = e.a.x + e.b.x ∧
  e.a.demandY p + e.b.demandY p = e.a.y + e.b.y

def Economy.UniqueClearing (e : Economy) (p : Rat) : Prop :=
  0 < p ∧ e.Clears p ∧ ∀ q, 0 < q → e.Clears q → q = p

def Economy.numerator (e : Economy) : Rat :=
  e.a.α * e.a.y + e.b.α * e.b.y

def Economy.denominator (e : Economy) : Rat :=
  (1 - e.a.α) * e.a.x + (1 - e.b.α) * e.b.x

def Economy.price (e : Economy) : Rat := e.numerator / e.denominator

def Economy.transfer (e : Economy) (τ : Rat) : Economy :=
  ⟨{e.a with y := e.a.y + τ}, {e.b with y := e.b.y - τ}⟩

/-- Nonnegative gift from B, affordable and leaving B with positive wealth. -/
def Economy.Feasible (e : Economy) (τ : Rat) : Prop :=
  0 ≤ τ ∧ τ ≤ e.b.y ∧ τ < e.b.x + e.b.y

instance (i : Consumer) : Decidable i.Valid := by unfold Consumer.Valid; infer_instance
instance (e : Economy) : Decidable e.Valid := by unfold Economy.Valid; infer_instance
instance (e : Economy) (τ : Rat) : Decidable (e.Feasible τ) := by
  unfold Economy.Feasible
  infer_instance

private theorem weighted_pos {a b x y : Rat}
    (ha : 0 < a) (hb : 0 < b) (hx : 0 ≤ x) (hy : 0 ≤ y) (hs : 0 < x + y) :
    0 < a * x + b * y := by
  by_cases h : 0 < x
  · have := Rat.mul_pos ha h
    have := Rat.mul_nonneg (Rat.le_of_lt hb) hy
    grind
  · have := Rat.mul_pos hb (show 0 < y by grind)
    have := Rat.mul_nonneg (Rat.le_of_lt ha) hx
    grind

theorem income_pos (i : Consumer) (p : Rat) (hi : i.Valid) (hp : 0 < p) :
    0 < i.income p := by
  obtain ⟨_, _, hx, hy, hs⟩ := hi
  simpa [Consumer.income] using weighted_pos hp (show (0 : Rat) < 1 by decide) hx hy hs

theorem budget_balance (i : Consumer) (p : Rat) (hp : 0 < p) :
    p * i.demandX p + i.demandY p = i.income p := by
  unfold Consumer.demandX Consumer.demandY
  rw [Rat.mul_comm p, Rat.div_mul_cancel (Rat.ne_of_gt hp)]
  grind

theorem denominator_pos (e : Economy) (hv : e.Valid) : 0 < e.denominator := by
  obtain ⟨⟨_, ha, hx, _, _⟩, ⟨_, hb, hy, _, _⟩, hs, _⟩ := hv
  exact weighted_pos ((Rat.lt_iff_sub_pos _ _).mp ha) ((Rat.lt_iff_sub_pos _ _).mp hb) hx hy hs

theorem price_pos (e : Economy) (hv : e.Valid) : 0 < e.price := by
  rw [Economy.price, Rat.lt_div_iff (denominator_pos e hv), Rat.zero_mul]
  obtain ⟨⟨ha, _, _, hx, _⟩, ⟨hb, _, _, hy, _⟩, _, hs⟩ := hv
  exact weighted_pos ha hb hx hy hs

/-- The value of excess demand vanishes at *every* strictly positive price. -/
theorem walras (e : Economy) (p : Rat) (hp : 0 < p) :
    p * (e.a.demandX p + e.b.demandX p - (e.a.x + e.b.x)) +
      (e.a.demandY p + e.b.demandY p - (e.a.y + e.b.y)) = 0 := by
  have ha := budget_balance e.a p hp
  have hb := budget_balance e.b p hp
  unfold Consumer.income at ha hb
  grind

/-- One equation suffices, but the conclusion includes both commodity balances. -/
theorem clearing_iff_price (e : Economy) (p : Rat) (hv : e.Valid) (hp : 0 < p) :
    e.Clears p ↔ p = e.price := by
  have hd := Rat.ne_of_gt (denominator_pos e hv)
  have reduceY : e.a.demandY p + e.b.demandY p - (e.a.y + e.b.y) =
      p * e.denominator - e.numerator := by
    unfold Consumer.demandY Consumer.income Economy.denominator Economy.numerator
    grind
  constructor
  · intro h
    have eq : p * e.denominator = e.numerator := by
      rw [h.2] at reduceY
      grind
    rw [Economy.price, ← eq, Rat.mul_div_cancel hd]
  · intro h
    have eq : p * e.denominator = e.numerator := by
      rw [h, Economy.price, Rat.div_mul_cancel hd]
    have w := walras e p hp
    have eqX : p * (e.a.demandX p + e.b.demandX p - (e.a.x + e.b.x)) = 0 := by grind
    have := (Rat.mul_eq_zero.mp eqX).resolve_left (Rat.ne_of_gt hp)
    unfold Economy.Clears
    grind

theorem unique_clearing (e : Economy) (hv : e.Valid) : e.UniqueClearing e.price :=
  ⟨price_pos e hv, (clearing_iff_price e _ hv (price_pos e hv)).mpr rfl,
    fun q hq => (clearing_iff_price e q hv hq).mp⟩

/-!
## A rational strict AM–GM inequality

Replace a pair x > 1 > y by x + y - 1. The sum of deviations from one
is unchanged and the product increases unless another factor is zero.
This proves the inequality without logarithms or a real-analytic library.
-/

private def product : List Rat → Rat
  | [] => 1
  | x :: xs => x * product xs

private def deviation : List Rat → Rat
  | [] => 0
  | x :: xs => x - 1 + deviation xs

private theorem extract {x : Rat} {xs : List Rat} (hx : x ∈ xs) :
    product xs = x * product (xs.erase x) ∧
    deviation xs = x - 1 + deviation (xs.erase x) := by
  suffices ∀ {l m : List Rat}, l.Perm m → product l = product m ∧ deviation l = deviation m
    from this (List.perm_cons_erase hx)
  intro l m h
  induction h with
  | nil => exact ⟨rfl, rfl⟩
  | cons _ _ ih => simp only [product, deviation, ih, and_self]
  | swap => simp only [product, deviation]; grind
  | trans _ _ ih ih' => grind

private theorem product_nonneg (xs : List Rat) (hn : ∀ x ∈ xs, 0 ≤ x) :
    0 ≤ product xs := by
  induction xs with
  | nil => exact show (0 : Rat) ≤ 1 by decide
  | cons x xs ih =>
    simp only [List.forall_mem_cons] at hn
    exact Rat.mul_nonneg hn.1 (ih hn.2)

private theorem deviation_nonneg (xs : List Rat) (hn : ∀ x ∈ xs, 1 ≤ x) :
    0 ≤ deviation xs := by
  induction xs with
  | nil => exact Rat.le_refl
  | cons x xs ih =>
    simp only [List.forall_mem_cons] at hn
    exact Rat.add_nonneg ((Rat.le_iff_sub_nonneg _ _).mp hn.1) (ih hn.2)

private theorem bounded_product (xs : List Rat) (hn : ∀ x ∈ xs, 0 ≤ x)
    (hb : ∀ x ∈ xs, x ≤ 1) :
    product xs ≤ 1 ∧ (product xs = 1 → ∀ x ∈ xs, x = 1) := by
  induction xs with
  | nil => simp [product]; exact Rat.le_refl
  | cons x xs ih =>
    simp only [List.forall_mem_cons] at hn hb
    obtain ⟨hu, he⟩ := ih hn.2 hb.2
    have i := Rat.mul_le_mul_of_nonneg_left hu hn.1
    have j := Rat.mul_le_mul_of_nonneg_right hb.1 (product_nonneg xs hn.2)
    simp only [Rat.mul_one, Rat.one_mul] at i j
    simp only [product, List.forall_mem_cons]
    grind

private theorem amgm (xs : List Rat) (hn : ∀ x ∈ xs, 0 ≤ x) (hb : deviation xs ≤ 0) :
    product xs ≤ 1 ∧ (product xs = 1 → ∀ x ∈ xs, x = 1) := by
  by_cases hh : ∃ x ∈ xs, 1 < x
  · obtain ⟨x, hx, high⟩ := hh
    obtain ⟨px, dx⟩ := extract hx
    have hl : ∃ y ∈ xs.erase x, y < 1 := by
      apply Classical.byContradiction
      intro neg
      have hd := deviation_nonneg (xs.erase x) (by grind)
      grind
    obtain ⟨y, hy, low⟩ := hl
    obtain ⟨py, dy⟩ := extract hy
    let rest := (xs.erase x).erase y
    let z := x + y - 1
    have hr : ∀ u ∈ rest, 0 ≤ u := fun u h => hn u (List.mem_of_mem_erase (List.mem_of_mem_erase h))
    have hz : 0 ≤ z := by
      have := hn y (List.mem_of_mem_erase hy)
      unfold z
      grind
    have hd : deviation (z :: rest) ≤ 0 := by
      simp only [deviation, z, rest]
      grind
    have bound := (amgm (z :: rest) (List.forall_mem_cons.mpr ⟨hz, hr⟩) hd).1
    have pair : x * y < z := by
      have h := Rat.mul_pos (show 0 < x - 1 by grind) (show 0 < 1 - y by grind)
      have heq : (x - 1) * (1 - y) = z - x * y := by unfold z; grind
      rw [heq] at h
      exact (Rat.lt_iff_sub_pos _ _).mpr h
    have eq : product xs = (x * y) * product rest := by rw [px, py, Rat.mul_assoc]
    rw [eq]
    simp only [product] at bound
    by_cases hp : product rest = 0
    · rw [hp, Rat.mul_zero]
      grind
    · have := Rat.mul_lt_mul_of_pos_right pair
        (Rat.lt_of_le_of_ne (product_nonneg rest hr) (Ne.symm hp))
      grind
  · exact bounded_product xs hn (by grind)
termination_by xs.length
decreasing_by
  have hx' := (List.perm_cons_erase hx).length_eq
  have hy' := (List.perm_cons_erase hy).length_eq
  simp only [List.length_cons, rest] at *
  omega

private theorem repeat_factor (k : Nat) (x : Rat) (xs : List Rat) :
    product (List.replicate k x ++ xs) = x ^ k * product xs ∧
    deviation (List.replicate k x ++ xs) = (k : Rat) * (x - 1) + deviation xs := by
  induction k with
  | zero => simp [Rat.zero_add]
  | succ k ih =>
    simp only [List.replicate_succ, List.cons_append, product, deviation,
      ih, Rat.pow_succ, Rat.natCast_add]
    grind

theorem weighted_amgm (m n : Nat) (hm : 0 < m) (hn : 0 < n)
    (r s : Rat) (hr : 0 ≤ r) (hs : 0 ≤ s)
    (hb : (m : Rat) * (r - 1) + (n : Rat) * (s - 1) ≤ 0) :
    r ^ m * s ^ n ≤ 1 ∧ (r ^ m * s ^ n = 1 → r = 1 ∧ s = 1) := by
  let xs := List.replicate m r ++ List.replicate n s
  have hpos : ∀ x ∈ xs, 0 ≤ x := by
    simp only [xs, List.mem_append, List.mem_replicate]
    grind
  obtain ⟨prd, dev⟩ := repeat_factor n s []
  simp only [List.append_nil, product, deviation, Rat.mul_one, Rat.add_zero] at prd dev
  obtain ⟨pr, de⟩ := repeat_factor m r (List.replicate n s)
  rw [prd] at pr
  rw [dev] at de
  have hdev : deviation xs ≤ 0 := by unfold xs; rw [de]; exact hb
  have ht := amgm xs hpos hdev
  simp only [xs, pr, List.mem_append, List.mem_replicate] at ht
  exact ⟨ht.1, fun eq => ⟨ht.2 eq r (.inl ⟨Nat.ne_of_gt hm, rfl⟩),
    ht.2 eq s (.inr ⟨Nat.ne_of_gt hn, rfl⟩)⟩⟩

private theorem product_pow (x y : Rat) (k : Nat) : (x * y) ^ k = x ^ k * y ^ k := by
  induction k with
  | zero => simp
  | succ k ih =>
    rw [Rat.pow_succ, ih, Rat.pow_succ, Rat.pow_succ]
    grind

/-!
## Individual rational demand

For α = m/(m+n) ∈ (0, 1), the objective x^m y^n has integer exponents.
It lets us compare bundles, including boundary bundles, using only rationals.
-/
def Consumer.m (i : Consumer) : Nat := i.α.num.toNat
def Consumer.n (i : Consumer) : Nat := i.α.den - i.α.num.toNat

def Consumer.utility (i : Consumer) (x y : Rat) : Rat := x ^ i.m * y ^ i.n

private theorem exponents (i : Consumer) (hi : i.Valid) :
    0 < i.m ∧ 0 < i.n ∧ (i.m : Rat) = i.α * i.α.den ∧
    (i.n : Rat) = (1 - i.α) * i.α.den := by
  obtain ⟨h, hu, _⟩ := hi
  have hnum := Rat.num_nonneg.mpr (Rat.le_of_lt h)
  have hden := Rat.natCast_pos.mpr i.α.den_pos
  have hq := Rat.mkRat_eq_div i.α.num i.α.den
  rw [Rat.mkRat_self] at hq
  have he : (i.m : Rat) = i.α * i.α.den := by
    calc
      _ = (i.α.num : Rat) := by rw [Consumer.m, ← Rat.intCast_natCast, Int.toNat_of_nonneg hnum]
      _ = (i.α.num : Rat) / i.α.den * i.α.den := (Rat.div_mul_cancel (Rat.ne_of_gt hden)).symm
      _ = _ := by rw [← hq]
  rw [Rat.lt_iff] at h hu
  simp only [Rat.zero_num, Rat.zero_den, Rat.one_num, Rat.one_den, Int.zero_mul, Int.one_mul] at h hu
  have hm : 0 < i.m := by unfold Consumer.m; omega
  have hn : 0 < i.n := by unfold Consumer.n; omega
  have hs : i.m + i.n = i.α.den := by unfold Consumer.m Consumer.n; omega
  have hs' := congrArg (fun k : Nat => (k : Rat)) hs
  simp only [Rat.natCast_add] at hs'
  refine ⟨hm, hn, he, ?_⟩
  have eq : (1 - i.α) * (i.α.den : Rat) = (i.α.den : Rat) - i.m := by rw [he]; grind
  rw [eq]
  grind

def Consumer.Affordable (i : Consumer) (p x y : Rat) : Prop :=
  0 ≤ x ∧ 0 ≤ y ∧ p * x + y ≤ i.income p

def Consumer.Optimal (i : Consumer) (p x y : Rat) : Prop :=
  i.Affordable p x y ∧ ∀ u v, i.Affordable p u v → i.utility u v ≤ i.utility x y

theorem demand_pos (i : Consumer) (p : Rat) (hi : i.Valid) (hp : 0 < p) :
    0 < i.demandX p ∧ 0 < i.demandY p := by
  have hw := income_pos i p hi hp
  constructor
  · rw [Consumer.demandX, Rat.lt_div_iff hp, Rat.zero_mul]
    exact Rat.mul_pos hi.1 hw
  · exact Rat.mul_pos ((Rat.lt_iff_sub_pos _ _).mp hi.2.1) hw

theorem demand_affordable (i : Consumer) (p : Rat) (hi : i.Valid) (hp : 0 < p) :
    i.Affordable p (i.demandX p) (i.demandY p) := by
  obtain ⟨hx, hy⟩ := demand_pos i p hi hp
  exact ⟨Rat.le_of_lt hx, Rat.le_of_lt hy, by rw [budget_balance i p hp]; exact Rat.le_refl⟩

/-- Write an affordable bundle as multiples of the two demands. In those
units the budget constraint is precisely the hypothesis of weighted AM–GM. -/
private theorem normalized_budget (i : Consumer) (p r s : Rat) (hi : i.Valid) (hp : 0 < p)
    (hb : p * (r * i.demandX p) + s * i.demandY p ≤ i.income p) :
    (i.m : Rat) * (r - 1) + (i.n : Rat) * (s - 1) ≤ 0 := by
  obtain ⟨_, _, hm, hn⟩ := exponents i hi
  have eq : p * i.demandX p = i.α * i.income p := by
    rw [Consumer.demandX, Rat.mul_comm, Rat.div_mul_cancel (Rat.ne_of_gt hp)]
  have h : i.income p * (i.α * r + (1 - i.α) * s) ≤ i.income p * 1 := by
    have eq' : i.income p * (i.α * r + (1 - i.α) * s) =
        p * (r * i.demandX p) + s * i.demandY p := by
      unfold Consumer.demandY
      grind
    rw [eq', Rat.mul_one]
    exact hb
  have hu := Rat.le_of_mul_le_mul_left h (income_pos i p hi hp)
  have hd := Rat.natCast_pos.mpr i.α.den_pos
  have h' := Rat.mul_le_mul_of_nonneg_left hu (Rat.le_of_lt hd)
  have ident : (i.m : Rat) * (r - 1) + (i.n : Rat) * (s - 1) =
      i.α.den * (i.α * r + (1 - i.α) * s) - i.α.den := by
    rw [hm, hn]
    grind
  rw [ident]
  rw [Rat.mul_one] at h'
  grind

theorem utility_bound (i : Consumer) (p x y : Rat) (hi : i.Valid) (hp : 0 < p)
    (hb : i.Affordable p x y) :
    i.utility x y ≤ i.utility (i.demandX p) (i.demandY p) ∧
    (i.utility x y = i.utility (i.demandX p) (i.demandY p) →
      x = i.demandX p ∧ y = i.demandY p) := by
  obtain ⟨hx, hy⟩ := demand_pos i p hi hp
  obtain ⟨hm, hn, _⟩ := exponents i hi
  let r := x / i.demandX p
  let s := y / i.demandY p
  have hr : 0 ≤ r := Rat.mul_nonneg hb.1 (Rat.le_of_lt (Rat.inv_pos.mpr hx))
  have hs : 0 ≤ s := Rat.mul_nonneg hb.2.1 (Rat.le_of_lt (Rat.inv_pos.mpr hy))
  have rx : r * i.demandX p = x := Rat.div_mul_cancel (Rat.ne_of_gt hx)
  have sy : s * i.demandY p = y := Rat.div_mul_cancel (Rat.ne_of_gt hy)
  have hbud := normalized_budget i p r s hi hp (by rw [rx, sy]; exact hb.2.2)
  obtain ⟨hul, hue⟩ := weighted_amgm i.m i.n hm hn r s hr hs hbud
  have hpos : 0 < i.utility (i.demandX p) (i.demandY p) :=
    Rat.mul_pos (Rat.pow_pos hx) (Rat.pow_pos hy)
  have hfactor : i.utility x y =
      (r ^ i.m * s ^ i.n) * i.utility (i.demandX p) (i.demandY p) := by
    calc
      _ = i.utility (r * i.demandX p) (s * i.demandY p) := by rw [rx, sy]
      _ = _ := by simp only [Consumer.utility, product_pow]; grind
  rw [hfactor]
  constructor
  · simpa only [Rat.one_mul] using Rat.mul_le_mul_of_nonneg_right hul (Rat.le_of_lt hpos)
  · intro he
    have hle : 1 ≤ r ^ i.m * s ^ i.n := by
      apply Rat.le_of_mul_le_mul_right _ hpos
      rw [he, Rat.one_mul]
      exact Rat.le_refl
    obtain ⟨hr', hs'⟩ := hue (Rat.le_antisymm hul hle)
    rw [hr', Rat.one_mul] at rx
    rw [hs', Rat.one_mul] at sy
    exact ⟨rx.symm, sy.symm⟩

theorem optimal_iff (i : Consumer) (p x y : Rat) (hi : i.Valid) (hp : 0 < p) :
    i.Optimal p x y ↔ x = i.demandX p ∧ y = i.demandY p := by
  have hf := demand_affordable i p hi hp
  constructor
  · intro h
    obtain ⟨bound, eq⟩ := utility_bound i p x y hi hp h.1
    exact eq (Rat.le_antisymm bound (h.2 _ _ hf))
  · rintro ⟨rfl, rfl⟩
    exact ⟨hf, fun u v h => (utility_bound i p u v hi hp h).1⟩

/-! ## Competitive equilibrium -/

/-- The competitive definition does not mention the derived demand functions. -/
def Economy.Equilibrium (e : Economy) (p : Rat) : Prop :=
  0 < p ∧ ∃ xa ya xb yb,
    e.a.Optimal p xa ya ∧ e.b.Optimal p xb yb ∧
    xa + xb = e.a.x + e.b.x ∧ ya + yb = e.a.y + e.b.y

theorem equilibrium_iff_price (e : Economy) (p : Rat) (hv : e.Valid) :
    e.Equilibrium p ↔ p = e.price := by
  constructor
  · rintro ⟨hp, xa, ya, xb, yb, ha, hb, hx, hy⟩
    obtain ⟨rfl, rfl⟩ := (optimal_iff _ _ _ _ hv.1 hp).mp ha
    obtain ⟨rfl, rfl⟩ := (optimal_iff _ _ _ _ hv.2.1 hp).mp hb
    exact (clearing_iff_price e p hv hp).mp ⟨hx, hy⟩
  · rintro rfl
    have hp := price_pos e hv
    exact ⟨hp, _, _, _, _,
      (optimal_iff _ _ _ _ hv.1 hp).mpr ⟨rfl, rfl⟩,
      (optimal_iff _ _ _ _ hv.2.1 hp).mpr ⟨rfl, rfl⟩,
      (clearing_iff_price e e.price hv hp).mpr rfl⟩

def Economy.UniqueEquilibrium (e : Economy) (p : Rat) : Prop :=
  e.Equilibrium p ∧ ∀ q, e.Equilibrium q → q = p

theorem unique_equilibrium (e : Economy) (hv : e.Valid) : e.UniqueEquilibrium e.price :=
  ⟨(equilibrium_iff_price e _ hv).mpr rfl, fun q => (equilibrium_iff_price e q hv).mp⟩

/-- Four row-major matrix entries followed by the two right-hand sides.
The Python exporter supplies its own values for equality checking. -/
structure PriceSystem where
  xx : Rat
  xy : Rat
  yx : Rat
  yy : Rat
  rhsX : Rat
  rhsY : Rat
  deriving DecidableEq

def PriceSystem.Holds (s : PriceSystem) (p q : Rat) : Prop :=
  s.xx * p + s.xy * q = s.rhsX ∧ s.yx * p + s.yy * q = s.rhsY

/-- Normalized linear system in good order (x,y). Row y is replaced by q = 1. -/
def Economy.compile (e : Economy) : PriceSystem :=
  ⟨e.a.x + e.b.x - (e.a.α * e.a.x + e.b.α * e.b.x),
   0 - (e.a.α * e.a.y + e.b.α * e.b.y), 0, 1, 0, 1⟩

def Economy.Compiled (e : Economy) (p q : Rat) : Prop := e.compile.Holds p q

/-- Even without assuming positive prices in the linear system, there are
no spurious solutions for a valid two-consumer, two-good economy. -/
theorem compiled_iff_equilibrium (e : Economy) (p q : Rat) (hv : e.Valid) :
    e.Compiled p q ↔ q = 1 ∧ e.Equilibrium p := by
  simp only [Economy.Compiled, Economy.compile, PriceSystem.Holds, Rat.zero_mul,
    Rat.one_mul, Rat.zero_add]
  rw [equilibrium_iff_price e p hv]
  have hd := Rat.ne_of_gt (denominator_pos e hv)
  have identity : (e.a.x + e.b.x - (e.a.α * e.a.x + e.b.α * e.b.x)) * p +
      (0 - (e.a.α * e.a.y + e.b.α * e.b.y)) * 1 = p * e.denominator - e.numerator := by
    unfold Economy.denominator Economy.numerator
    grind
  constructor
  · rintro ⟨h, rfl⟩
    rw [identity] at h
    have eq : p * e.denominator = e.numerator := by grind
    exact ⟨rfl, by rw [Economy.price, ← eq, Rat.mul_div_cancel hd]⟩
  · rintro ⟨rfl, hp⟩
    refine ⟨?_, rfl⟩
    rw [identity, hp, Economy.price, Rat.div_mul_cancel hd]
    grind

/-! ## Comparative statics -/

theorem transfer_valid (e : Economy) (τ : Rat) (hv : e.Valid) (ht : e.Feasible τ) :
    (e.transfer τ).Valid := by
  simp only [Economy.Valid, Consumer.Valid, Economy.transfer, Economy.Feasible] at *
  grind

def Economy.SameSupply (e f : Economy) : Prop :=
  e.a.x + e.b.x = f.a.x + f.b.x ∧ e.a.y + e.b.y = f.a.y + f.b.y

theorem transfer_conserves (e : Economy) (τ : Rat) : e.SameSupply (e.transfer τ) := by
  unfold Economy.SameSupply Economy.transfer
  grind

/-- The finite difference, with no infinitesimal approximation. -/
theorem price_change (e : Economy) (τ : Rat) :
    (e.transfer τ).price - e.price = τ * (e.a.α - e.b.α) / e.denominator := by
  simp only [Economy.price, Economy.numerator, Economy.denominator, Economy.transfer, Rat.div_def]
  grind

theorem price_increases_iff (e : Economy) (τ : Rat) (hv : e.Valid) (ht : 0 < τ) :
    e.price < (e.transfer τ).price ↔ e.b.α < e.a.α := by
  rw [Rat.lt_iff_sub_pos, price_change, Rat.lt_div_iff (denominator_pos e hv),
      Rat.zero_mul, Rat.mul_pos_iff_of_pos_left ht, ← Rat.lt_iff_sub_pos]

theorem price_decreases_iff (e : Economy) (τ : Rat) (hv : e.Valid) (ht : 0 < τ) :
    (e.transfer τ).price < e.price ↔ e.a.α < e.b.α := by
  rw [Rat.lt_iff_sub_pos, ← Rat.neg_sub, price_change]
  have eq : -(τ * (e.a.α - e.b.α) / e.denominator) = τ * (e.b.α - e.a.α) / e.denominator := by
    simp only [Rat.div_def]
    grind
  rw [eq, Rat.lt_div_iff (denominator_pos e hv), Rat.zero_mul,
      Rat.mul_pos_iff_of_pos_left ht, ← Rat.lt_iff_sub_pos]

theorem price_unchanged_iff (e : Economy) (τ : Rat) (hv : e.Valid) (ht : 0 < τ) :
    (e.transfer τ).price = e.price ↔ e.a.α = e.b.α := by
  have := price_increases_iff e τ hv ht
  have := price_decreases_iff e τ hv ht
  grind

/-- A checkable bridge from the pre- and post-transfer relative prices p and q
to the economic definition, the compiled system, and the sign of the effect. -/
structure Economy.Certificate (e : Economy) (τ p q : Rat) : Prop where
  valid : e.Valid
  feasible : e.Feasible τ
  valid_after : (e.transfer τ).Valid
  conserved : e.SameSupply (e.transfer τ)
  clearing_before : e.UniqueClearing p
  clearing_after : (e.transfer τ).UniqueClearing q
  equilibrium_before : e.UniqueEquilibrium p
  equilibrium_after : (e.transfer τ).UniqueEquilibrium q
  compiled_before : e.Compiled p 1
  compiled_after : (e.transfer τ).Compiled q 1
  effect : q - p = τ * (e.a.α - e.b.α) / e.denominator
  increases : 0 < τ → (p < q ↔ e.b.α < e.a.α)
  decreases : 0 < τ → (q < p ↔ e.a.α < e.b.α)
  unchanged : 0 < τ → (q = p ↔ e.a.α = e.b.α)

theorem certify (e : Economy) (τ p q : Rat) (hv : e.Valid) (ht : e.Feasible τ)
    (h0 : e.price = p) (h1 : (e.transfer τ).price = q) : e.Certificate τ p q := by
  subst p q
  have hv' := transfer_valid e τ hv ht
  have base := unique_equilibrium e hv
  have after := unique_equilibrium _ hv'
  exact {
    valid := hv
    feasible := ht
    valid_after := hv'
    conserved := transfer_conserves e τ
    clearing_before := unique_clearing e hv
    clearing_after := unique_clearing _ hv'
    equilibrium_before := base
    equilibrium_after := after
    compiled_before := (compiled_iff_equilibrium e _ 1 hv).mpr ⟨rfl, base.1⟩
    compiled_after := (compiled_iff_equilibrium _ _ 1 hv').mpr ⟨rfl, after.1⟩
    effect := price_change e τ
    increases := price_increases_iff e τ hv
    decreases := price_decreases_iff e τ hv
    unchanged := price_unchanged_iff e τ hv
  }

end EconSpec

#print axioms EconSpec.certify
