import Std

/-!
# Innovation-only compute subsidy

Consumption is the numeraire and labor supply is one. The processor
receives pK on every unit of compute, while innovation pays (1-τ) pK.
The results concern algebraic implications of the stated conditions,
not existence, differentiability, numerical convergence or calibration.
-/

namespace EconSpec.Fiscal
open Lean.Grind

variable {R : Type u} [Field R]

/-! ## Flows and the government account -/

structure Account (R : Type u) where
  N : R
  entry : R
  π : R
  c : R
  w : R
  s : R
  χc : R
  d : R
  K₁ : R
  K₂ : R
  pD₁ : R
  pD₂ : R
  pd : R
  pK : R
  p₁ : R
  p₂ : R
  tax : R

def Account.gross (x : Account R) := (x.N + x.entry) * x.π
def Account.cost (x : Account R) := x.pD₂ * x.d + x.p₂ * x.K₂
def Account.dividend (x : Account R) := x.gross - x.cost
def Account.G₁ (x : Account R) := (x.pK - x.p₁) * x.K₁
def Account.G₂ (x : Account R) := (x.pK - x.p₂) * x.K₂
def Account.balance (x : Account R) := x.tax - x.G₂ - x.G₁
def Account.LumpSum (x : Account R) (τ : R) := x.tax = τ * (x.pK * x.K₂)

/-- Aggregate (7), entrant data and compute expenditures, the two intermediaries
and resource clearing. No tax rule or household budget is assumed. -/
structure Account.Flows (x : Account R) (τ η : R) : Prop where
  labor : x.s + x.χc * (x.K₁ + x.K₂) = 1
  processor : x.pK = x.w * x.χc
  production : x.p₁ = x.pK
  innovation : x.p₂ = (1 - τ) * x.pK
  revenue : x.c = x.gross + (x.N + x.entry) * x.pD₁ * x.d + x.p₁ * x.K₁
  dataCost : x.pD₂ * x.d = x.π * x.entry * η
  computeCost : x.p₂ * x.K₂ = x.π * x.entry * (1 - η)
  dataIntermediary : ((x.N + x.entry) * x.pD₁ + x.pD₂) * x.d = x.w * x.s + x.pd * x.d

theorem settlement (x : Account R) (τ η : R) (h : x.Flows τ η) :
    x.G₁ = 0 ∧ x.G₂ = τ * (x.pK * x.K₂) ∧
    x.p₂ * x.K₂ + x.G₂ = x.pK * x.K₂ ∧
    x.p₁ * x.K₁ + x.p₂ * x.K₂ + x.G₂ = x.w * (1 - x.s) := by
  have hw : x.pK * (x.K₁ + x.K₂) = x.w * (1 - x.s) := by
    have := congrArg (fun z => x.w * z) h.labor
    rw [h.processor]
    grind
  unfold Account.G₁ Account.G₂
  rw [h.production, h.innovation]
  grind

theorem ownership (x : Account R) (τ η : R) (h : x.Flows τ η) :
    x.cost = x.π * x.entry ∧ x.dividend = x.N * x.π := by
  simp only [Account.dividend, Account.gross, Account.cost, h.dataCost, h.computeCost]
  grind

/-- Every tax choice gives the same residual in the government and household
budgets. The sign convention is tax less payments on the government side. -/
theorem budget_identity (x : Account R) (τ η : R) (h : x.Flows τ η) :
    x.c + x.tax - (x.w + x.N * x.π + x.pd * x.d) = x.balance := by
  obtain ⟨hg, _, _, hk⟩ := settlement x τ η h
  have hd := (ownership x τ η h).2
  unfold Account.dividend Account.cost at hd
  have := h.revenue
  have := h.dataIntermediary
  unfold Account.balance
  grind

/-- The lump-sum levy closes both accounts. -/
theorem balanced_budget (x : Account R) (τ η : R) (h : x.Flows τ η) (ht : x.LumpSum τ) :
    x.balance = 0 ∧ x.c + x.tax = x.w + x.N * x.π + x.pd * x.d := by
  obtain ⟨hg, hg', _⟩ := settlement x τ η h
  have z : x.balance = 0 := by rw [Account.balance, ht, hg, hg']; grind
  have := budget_identity x τ η h
  grind

/-- At zero subsidy both sectors face the same price. The original entrant
and household accounts (9) and (2) follow without any fiscal terms. -/
theorem zero_accounts (x : Account R) (η : R) (h : x.Flows 0 η) (ht : x.LumpSum 0) :
    x.p₁ = x.pK ∧ x.p₂ = x.pK ∧ x.G₁ = 0 ∧ x.G₂ = 0 ∧ x.tax = 0 ∧
    x.pD₂ * x.d + x.pK * x.K₂ = x.π * x.entry ∧
    x.c = x.w + x.N * x.π + x.pd * x.d := by
  have h₁ := h.production
  have h₂ := h.innovation
  obtain ⟨hg, hg', _⟩ := settlement x 0 η h
  have hc := (ownership x 0 η h).1
  have hb := (balanced_budget x 0 η h ht).2
  unfold Account.cost at hc
  unfold Account.LumpSum at ht
  grind

/-! ## Market conditions in allocation coordinates

Use η = η₂, A = b η₁, B = b (1 - η₁), a = 1/γ, b = 1-a,
r = ΔN/(N+ΔN), H = φ/χ_s² and k = K₂/(K₁+K₂).
-/

def PolicyFOCs (τ A B a η r H s k : R) : Prop :=
  (A + a * r * η) / s = H * s + (B + a * r * (1 - η) / (1 - τ)) / (1 - s) ∧
  a * r * (1 - η) / ((1 - τ) * k) = B / (1 - k)

def MarketFOCs (A B a η r H s k : R) : Prop :=
  (a * r * η + A) / s = H * s + (a * r * (1 - η) + B) / (1 - s) ∧
  a * r * (1 - η) / k = B / (1 - k)

/-- Equality of the zero-policy and original sets of stationary allocations.
The same entry technology must still be imposed on both sets. -/
theorem zero_focs (A B a η r H s k : R) :
    PolicyFOCs 0 A B a η r H s k ↔ MarketFOCs A B a η r H s k := by
  simp only [PolicyFOCs, MarketFOCs, Field.div_eq_mul_inv, show (1 : R) - 0 = 1 by grind, Field.inv_one,
    Semiring.mul_one, Semiring.one_mul]
  grind

/-- Recover both reduced policy conditions from expenditures expressed in
labor units. The same positive wage-to-consumption ratio v applies to both
compute uses, but an entrant pays only the fraction 1-τ. -/
theorem aggregate_to_focs (τ A B a η r H s k v : R)
    (hs : s ≠ 0) (hs' : 1 - s ≠ 0) (hk : k ≠ 0) (hk' : 1 - k ≠ 0)
    (hq : 1 - τ ≠ 0)
    (storage : A + a * r * η = v * s + H * s * s)
    (production : B = v * (1 - k) * (1 - s))
    (innovation : a * r * (1 - η) = (1 - τ) * v * k * (1 - s)) :
    PolicyFOCs τ A B a η r H s k := by
  have gross : a * r * (1 - η) / (1 - τ) = v * k * (1 - s) := by
    rw [innovation, Field.div_eq_mul_inv]
    have := Field.mul_inv_cancel hq
    grind
  have denominator : (1 - τ) * k ≠ 0 := by
    have := Field.mul_inv_cancel hq
    have := Field.mul_inv_cancel hk
    grind
  unfold PolicyFOCs
  constructor
  · rw [gross, storage, production]
    simp only [Field.div_eq_mul_inv]
    have := Field.mul_inv_cancel hs
    have := Field.mul_inv_cancel hs'
    grind
  · rw [innovation, production]
    simp only [Field.div_eq_mul_inv]
    have := Field.mul_inv_cancel denominator
    have := Field.mul_inv_cancel hk'
    grind

/-! ## Conditional local comparative statics

Fix the primitives and let the subsidy rate vary. Write q=1-τ, v=w/c.
Variables j and u denote labor for innovation and production compute.
The hypotheses on the slopes below encode differentiation along an interior
solution. No differentiability or existence theorem is taken for granted.
-/

variable [LE R] [LT R] [Std.IsLinearOrder R] [Std.LawfulOrderLT R] [OrderedRing R]

structure Interior (A B a η q H r s j u v : R) : Prop where
  Apos : 0 < A
  apos : 0 < a
  epos : 0 < η
  elow : η < 1
  net : 0 < q
  privacy : 0 ≤ H
  rpos : 0 < r
  rlow : r < 1
  spos : 0 < s
  jpos : 0 < j
  upos : 0 < u
  ratio : 0 < v
  resources : s + j + u = 1
  storage : s * v + H * s * s = A + a * η * r
  production : u * v = B
  innovation : q * j * v = a * (1 - η) * r

/-- x=s'/s, y=j'/j, t=r', z=v', with primes denoting τ derivatives.
The equations use q'=-1 and u'=-s x-j y. The first equation is the
log-derivative of the common entry technology, including r=ΔN/(N+ΔN). -/
structure Response (a η q H r s j u v x y t z : R) : Prop where
  entry : t = r * (1 - r) * (η * x + (1 - η) * y)
  storage : s * z + (s * v + 2 * H * s * s) * x = a * η * t
  production : u * z = v * (s * x + j * y)
  innovation : q * j * z + q * j * v * y - j * v = a * (1 - η) * t

private theorem sign_transfer (l x d e : R) (hl : 0 < l) (he : 0 < e)
    (h : l * x = d * e) :
    (0 < x ↔ 0 < d) ∧ (x < 0 ↔ d < 0) ∧ (x = 0 ↔ d = 0) := by
  have hp := OrderedRing.mul_pos_iff (a := l) (b := x)
  have hp' := OrderedRing.mul_pos_iff (a := d) (b := e)
  have hn := OrderedRing.mul_pos_iff (a := l) (b := -x)
  have hn' := OrderedRing.mul_pos_iff (a := -d) (b := e)
  have hh : l * -x = -d * e := by grind
  grind

/-- Cramer's rule for the two scaled equations. P, Q represent the
strictly positive diagonal remainders, T the shared entry cross effect.
Expanding the determinant cancels the potentially troublesome products. -/
private theorem positive_response (P Q T v s j q D x y : R)
    (hp : 0 < P) (hr : 0 < Q) (ht : 0 < T) (hv : 0 < v) (hs : 0 < s)
    (hj : 0 < j) (hq : 0 < q) (hd : 0 < D)
    (h₁ : (P + T + v * s * s) * x = (T - v * s * j) * y)
    (h₂ : (Q + T + q * v * j * j) * y - (T - q * v * s * j) * x = D) :
    0 < y := by
  let L := P + T + v * s * s
  let Δ := L * (Q + T + q * v * j * j) - (T - v * s * j) * (T - q * v * s * j)
  have hvss := OrderedRing.mul_pos (OrderedRing.mul_pos hv hs) hs
  have hl : 0 < L := by unfold L; grind
  have hdet : 0 < Δ := by
    have expansion : Δ =
        P * Q + P * T + Q * T + (P + T) * (q * v * j * j) + (Q + T) * (v * s * s) +
          (1 + q) * T * v * s * j := by unfold Δ L; grind
    rw [expansion]
    have := OrderedRing.mul_pos hp hr
    have := OrderedRing.mul_pos hp ht
    have := OrderedRing.mul_pos hr ht
    have := OrderedRing.mul_pos (show 0 < P + T by grind)
      (OrderedRing.mul_pos (OrderedRing.mul_pos (OrderedRing.mul_pos hq hv) hj) hj)
    have := OrderedRing.mul_pos (show 0 < Q + T by grind) hvss
    have := OrderedRing.mul_pos (OrderedRing.mul_pos (OrderedRing.mul_pos
      (OrderedRing.mul_pos (show 0 < 1 + q by grind) ht) hv) hs) hj
    grind
  have eq : Δ * y = L * D := by
    have := congrArg (fun n => L * n) h₂
    have := congrArg (fun n => (T - q * v * s * j) * n) h₁
    simp only [Δ, L] at *
    grind
  have hy : 0 < Δ * y := by rw [eq]; exact OrderedRing.mul_pos hl hd
  have := OrderedRing.mul_pos_iff.mp hy
  grind

variable {A B a η q H r s j u v x y t z : R}

/-- The innovation labor response is strictly positive. The storage and
data responses can have either sign, determined by an observable threshold. -/
theorem sharing_direction (hi : Interior A B a η q H r s j u v)
    (h : Response a η q H r s j u v x y t z) :
    0 < y ∧
    (0 < x ↔ 0 < q * η * (1 - r) * u - s) ∧
    (x < 0 ↔ q * η * (1 - r) * u - s < 0) ∧
    (x = 0 ↔ q * η * (1 - r) * u - s = 0) := by
  let P := u * (A + H * s * s + a * η * r * r)
  let Q := u * (a * (1 - η) * r * r)
  let T := u * (a * η * (1 - η) * r * (1 - r))
  have he := hi.elow
  have hr := hi.rlow
  have hh : 0 < 1 - η := by grind
  have hp : 0 < P := by
    apply OrderedRing.mul_pos hi.upos
    have := hi.Apos
    have := OrderedRing.mul_nonneg (OrderedRing.mul_nonneg hi.privacy
      (show 0 ≤ s by have := hi.spos; grind)) (show 0 ≤ s by have := hi.spos; grind)
    have := OrderedRing.mul_pos (OrderedRing.mul_pos
      (OrderedRing.mul_pos hi.apos hi.epos) hi.rpos) hi.rpos
    grind
  have hq : 0 < Q := OrderedRing.mul_pos hi.upos (OrderedRing.mul_pos
    (OrderedRing.mul_pos (OrderedRing.mul_pos hi.apos hh) hi.rpos) hi.rpos)
  have ht : 0 < T := OrderedRing.mul_pos hi.upos (OrderedRing.mul_pos
    (OrderedRing.mul_pos (OrderedRing.mul_pos (OrderedRing.mul_pos hi.apos hi.epos) hh)
      hi.rpos) (show 0 < 1 - r by grind))
  have first : (P + T + v * s * s) * x = (T - v * s * j) * y := by
    have hs := h.storage
    rw [h.entry, show s * v + 2 * H * s * s = A + a * η * r + H * s * s by
      have := hi.storage; grind] at hs
    have := congrArg (fun n => u * n) hs
    have := congrArg (fun n => s * n) h.production
    unfold P T
    grind
  have second : (Q + T + q * v * j * j) * y - (T - q * v * s * j) * x = u * j * v := by
    have hj := h.innovation
    rw [h.entry, hi.innovation] at hj
    have := congrArg (fun n => u * n) hj
    have := congrArg (fun n => q * j * n) h.production
    unfold Q T
    grind
  have hy := positive_response P Q T v s j q _ x y hp hq ht hi.ratio hi.spos hi.jpos hi.net
    (OrderedRing.mul_pos (OrderedRing.mul_pos hi.upos hi.jpos) hi.ratio) first second
  have left : 0 < P + T + v * s * s := by
    have := OrderedRing.mul_pos (OrderedRing.mul_pos hi.ratio hi.spos) hi.spos
    grind
  have cross : T - v * s * j = (q * η * (1 - r) * u - s) * (v * j) := by
    unfold T
    have := congrArg (fun n => u * η * (1 - r) * n) hi.innovation
    grind
  rw [cross] at first
  refine ⟨hy, sign_transfer _ x _ (v * j * y) left
    (OrderedRing.mul_pos (OrderedRing.mul_pos hi.ratio hi.jpos) hy) ?_⟩
  rw [first]
  grind

/-- At a zero of the sharing criterion its formal derivative is negative.
The conclusion is local. It does not assert that any zero exists. -/
theorem downward_crossing (hi : Interior A B a η q H r s j u v)
    (h : Response a η q H r s j u v x y t z) (zero : q * η * (1 - r) * u - s = 0) :
    x = 0 ∧ 0 < t ∧
    -η * (1 - r) * u - q * η * (t * u + (1 - r) * (s * x + j * y)) - s * x < 0 := by
  obtain ⟨hy, _, _, hx⟩ := sharing_direction hi h
  have he := hx.mpr zero
  subst x
  have hr : 0 < 1 - r := by have := hi.rlow; grind
  have ht : 0 < t := by
    rw [h.entry, show η * 0 + (1 - η) * y = (1 - η) * y by grind]
    exact OrderedRing.mul_pos (OrderedRing.mul_pos hi.rpos hr)
      (OrderedRing.mul_pos (show 0 < 1 - η by have := hi.elow; grind) hy)
  have hl := OrderedRing.mul_pos (OrderedRing.mul_pos hi.epos hr) hi.upos
  have hu := OrderedRing.mul_pos ht hi.upos
  have hj := OrderedRing.mul_pos hr (OrderedRing.mul_pos hi.jpos hy)
  have := OrderedRing.mul_pos (OrderedRing.mul_pos hi.net hi.epos)
    (show 0 < t * u + (1 - r) * (j * y) by grind)
  grind

/-- dW is the derivative of log(c) - H s²/2. Multiply the chain rule by b u
so it involves no division. bΓ = a + A, A = b η₁ and B = b (1 - η₁). -/
def WelfareSlope (A B a b Γ η r H s j u x y dW : R) : Prop :=
  a + b = 1 ∧ b * Γ = a + A ∧
  b * u * dW = b * Γ * u * r * (η * x + (1 - η) * y) +
    A * u * x - B * (s * x + j * y) - b * H * s * s * u * x

variable {b Γ dW : R}

/-- Decompose the welfare change into storage and innovation labor effects. -/
theorem welfare_identity (hi : Interior A B a η q H r s j u v)
    (hw : WelfareSlope A B a b Γ η r H s j u x y dW) :
    q * b * dW = q * (A * r * η + a * H * s * s) * x +
      r * (1 - η) * (q * A - (1 - q) * a) * y := by
  obtain ⟨hb, hg, chain⟩ := hw
  rw [hg, ← hi.production] at chain
  have h : b * dW = (a + A) * r * (η * x + (1 - η) * y) +
      A * x - v * (s * x + j * y) - b * H * s * s * x := by
    have := Field.mul_inv_cancel (show u ≠ 0 by have := hi.upos; grind)
    have := congrArg (fun n => u⁻¹ * n) chain
    grind
  have hs := congrArg (fun n => q * x * n) hi.storage
  have hj := congrArg (fun n => y * n) hi.innovation
  have hb' := congrArg (fun n => q * H * s * s * x * n) hb
  rw [Semiring.mul_assoc q b dW, h]
  grind

/-- Sufficient signs for welfare. Opposing contributions need a quantitative
comparison. These statements concern slopes, not finite policy changes. -/
theorem welfare_direction (hi : Interior A B a η q H r s j u v)
    (h : Response a η q H r s j u v x y t z)
    (hw : WelfareSlope A B a b Γ η r H s j u x y dW) (hb : 0 < b) :
    (0 ≤ q * η * (1 - r) * u - s → (1 - q) * a < q * A → 0 < dW) ∧
    (q * η * (1 - r) * u - s ≤ 0 → q * A < (1 - q) * a → dW < 0) := by
  have eq := welfare_identity hi hw
  obtain ⟨hy, inc, dec, _⟩ := sharing_direction hi h
  have hx : 0 < q * (A * r * η + a * H * s * s) := by
    apply OrderedRing.mul_pos hi.net
    have := OrderedRing.mul_pos (OrderedRing.mul_pos hi.Apos hi.rpos) hi.epos
    have ha : 0 ≤ a := by have := hi.apos; grind
    have hs : 0 ≤ s := by have := hi.spos; grind
    have := OrderedRing.mul_nonneg (OrderedRing.mul_nonneg (OrderedRing.mul_nonneg ha hi.privacy)
      hs) hs
    grind
  have hh := OrderedRing.mul_pos hi.rpos (show 0 < 1 - η by have := hi.elow; grind)
  have hl := OrderedRing.mul_pos hi.net hb
  constructor
  · intro positive gap
    have left := OrderedRing.mul_nonneg (show 0 ≤ q * (A * r * η + a * H * s * s) by grind)
      (show 0 ≤ x by grind)
    have right := OrderedRing.mul_pos (OrderedRing.mul_pos hh
      (show 0 < q * A - (1 - q) * a by grind)) hy
    have := OrderedRing.mul_pos_iff.mp (show 0 < q * b * dW by grind)
    grind
  · intro negative gap
    have left := OrderedRing.mul_nonneg (show 0 ≤ q * (A * r * η + a * H * s * s) by grind)
      (show 0 ≤ -x by grind)
    have right := OrderedRing.mul_pos (OrderedRing.mul_pos hh
      (show 0 < (1 - q) * a - q * A by grind)) hy
    have neg : 0 < q * b * -dW := by grind
    have := OrderedRing.mul_pos_iff.mp neg
    grind

/-! ## Table 1 at the zero subsidy point

a=2/5, b=3/5, η₁=η₂=13/20, H=5/2, N=1 and χ_s=χ_c=1/5.
The proof uses rational bounds and the entry relation after raising the
technology to the twentieth power. No approximate equilibrium is supplied.
-/

abbrev Table1 (r s j u v : R) :=
  Interior (39/100) (21/100) (2/5) (13/20) 1 (5/2) r s j u v

/-- X=d/ΔN and Y=K₂/ΔN. For the table's exponents the positive entry
equation gives X^13 Y^7=1. The equalities avoid division by small values. -/
def TableEntry (r s j : R) : Prop :=
  ∃ X Y : R, r * X = 5 * s * (1 - r) ∧ r * Y = 5 * j * (1 - r) ∧ X^13 * Y^7 = 1

private theorem table_bounds (hi : Table1 r s j u v) :
    1 < 3 * s ∧ 20 * s < 9 ∧ 33 < 100 * u ∧ 7 * r < 50 * j := by
  have hs := hi.spos
  have hr := hi.rpos
  have hr' := hi.rlow
  have hv := hi.ratio
  have hres := hi.resources
  have hstor := hi.storage
  have hprod := hi.production
  have hj := hi.innovation
  have sum : (1 - s) * v = 21 / 100 + 7 / 50 * r := by
    have := congrArg (fun n => n * v) hres
    grind
  have h₁ : 100 * (s * v) + 250 * (s * s) = 39 + 26 * r := by grind
  have h₂ : 100 * v - 100 * (s * v) = 21 + 14 * r := by grind
  have h₃ : 100 * (u * v) = 21 := by grind
  have h₄ : 100 * (j * v) = 14 * r := by grind
  have lower : 1 < 3 * s := by
    apply Classical.byContradiction
    intro hn
    have := OrderedRing.mul_le_mul_of_nonneg_right (show 3 * s ≤ 1 by grind)
      (show 0 ≤ v by grind)
    have := OrderedRing.mul_le_mul_of_nonneg_right (show 3 * s ≤ 1 by grind)
      (show 0 ≤ s by grind)
    grind
  have upper : 20 * s < 9 := by
    apply Classical.byContradiction
    intro hn
    have := OrderedRing.mul_le_mul_of_nonneg_right (show 9 ≤ 20 * s by grind)
      (show 0 ≤ v by grind)
    have := OrderedRing.mul_le_mul_of_nonneg_right (show 9 ≤ 20 * s by grind)
      (show 0 ≤ s by grind)
    grind
  have hv' : 11 * v < 7 := by
    have := OrderedRing.mul_lt_mul_of_pos_right upper hv
    grind
  have hu : 33 < 100 * u := by
    have := OrderedRing.mul_lt_mul_of_pos_left hv' hi.upos
    grind
  have hmin : 7 * r < 50 * j := by
    have := OrderedRing.mul_lt_mul_of_pos_left hv' hi.jpos
    have := hi.jpos
    grind
  exact ⟨lower, upper, hu, hmin⟩

private theorem above_one_product (X Y : R) (hx : 1 < X) (hy : 1 < Y) : 1 < X * Y := by
  have := OrderedRing.mul_lt_mul_of_pos_right hx (show 0 < Y by grind)
  grind

private theorem above_one_power (X : R) (n : Nat) (hx : 1 < X) : 1 < X ^ (n + 1) := by
  induction n with
  | zero => rw [Semiring.pow_succ, Semiring.pow_zero, Semiring.one_mul]; exact hx
  | succ n ih => rw [Semiring.pow_succ]; exact above_one_product _ _ ih hx

private theorem table_entry_bound (hi : Table1 r s j u v) (entry : TableEntry r s j) :
    1 < 4 * r := by
  obtain ⟨lower, _, _, hmin⟩ := table_bounds hi
  obtain ⟨X, Y, hx, hy, htech⟩ := entry
  have hs := hi.spos
  have hj := hi.jpos
  have hr := hi.rpos
  apply Classical.byContradiction
  intro hn
  have h : 3 ≤ 4 * (1 - r) := by grind
  have high : 5 < X := by
    have := OrderedRing.mul_le_mul_of_nonneg_left h (show 0 ≤ s by grind)
    apply Classical.byContradiction
    intro bad
    have := OrderedRing.mul_le_mul_of_nonneg_left (show X ≤ 5 by grind) (show 0 ≤ r by grind)
    grind
  have low : 1 < 2 * Y := by
    have := OrderedRing.mul_le_mul_of_nonneg_left h (show 0 ≤ j by grind)
    apply Classical.byContradiction
    intro bad
    have := OrderedRing.mul_le_mul_of_nonneg_left (show 2 * Y ≤ 1 by grind) (show 0 ≤ r by grind)
    grind
  have xy : 1 < X * Y := by
    have := OrderedRing.mul_lt_mul_of_pos_right high (show 0 < Y by grind)
    grind
  have hx' : 1 < X^6 := above_one_power X 5 (by grind)
  have hxy : 1 < (X * Y)^7 := above_one_power _ 6 xy
  have both := above_one_product _ _ hx' hxy
  have id : X^6 * (X * Y)^7 = X^13 * Y^7 := by grind
  rw [id, htech] at both
  grind

theorem table_sharing (hi : Table1 r s j u v) (entry : TableEntry r s j)
    (h : Response (2/5) (13/20) 1 (5/2) r s j u v x y t z) :
    x < 0 ∧ 0 < y := by
  have lower := (table_bounds hi).1
  have bound := table_entry_bound hi entry
  obtain ⟨hy, _, dec, _⟩ := sharing_direction hi h
  have := hi.resources
  have := hi.jpos
  have := OrderedRing.mul_lt_mul_of_pos_right (show 4 * (1 - r) < 3 by grind) hi.upos
  have re : 20 * (1 * (13/20) * (1 - r) * u - s) = 13 * u - 13 * (r * u) - 20 * s := by grind
  exact ⟨dec.mpr (by grind), hy⟩

/-- At the table's no-policy point, storage decreases more slowly than
(63/220) r times the proportional increase in innovation labor. -/
private theorem table_slope_bound (hi : Table1 r s j u v)
    (h : Response (2/5) (13/20) 1 (5/2) r s j u v x y t z)
    (hx : x < 0) (hy : 0 < y) : 0 < 220 * x + 63 * (r * y) := by
  let D := s * v + 5 * s * s - (169/1000) * r * (1 - r)
  let L := u * D + v * s * s
  obtain ⟨low, high, hu, _⟩ := table_bounds hi
  have hs := hi.spos
  have hr := hi.rpos
  have hr' := hi.rlow
  have hrY := OrderedRing.mul_pos hr hy
  have hL : 22 < 100 * L := by
    have eq : 1000 * D = 390 + 2500 * (s * s) + 91 * r + 169 * (r * r) := by
      unfold D
      have := hi.storage
      grind
    have hd : 2 < 3 * D := by
      have := OrderedRing.mul_lt_mul_of_pos_right low hs
      have := OrderedRing.mul_pos hr hr
      grind
    have := OrderedRing.mul_lt_mul_of_pos_left hd hi.upos
    have := OrderedRing.mul_pos (OrderedRing.mul_pos hi.ratio hs) hs
    have hl : L = (u * D) + (v * s * s) := rfl
    grind
  have budget : 1000 * (L * x) + 1000 * (v * s * j * y) =
      91 * (u * r * (1 - r) * y) := by
    have st := h.storage
    rw [h.entry] at st
    have := congrArg (fun n => u * n) st
    have := congrArg (fun n => s * n) h.production
    unfold L D
    grind
  have pos := OrderedRing.mul_pos (OrderedRing.mul_pos (OrderedRing.mul_pos hi.upos hr)
    (show 0 < 1 - r by grind)) hy
  have bound : 1000 * (v * s * j * y) < 63 * (r * y) := by
    have re : 1000 * (v * s * j * y) = 140 * (s * (r * y)) := by
      have := congrArg (fun n => s * y * n) hi.innovation
      grind
    have := OrderedRing.mul_lt_mul_of_pos_right high hrY
    grind
  have := OrderedRing.mul_lt_mul_of_pos_right hL (show 0 < -x by grind)
  grind

/-- Table 1 at τ=0. Given the interior conditions and the chain rules,
a marginal subsidy raises welfare despite lowering data sharing. -/
theorem table_welfare (hi : Table1 r s j u v) (entry : TableEntry r s j)
    (h : Response (2/5) (13/20) 1 (5/2) r s j u v x y t z)
    (hw : WelfareSlope (39/100) (21/100) (2/5) (3/5) (79/60) (13/20)
      r (5/2) s j u x y dW) :
    x < 0 ∧ 0 < y ∧ 0 < dW := by
  obtain ⟨hx, hy⟩ := table_sharing hi entry h
  have slope := table_slope_bound hi h hx hy
  have eq : 1200 * dW = (507 * r + 2000 * (s * s)) * x + 273 * (r * y) := by
    have := welfare_identity hi hw
    grind
  have hbound : 507 * r + 2000 * (s * s) < 912 := by
    have upper := (table_bounds hi).2.1
    have := OrderedRing.mul_lt_mul_of_pos_right upper hi.spos
    have := hi.rlow
    grind
  have := OrderedRing.mul_lt_mul_of_pos_right hbound (show 0 < -x by grind)
  have := OrderedRing.mul_pos hi.rpos hy
  exact ⟨hx, hy, by grind⟩

end EconSpec.Fiscal
#print axioms EconSpec.Fiscal.settlement
#print axioms EconSpec.Fiscal.ownership
#print axioms EconSpec.Fiscal.budget_identity
#print axioms EconSpec.Fiscal.balanced_budget
#print axioms EconSpec.Fiscal.zero_accounts
#print axioms EconSpec.Fiscal.zero_focs
#print axioms EconSpec.Fiscal.aggregate_to_focs
#print axioms EconSpec.Fiscal.sharing_direction
#print axioms EconSpec.Fiscal.downward_crossing
#print axioms EconSpec.Fiscal.welfare_identity
#print axioms EconSpec.Fiscal.welfare_direction
#print axioms EconSpec.Fiscal.table_sharing
#print axioms EconSpec.Fiscal.table_welfare
