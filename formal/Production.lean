import Std

/-!
# A competitive one-household production economy

The final good is the numeraire. The household owns the entire firm,
has an initial factor endowment and only values final consumption.
All variables are rational. The firm's feasible set includes every rational
point below the square-root frontier, even at nonsquare factor inputs.
-/

namespace EconSpec.Production

structure Model where
  productivity : Rat
  endowment : Rat

def Model.Valid (m : Model) : Prop := 0 < m.productivity ∧ 0 < m.endowment

instance (m : Model) : Decidable m.Valid := by unfold Model.Valid; infer_instance

structure State where
  wage : Rat
  price : Rat
  input : Rat
  output : Rat
  profit : Rat
  dividend : Rat
  income : Rat
  leisure : Rat
  consumption : Rat
  deriving DecidableEq

/-- Free disposal. For A > 0 the last inequality means y ≤ A √L. -/
def Feasible (A L y : Rat) : Prop := 0 ≤ L ∧ 0 ≤ y ∧ y * y ≤ A * A * L

def FirmOptimal (A w L y : Rat) : Prop :=
  Feasible A L y ∧ ∀ K z, Feasible A K z → z - w * K ≤ y - w * L

def Affordable (w I l c : Rat) : Prop := 0 ≤ l ∧ 0 ≤ c ∧ w * l + c ≤ I

def HouseholdOptimal (w I l c : Rat) : Prop :=
  Affordable w I l c ∧ ∀ k d, Affordable w I k d → d ≤ c

def Ownership (e : Rat) (x : State) : Prop :=
  x.profit = x.output - x.wage * x.input ∧ x.dividend = x.profit ∧
  x.income = x.wage * e + x.dividend

def Clears (e : Rat) (x : State) : Prop :=
  x.leisure + x.input = e ∧ x.consumption = x.output

def Model.Equilibrium (m : Model) (x : State) : Prop :=
  0 < x.wage ∧ x.price = 1 ∧
  FirmOptimal m.productivity x.wage x.input x.output ∧
  Ownership m.endowment x ∧
  HouseholdOptimal x.wage x.income x.leisure x.consumption ∧
  Clears m.endowment x

theorem household_optimal_iff (w I l c : Rat) (hw : 0 < w) :
    HouseholdOptimal w I l c ↔ 0 ≤ I ∧ l = 0 ∧ c = I := by
  constructor
  · rintro ⟨⟨hl, hc, hb⟩, opt⟩
    have hn := Rat.mul_nonneg (Rat.le_of_lt hw) hl
    have hi : 0 ≤ I := by grind
    have h := opt 0 I ⟨Rat.le_refl, hi, by grind⟩
    have heq : w * l = 0 := by grind
    exact ⟨hi, (Rat.mul_eq_zero.mp heq).resolve_left (Rat.ne_of_gt hw), by grind⟩
  · rintro ⟨hi, rfl, rfl⟩
    refine ⟨⟨Rat.le_refl, hi, by grind⟩, ?_⟩
    rintro k d ⟨hk, _, hd⟩
    have := Rat.mul_nonneg (Rat.le_of_lt hw) hk
    grind

private theorem square_nonneg (a : Rat) : 0 ≤ a * a := by
  by_cases h : 0 ≤ a
  · exact Rat.mul_nonneg h h
  · have hn : 0 ≤ -a := by grind
    have := Rat.mul_nonneg hn hn
    rw [show a * a = -a * -a by grind]
    exact this

private theorem root_feasible (A t : Rat) (ha : 0 < A) (ht : 0 < t) :
    Feasible A (t * t) (A * t) :=
  ⟨square_nonneg t, Rat.le_of_lt (Rat.mul_pos ha ht), by grind⟩

/-- At the stationary root t the profit gap splits into a square and
a nonnegative slack. Equality forces the same output and the same input. -/
private theorem profit_bound (A w t K z : Rat) (ha : 0 < A) (hw : 0 < w)
    (hf : 2 * w * t = A) (hk : Feasible A K z) :
    z - w * K ≤ A * t - w * (t * t) ∧
    (z - w * K = A * t - w * (t * t) → K = t * t ∧ z = A * t) := by
  have sq := square_nonneg (A * t - z)
  have slack := (Rat.le_iff_sub_nonneg _ _).mp hk.2.2
  have hA := Rat.mul_pos ha ha
  have gap :
      A * A * (A * t - w * (t * t) - (z - w * K)) =
      w * ((A * t - z) * (A * t - z) + (A * A * K - z * z)) := by
    rw [← hf]
    grind
  constructor
  · apply (Rat.le_iff_sub_nonneg _ _).mpr
    apply Rat.le_of_mul_le_mul_left _ hA
    rw [gap, Rat.mul_zero]
    exact Rat.mul_nonneg (Rat.le_of_lt hw) (Rat.add_nonneg sq slack)
  · intro same
    rw [same] at gap
    have h : w * ((A * t - z) * (A * t - z) + (A * A * K - z * z)) = 0 := by grind
    have hs := (Rat.mul_eq_zero.mp h).resolve_left (Rat.ne_of_gt hw)
    have hz : (A * t - z) * (A * t - z) = 0 := by grind
    have hy : z = A * t := by have := Rat.mul_eq_zero.mp hz; grind
    rw [hy] at same
    have he : w * (K - t * t) = 0 := by grind
    have := (Rat.mul_eq_zero.mp he).resolve_left (Rat.ne_of_gt hw)
    exact ⟨by grind, hy⟩

private theorem half_ratio (a b : Rat) (ha : 0 < a) (hb : 0 < b) :
    0 < a / (2 * b) ∧ 2 * b * (a / (2 * b)) = a := by
  have h := Rat.mul_pos (show (0 : Rat) < 2 by decide) hb
  constructor
  · rw [Rat.lt_div_iff h, Rat.zero_mul]
    exact ha
  · rw [Rat.mul_comm, Rat.div_mul_cancel (Rat.ne_of_gt h)]

/-- Maximizing over the entire feasible set is equivalent to the interior
first-order condition in the nonnegative root t = √L. -/
theorem firm_optimal_iff (A w L y : Rat) (ha : 0 < A) (hw : 0 < w) :
    FirmOptimal A w L y ↔ ∃ t, 0 < t ∧ L = t * t ∧ y = A * t ∧ 2 * w * t = A := by
  constructor
  · intro opt
    let t := A / (2 * w)
    obtain ⟨ht, hf⟩ := half_ratio A w ha hw
    obtain ⟨bound, eq⟩ := profit_bound A w t L y ha hw hf opt.1
    have same := eq (Rat.le_antisymm bound (opt.2 _ _ (root_feasible _ _ ha ht)))
    exact ⟨t, ht, same.1, same.2, hf⟩
  · rintro ⟨t, ht, rfl, rfl, hf⟩
    exact ⟨root_feasible _ _ ha ht, fun K z hk => (profit_bound _ _ _ K z ha hw hf hk).1⟩

private theorem cancel {a x y : Rat} (ha : 0 < a) (h : a * x = a * y) : x = y := by
  have hd : a * (x - y) = 0 := by grind
  have := (Rat.mul_eq_zero.mp hd).resolve_left (Rat.ne_of_gt ha)
  grind

/-- These are the two residuals used in the independent production verifier. -/
theorem firm_equations_iff (A w L y : Rat) (ha : 0 < A) (hw : 0 < w) :
    FirmOptimal A w L y ↔ y * y = A * A * L ∧ 2 * w * y = A * A := by
  rw [firm_optimal_iff A w L y ha hw]
  constructor
  · rintro ⟨t, _, rfl, rfl, h⟩
    rw [← h]
    grind
  · rintro ⟨ht, hf⟩
    let t := A / (2 * w)
    obtain ⟨hp, he⟩ := half_ratio A w ha hw
    have h : 2 * w * t = A := he
    have hy : y = A * t := by
      apply cancel (Rat.mul_pos (show (0 : Rat) < 2 by decide) hw)
      rw [hf, Rat.mul_comm A t, ← Rat.mul_assoc, h]
    refine ⟨t, hp, ?_, hy, h⟩
    apply cancel (Rat.mul_pos ha ha)
    rw [← ht, hy]
    grind

/-- Active equations before reduction. The household's budget and the factor
market are absent. Income includes the entire profit as a dividend. -/
def Model.ActiveRows (m : Model) (x : State) : Prop :=
  0 < x.wage ∧ x.price = 1 ∧
  x.output * x.output = m.productivity * m.productivity * x.input ∧
  2 * x.wage * x.output = x.price * (m.productivity * m.productivity) ∧
  x.profit = x.price * x.output - x.wage * x.input ∧
  x.dividend = x.profit ∧ x.income = x.wage * m.endowment + x.dividend ∧
  x.wage * x.leisure = 0 ∧ x.price * x.consumption = x.income ∧
  x.consumption = x.output

theorem active_iff_equilibrium (m : Model) (x : State) (hv : m.Valid) :
    m.ActiveRows x ↔ m.Equilibrium x := by
  constructor
  · rintro ⟨hw, hp, ht, hf, hπ, hd, hi, hz, hc, hg⟩
    rw [hp, Rat.one_mul] at hf hπ hc
    have opt := (firm_equations_iff _ _ _ _ hv.1 hw).mpr ⟨ht, hf⟩
    have hl := (Rat.mul_eq_zero.mp hz).resolve_left (Rat.ne_of_gt hw)
    have income : 0 ≤ x.income := by rw [← hc, hg]; exact opt.1.2.1
    have labor : x.input = m.endowment := by apply cancel hw; grind
    exact ⟨hw, hp, opt, ⟨hπ, hd, hi⟩, (household_optimal_iff _ _ _ _ hw).mpr ⟨income, hl, hc⟩,
      ⟨by rw [hl, Rat.zero_add, labor], hg⟩⟩
  · rintro ⟨hw, hp, firm, ⟨hπ, hd, hi⟩, opt, ⟨_, hg⟩⟩
    obtain ⟨ht, hf⟩ := (firm_equations_iff _ _ _ _ hv.1 hw).mp firm
    obtain ⟨_, hl, hc⟩ := (household_optimal_iff _ _ _ _ hw).mp opt
    exact ⟨hw, hp, ht, by rw [hp, Rat.one_mul, hf], by rw [hp, Rat.one_mul, hπ], hd, hi,
      by rw [hl, Rat.mul_zero], by rw [hp, Rat.one_mul, hc], hg⟩

/-- Full column of the reduced one-sector system and its recovery constants. -/
structure System where
  coefficient : Rat
  rhs : Rat
  productivitySquared : Rat
  profitShare : Rat
  deriving DecidableEq

def Model.compile (m : Model) : System :=
  ⟨1 / 2, m.endowment, m.productivity * m.productivity, 1⟩

/-- The row is coefficient × sales-in-factor-units = rhs.
The factor market is omitted, as is the final-good balance that was
substituted into this row. The income and consumption rows recover demand. -/
def System.Holds (s : System) (x : State) : Prop :=
  0 < x.wage ∧ x.price = 1 ∧
  s.coefficient * (x.output / x.wage) = s.rhs ∧
  x.output * x.output = s.productivitySquared * x.input ∧
  2 * x.wage * x.output = s.productivitySquared ∧
  x.profit = x.output - x.wage * x.input ∧
  x.dividend = s.profitShare * x.profit ∧
  x.income = x.wage * s.rhs + x.dividend ∧
  x.leisure = 0 ∧ x.consumption = x.income

instance (s : System) (x : State) : Decidable (s.Holds x) := by
  unfold System.Holds
  infer_instance

def Model.Compiled (m : Model) (x : State) : Prop := m.compile.Holds x

private theorem sales_row (w y e : Rat) (hw : 0 < w) :
    1 / 2 * (y / w) = e ↔ y = 2 * w * e := by
  have he : 2 * w * (1 / 2 * (y / w)) = y := by
    have := Rat.div_mul_cancel (a := y) (Rat.ne_of_gt hw)
    have h : (2 : Rat) * (1 / 2) = 1 := by decide +kernel
    grind
  constructor
  · intro h
    rw [h] at he
    exact he.symm
  · intro h
    exact cancel (Rat.mul_pos (show (0 : Rat) < 2 by decide) hw) (he.trans h)

/-- Profit, strictly positive output and the cost share follow from optimality. -/
theorem optimal_sales (A w L y : Rat) (ha : 0 < A) (hw : 0 < w)
    (opt : FirmOptimal A w L y) :
    0 < y ∧ y = 2 * w * L ∧ y - w * L = w * L := by
  obtain ⟨t, ht, rfl, rfl, hf⟩ := (firm_optimal_iff _ _ _ _ ha hw).mp opt
  refine ⟨Rat.mul_pos ha ht, ?_⟩
  rw [← hf]
  grind

/-- The reduced system and the primitive optimization problems characterize
exactly the same normalized equilibria. Both omitted markets are recovered. -/
theorem compiled_iff_equilibrium (m : Model) (x : State) (hv : m.Valid) :
    m.Compiled x ↔ m.Equilibrium x := by
  simp only [Model.Compiled, Model.compile, System.Holds, Rat.one_mul]
  constructor
  · rintro ⟨hw, hp, hs, ht, hf, hπ, hd, hi, hl, hc⟩
    have firm := (firm_equations_iff _ _ _ _ hv.1 hw).mpr ⟨ht, hf⟩
    obtain ⟨hy, hcost, _⟩ := optimal_sales _ _ _ _ hv.1 hw firm
    have he := (sales_row _ _ _ hw).mp hs
    have hL := cancel (Rat.mul_pos (show (0 : Rat) < 2 by decide) hw) (hcost.symm.trans he)
    have income : x.income = x.output := by rw [hi, hd, hπ, hL]; grind
    exact ⟨hw, hp, firm, ⟨hπ, hd, hi⟩,
      (household_optimal_iff _ _ _ _ hw).mpr ⟨by rw [income]; exact Rat.le_of_lt hy, hl, hc⟩,
      ⟨by rw [hl, Rat.zero_add, hL], hc.trans income⟩⟩
  · rintro ⟨hw, hp, firm, ⟨hπ, hd, hi⟩, opt, ⟨labor, _⟩⟩
    obtain ⟨ht, hf⟩ := (firm_equations_iff _ _ _ _ hv.1 hw).mp firm
    obtain ⟨_, hl, hc⟩ := (household_optimal_iff _ _ _ _ hw).mp opt
    obtain ⟨_, hcost, _⟩ := optimal_sales _ _ _ _ hv.1 hw firm
    rw [hl, Rat.zero_add] at labor
    rw [labor] at hcost
    exact ⟨hw, hp, (sales_row _ _ _ hw).mpr hcost, ht, hf, hπ, hd, hi, hl, hc⟩

/-- Candidate for a supplied positive rational square root of the endowment. -/
def Model.closedForm (m : Model) (r : Rat) : State :=
  let w := m.productivity / (2 * r)
  let y := m.productivity * r
  let π := w * m.endowment
  ⟨w, 1, m.endowment, y, π, π, y, 0, y⟩

theorem closed_form_equilibrium (m : Model) (r : Rat) (hv : m.Valid)
    (hr : 0 < r) (he : r * r = m.endowment) :
    m.Equilibrium (m.closedForm r) := by
  let w := m.productivity / (2 * r)
  obtain ⟨hw, hw'⟩ := half_ratio _ _ hv.1 hr
  have h : 2 * w * r = m.productivity := by
    calc
      _ = 2 * r * w := by grind
      _ = _ := hw'
  have opt : FirmOptimal m.productivity w m.endowment (m.productivity * r) :=
    (firm_optimal_iff _ _ _ _ hv.1 hw).mpr ⟨r, hr, he.symm, rfl, h⟩
  obtain ⟨hy, hcost, hπ⟩ := optimal_sales _ _ _ _ hv.1 hw opt
  have hbudget : m.productivity * r = w * m.endowment + w * m.endowment := by grind
  exact ⟨hw, rfl, opt, ⟨hπ.symm, rfl, hbudget⟩,
    (household_optimal_iff _ _ _ _ hw).mpr ⟨Rat.le_of_lt hy, rfl, rfl⟩, ⟨Rat.zero_add _, rfl⟩⟩

/-- Every equilibrium supplies a rational root. The existence claim does not
implicitly assume all positive rationals are squares. -/
theorem equilibrium_root (m : Model) (x : State) (hv : m.Valid) (h : m.Equilibrium x) :
    ∃ r, 0 < r ∧ r * r = m.endowment ∧ x = m.closedForm r := by
  obtain ⟨hw, hp, firm, ⟨hπ, hd, hi⟩, opt, ⟨labor, hc⟩⟩ := h
  obtain ⟨r, hr, hL, hy, hf⟩ := (firm_optimal_iff _ _ _ _ hv.1 hw).mp firm
  obtain ⟨_, hl, hb⟩ := (household_optimal_iff _ _ _ _ hw).mp opt
  rw [hl, Rat.zero_add] at labor
  obtain ⟨_, _, profit⟩ := optimal_sales _ _ _ _ hv.1 hw firm
  have hpr := hπ.trans profit
  rw [labor] at hpr
  have hw' : x.wage = m.productivity / (2 * r) := by
    apply cancel (Rat.mul_pos (show (0 : Rat) < 2 by decide) hr)
    rw [(half_ratio _ _ hv.1 hr).2, ← hf]
    grind
  have hin := hb.symm.trans hc
  refine ⟨r, hr, hL.symm.trans labor, ?_⟩
  cases x
  simp only [Model.closedForm] at *
  grind

theorem equilibrium_exists_iff (m : Model) (hv : m.Valid) :
    (∃ x, m.Equilibrium x) ↔ ∃ r : Rat, 0 < r ∧ r * r = m.endowment := by
  constructor
  · rintro ⟨x, h⟩
    obtain ⟨r, hr, he, _⟩ := equilibrium_root m x hv h
    exact ⟨r, hr, he⟩
  · rintro ⟨r, hr, he⟩
    exact ⟨_, closed_form_equilibrium m r hv hr he⟩

theorem equilibrium_unique (m : Model) (x z : State) (hv : m.Valid)
    (hx : m.Equilibrium x) (hz : m.Equilibrium z) : z = x := by
  obtain ⟨r, hr, he, rfl⟩ := equilibrium_root _ _ hv hx
  obtain ⟨s, hs, hf, rfl⟩ := equilibrium_root _ _ hv hz
  have h : s = r := by apply cancel (show 0 < s + r by grind); grind
  rw [h]

structure Model.Certificate (m : Model) (x : State) (s : System) : Prop where
  valid : m.Valid
  coefficients : m.compile = s
  compiled : s.Holds x
  equivalence : ∀ z, s.Holds z ↔ m.Equilibrium z
  active_equivalence : ∀ z, m.ActiveRows z ↔ m.Equilibrium z
  equilibrium : m.Equilibrium x
  unique : ∀ z, m.Equilibrium z → z = x

theorem certify (m : Model) (x : State) (s : System)
    (hv : m.Valid) (hs : m.compile = s) (hc : s.Holds x) :
    m.Certificate x s := by
  subst s
  have eq := (compiled_iff_equilibrium _ _ hv).mp hc
  exact ⟨hv, rfl, hc, fun z => compiled_iff_equilibrium _ z hv,
    fun z => active_iff_equilibrium _ z hv, eq,
    fun z => equilibrium_unique _ _ z hv eq⟩

end EconSpec.Production

#print axioms EconSpec.Production.firm_optimal_iff
#print axioms EconSpec.Production.household_optimal_iff
#print axioms EconSpec.Production.firm_equations_iff
#print axioms EconSpec.Production.active_iff_equilibrium
#print axioms EconSpec.Production.compiled_iff_equilibrium
#print axioms EconSpec.Production.equilibrium_exists_iff
#print axioms EconSpec.Production.certify
