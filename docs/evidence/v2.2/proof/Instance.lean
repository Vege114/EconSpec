import Pension
open Lean.Grind EconSpec.Pension

def a : Inputs Rat := ⟨6, (1/5), 1, (1/2), (5/4), 8, (1/10), (3/20)⟩
def p : Nat := 1
def q : Nat := 5
def periods : Nat := 8

theorem parameters :
    0 < p ∧ p < q ∧ (p : Rat) / q = a.α ∧ a.α = (1/5) ∧
    a.A = 6 ∧ a.β = 1 ∧
    a.ω = 1 - (1/2) ∧ a.G = 1 + (1/4) ∧
    a.k = 8 ∧ a.base = (1/10) ∧ a.reform = (3/20) ∧
    periods = 8 ∧ 0 < periods := by
  decide +kernel

theorem calibration : a.Valid := by
  unfold Inputs.Valid
  decide +kernel

theorem coefficients :
    a.G * (a.reform - a.base) = (1/16) ∧
    a.G * a.base = (1/8) ∧
    a.G * a.reform = (3/16) := by
  decide +kernel

variable {F : Type u} [Field F] [LE F] [LT F] [Std.IsLinearOrder F]
  [Std.LawfulOrderLT F] [OrderedRing F]

omit [Std.IsLinearOrder F] [Std.LawfulOrderLT F] [OrderedRing F] in
theorem funding (i : Embed F) (workers retirees w₀ w₁ : F)
    (pop : i.val a.G * retirees = workers) :
    workers * (i.val a.base * w₀) = retirees * (i.val a.G * (i.val a.base * w₀)) ∧
    workers * (i.val a.reform * w₁) = retirees * (i.val a.G * (i.val a.reform * w₁)) :=
  ⟨payg _ _ _ _ _ pop, payg _ _ _ _ _ pop⟩

theorem checked (i : Embed F) (Y e : F) (hy : 0 < Y)
    (ce : (1 + e) * old (i.lift a) (i.val a.base) Y = old (i.lift a) (i.val a.reform) Y) :
    0 < e := by
  apply (old_equivalent (i.valid calibration) hy ce).1.mpr
  change i.val a.base < i.val a.reform
  rw [i.lt]; decide +kernel

def initialBand : Band Rat := ⟨(3178687/2097152), (1589345/1048576)⟩
def baseBand : Band Rat := ⟨(2490265/2097152), (622567/524288)⟩
def reformBand : Band Rat := ⟨(1217819/1048576), (2435641/2097152)⟩

theorem baseline_box : Brackets a a.base p q initialBand baseBand := by
  unfold Brackets
  decide +kernel

theorem reform_box : Brackets a a.reform p q initialBand reformBand := by
  unfold Brackets
  decide +kernel

theorem products :
    bound a a.base p q initialBand.lo baseBand.hi = (336555668067749222698188199455649092327892996328534317165756176344065992123126625333757/23574558197932850132345053812100345503284993460226450192367878667201759391671910400000) ∧
    bound a a.base p q initialBand.hi baseBand.lo = (3613779217377548714942541982736327910986132250464394574482837120711399964931560275626815804037/253128671424824465805153027395942560638467054538181971416671574448759337338671579791360000000) ∧
    bound a a.reform p q initialBand.lo reformBand.hi = (291627739568118972413207485557550973628200848984999948337851340327759981132177033705945608733/20037999017783501176013104149207045087564192977228242340870092414252277520099964459417600000) ∧
    bound a a.reform p q initialBand.hi reformBand.lo = (205764866549562390766845093549615954265564854011536248572295419825290449892175661239040893/14138069299277086964018437824243113645658026195111789069765401893222298985092542889984000) := by
  decide +kernel

theorem separation :
    bound a a.base p q initialBand.hi baseBand.lo <
    bound a a.reform p q initialBand.lo reformBand.hi := by
  decide +kernel

theorem impact_ce (i : Embed F) (u x₀ x₁ y₀ y₁ d₀ d₁ e : F)
    (hu : 0 < u) (init : u^q = i.val a.k)
    (h₀ : (i.lift a).Impact (i.val a.base) p q u x₀ y₀ d₀)
    (h₁ : (i.lift a).Impact (i.val a.reform) p q u x₁ y₁ d₁)
    (he : 0 < 1 + e) (ce : (1+e) * (1+e) * (y₀ * d₀) = y₁ * d₁) : 0 < e := by
  have hb : a.β = 1 := by decide +kernel
  have b := certify i calibration hb (by decide +kernel) (by decide +kernel)
    baseline_box hu init h₀
  have r := certify i calibration hb (by decide +kernel) (by decide +kernel)
    reform_box hu init h₁
  have pos := OrderedRing.mul_pos h₀.2.young h₀.2.retired
  apply (equivalent_sign pos he ce).1.mpr
  exact Std.lt_of_le_of_lt b.2 (Std.lt_of_lt_of_le ((i.lt _ _).mpr separation) r.1)

#print axioms parameters
#print axioms calibration
#print axioms coefficients
#print axioms funding
#print axioms checked
#print axioms baseline_box
#print axioms reform_box
#print axioms products
#print axioms separation
#print axioms impact_ce
