import Std

/-!
# Data and compute, the zero-cost allocation and consistency checks

Xie, Wei and Li (2026), pp. 42–44, 46, 49 and Appendix II (III-2).

We compare two interior allocations and test necessary conditions for
the printed values. We work over an arbitrary ordered
field. There is no floating-point arithmetic, numerical solver or imported
data in the proofs. The table values enter as hypotheses on closed intervals.
-/

namespace EconSpec.DataCompute
open Lean.Grind

variable {R : Type u} [Field R]

/-- Equations (15)–(18) when both data elasticities equal η.
Here s = L_s, k = κ_c2, t = φ / χ_s². Write r = ΔN / (N + ΔN).
For planning (a,b) = (Γ r, 1). For the market (a,b) = (r/γ, 1 − 1/γ). -/
def EqualElasticityFOCs (a b η t s k : R) : Prop :=
  a * η / s + b * η / s =
    t * s + a * (1 - η) / (1 - s) + b * (1 - η) / (1 - s) ∧
  a * (1 - η) / k = b * (1 - η) / (1 - k)

/-- Eliminate the innovation term a, leaving a condition on s and k. -/
theorem equal_eta (a b η t s k : R)
    (hs : s ≠ 0) (hs' : 1 - s ≠ 0) (hk : k ≠ 0) (hk' : 1 - k ≠ 0) (he : 1 - η ≠ 0)
    (h : EqualElasticityFOCs a b η t s k) :
    b * (η - s) = t * s * s * (1 - s) * (1 - k) := by
  obtain ⟨hl, hc⟩ := h
  have labor : (a + b) * (η - s) = t * s * s * (1 - s) := by
    simp only [Field.div_eq_mul_inv] at hl
    have := Field.mul_inv_cancel hs
    have := Field.mul_inv_cancel hs'
    grind
  have share : (a + b) * (1 - k) = b := by
    simp only [Field.div_eq_mul_inv] at hc
    have := Field.mul_inv_cancel hk
    have := Field.mul_inv_cancel hk'
    have := Field.mul_inv_cancel he
    grind
  grind

/-- Appendix II, mixed resale case (2), second and third equations.
q = 1/γ, n = ΔN, k = κ_c2, ψ = ψ₂. P is the profit share in (A.2). -/
def MixedFOCs (q η₁ η₂ N k n ψ : R) : Prop :=
  let P := q + (1 - q) * η₁ * ψ
  (1 - q) * (1 - η₁) / (1 - k) = n / (N + n) * (P * (1 - η₂)) / k ∧
  (1 - q) * η₁ * (N + n) * ψ = P * η₂ * n

/-- Eliminate P and ψ without imposing any bound on ψ. -/
theorem eliminate_resale (q η₁ η₂ N k n ψ : R)
    (hk : k ≠ 0) (hk' : 1 - k ≠ 0) (hn : N + n ≠ 0)
    (hm : MixedFOCs q η₁ η₂ N k n ψ) :
    (1 - q) * (1 - η₁) * k * (N + (1 - η₂) * n) = q * n * (1 - η₂) * (1 - k) := by
  let P := q + (1 - q) * η₁ * ψ
  obtain ⟨hc, hd⟩ := hm
  have compute : (1 - q) * (1 - η₁) * k * (N + n) = n * P * (1 - η₂) * (1 - k) := by
    unfold P
    simp only [Field.div_eq_mul_inv] at hc
    have := Field.mul_inv_cancel hk
    have := Field.mul_inv_cancel hk'
    have := Field.mul_inv_cancel hn
    grind
  have data : P * (N + (1 - η₂) * n) = q * (N + n) := by
    unfold P
    grind
  have := Field.mul_inv_cancel hn
  grind

variable [LE R] [LT R] [Std.IsLinearOrder R] [Std.LawfulOrderLT R] [OrderedRing R]

/-- The closed half-unit interval around the printed value z / 10000.
Allow both endpoints, so the choice of tie-breaking rule cannot matter. -/
def Rounds4 (x z : R) : Prop :=
  z * 10 - 5 ≤ 100000 * x ∧ 100000 * x ≤ z * 10 + 5

/-- The coefficient below (14) always exceeds the proposed cutoff for η₁ > 0. -/
theorem gamma_gap (γ η₁ : R) (hg : 1 < γ) (he : 0 < η₁) :
    γ / (γ - 1) - (1 - η₁) = 1 / (γ - 1) + η₁ ∧
    1 / (γ - 1) < γ / (γ - 1) - (1 - η₁) := by
  have := Field.mul_inv_cancel (show γ - 1 ≠ 0 by grind)
  simp only [Field.div_eq_mul_inv]
  grind

/-- Table 2, planner column. The labor constraint leaves only the two
upper rounding endpoints for d and K. Those force k above its upper bound.
The conclusion concerns joint rounding, not the existence of an optimum. -/
theorem planner_incompatible (a s d K k : R)
    (hd : Rounds4 d 24336) (hK : Rounds4 K 25663) (hk : Rounds4 k 4628)
    (hL : s = (1 / 5) * d) (hC : 1 - s = (1 / 5) * K) :
    ¬ EqualElasticityFOCs a 1 (13 / 20) ((1 / 10) / ((1 / 5) * (1 / 5))) s k := by
  intro h
  unfold Rounds4 at hd hK hk
  have : d = 5 * s := by grind
  have : K = 5 * (1 - s) := by grind
  have hp : s = 48673 / 100000 := by grind
  have eq := equal_eta _ _ _ _ _ _ (by grind) (by grind) (by grind) (by grind) (by grind) h
  rw [hp] at eq
  have : 121596790302783 * k = 56288790302783 := by grind
  grind

/-- Specialize the mixed branch to γ = 2.5, η₁ = η₂ = 0.65, N = 1. -/
theorem mixed_relation (k n ψ : R)
    (hk : 0 < k) (hk' : k < 1) (hn : 0 ≤ n)
    (hm : MixedFOCs (1 / (5 / 2)) (13 / 20) (13 / 20) 1 k n ψ) :
    60 * k + 61 * k * n = 40 * n := by
  have := eliminate_resale _ _ _ _ _ _ _ (by grind) (by grind) (by grind) hm
  grind

/-- Table 3, mixed resale column. Even k*n ≥ k suffices to separate the sides. -/
theorem mixed_incompatible (k n ψ : R)
    (hk : Rounds4 k 3932) (hn : Rounds4 n 11114) :
    ¬ MixedFOCs (1 / (5 / 2)) (13 / 20) (13 / 20) 1 k n ψ := by
  intro hm
  unfold Rounds4 at hk hn
  have eq := mixed_relation k n ψ (by grind) (by grind) (by grind) hm
  have h := OrderedRing.mul_le_mul_of_nonneg_left (show 1 ≤ n by grind) (show 0 ≤ k by grind)
  rw [Semiring.mul_one] at h
  grind

/-- Equations (15)–(18) at zero privacy cost, divided by b + a r.
Here t = a r / (b + a r), v = a/b, s = L_s, k = κ_c2, n = ΔN.
The common innovation technology has form n = t G(s/t), where
G(x) = N^θ (x / χ_s)^η₂ ((1-η₂)/χ_c)^(1-η₂) for the paper's model.
We only require G to be nondecreasing at positive arguments. -/
structure ZeroCost (N η₁ η₂ : R) (G : R → R) (v t s k n : R) : Prop where
  t0 : 0 < t
  t1 : t < 1
  s0 : 0 < s
  s1 : s < 1
  k0 : 0 < k
  k1 : k < 1
  entry : 0 < n
  weight : t * (N + n) = v * (1 - t) * n
  labor : (t * η₂ + (1 - t) * η₁) / s =
          (t * (1 - η₂) + (1 - t) * (1 - η₁)) / (1 - s)
  compute : t * (1 - η₂) / k = (1 - t) * (1 - η₁) / (1 - k)
  technology : n = t * G (s / t)

private theorem simplify_zero {N x y v t s k n : R} {G : R → R}
    (h : ZeroCost N x y G v t s k n) :
    s = x + t * (y - x) ∧ k * (1 - s) = t * (1 - y) ∧
    0 < G (s / t) ∧ (v * (1 - t) - t) * G (s / t) = N := by
  have labor := h.labor
  have comp := h.compute
  have hs0 := h.s0
  have hs1 := h.s1
  have hk0 := h.k0
  have hk1 := h.k1
  have ht := h.t0
  have hs : s = x + t * (y - x) := by
    simp only [Field.div_eq_mul_inv] at labor
    have := Field.mul_inv_cancel (show s ≠ 0 by grind)
    have := Field.mul_inv_cancel (show 1 - s ≠ 0 by grind)
    grind
  have hk : k * (1 - s) = t * (1 - y) := by
    simp only [Field.div_eq_mul_inv] at comp
    have := Field.mul_inv_cancel (show k ≠ 0 by grind)
    have := Field.mul_inv_cancel (show 1 - k ≠ 0 by grind)
    grind
  have hp : 0 < G (s / t) := by
    have p := h.entry
    rw [h.technology] at p
    have := OrderedRing.mul_pos_iff.mp p
    grind
  refine ⟨hs, hk, hp, ?_⟩
  have eq := h.weight
  rw [h.technology] at eq
  have := Field.mul_inv_cancel (show t ≠ 0 by grind)
  grind

private theorem compare_weights {N x y u v t w s d k l n m : R} {G : R → R}
    (hN : 0 < N) (hx : 0 < x) (hu : 0 < u) (hvu : u < v)
    (hG : ∀ a b : R, 0 < a → a ≤ b → G a ≤ G b)
    (hm : ZeroCost N x y G u t s k n) (hp : ZeroCost N x y G v w d l m) : t < w := by
  obtain ⟨hs, _, gm, em⟩ := simplify_zero hm
  obtain ⟨hd, _, gp, ep⟩ := simplify_zero hp
  have ht := hm.t0
  have hw := hp.t0
  have ht1 := hm.t1
  have hs0 := hm.s0
  apply Classical.byContradiction
  intro h
  have hm' : 0 < u * (1 - t) - t := by
    have ha : 0 < (u * (1 - t) - t) * G (s / t) := by rw [em]; exact hN
    have := OrderedRing.mul_pos_iff.mp ha
    grind
  have gt : u * (1 - t) - t < v * (1 - w) - w := by
    have := OrderedRing.mul_lt_mul_of_pos_right hvu (show 0 < 1 - w by grind)
    have := OrderedRing.mul_le_mul_of_nonneg_left (show 1 - t ≤ 1 - w by grind)
      (show 0 ≤ u by grind)
    grind
  have mt : t * (s / t) = s := by
    rw [Field.div_eq_mul_inv]
    have := Field.mul_inv_cancel (show t ≠ 0 by grind)
    grind
  have mw : w * (d / w) = d := by
    rw [Field.div_eq_mul_inv]
    have := Field.mul_inv_cancel (show w ≠ 0 by grind)
    grind
  have pos : 0 < s / t := by
    have ha : 0 < t * (s / t) := by rw [mt]; exact hs0
    have := OrderedRing.mul_pos_iff.mp ha
    grind
  have cmp : s / t ≤ d / w := by
    apply Classical.byContradiction
    intro hn
    have h1 := OrderedRing.mul_lt_mul_of_pos_left (show d / w < s / t by grind)
      (OrderedRing.mul_pos ht hw)
    have h2 := OrderedRing.mul_le_mul_of_nonneg_right (show w ≤ t by grind)
      (show 0 ≤ x by grind)
    have : t * w * (d / w) = t * d := by grind
    have : t * w * (s / t) = w * s := by grind
    have identity : w * s - t * d = w * x - t * x := by rw [hs, hd]; grind
    have : w * s ≤ t * d := by
      grind
    grind
  have h1 := OrderedRing.mul_le_mul_of_nonneg_left (hG _ _ pos cmp)
    (show 0 ≤ u * (1 - t) - t by grind)
  have h2 := OrderedRing.mul_lt_mul_of_pos_right gt gp
  grind

/-- Equation (20). An economy with the smaller normalized innovation weight
allocates less of its compute to innovation. Its storage (and data) bias
has the sign of η₁ − η₂. Both allocations use the same technology and costs. -/
private theorem compare_allocations (N x y u v t w s d k l n m : R) (G : R → R)
    (hN : 0 < N) (hx : 0 < x) (hx' : x < 1) (hy' : y < 1)
    (hu : 0 < u) (hvu : u < v)
    (hG : ∀ a b : R, 0 < a → a ≤ b → G a ≤ G b)
    (hm : ZeroCost N x y G u t s k n) (hp : ZeroCost N x y G v w d l m) :
    k < l ∧ (d < s ↔ y < x) ∧ (s < d ↔ x < y) ∧ (s = d ↔ x = y) := by
  have ht := compare_weights hN hx hu hvu hG hm hp
  obtain ⟨hs, hk, _, _⟩ := simplify_zero hm
  obtain ⟨hd, hl, _, _⟩ := simplify_zero hp
  have hs1 := hm.s1
  have hd1 := hp.s1
  have ht' : 0 < w - t := by grind
  have gain := OrderedRing.mul_pos ht'
    (OrderedRing.mul_pos (show 0 < 1 - x by grind) (show 0 < 1 - y by grind))
  have scale := OrderedRing.mul_pos (show 0 < 1 - s by grind) (show 0 < 1 - d by grind)
  have id : (l - k) * ((1 - s) * (1 - d)) = (w - t) * ((1 - x) * (1 - y)) := by
    have : k * (1 - s) * (1 - d) = t * (1 - y) * (1 - d) := by rw [hk]
    have : l * (1 - d) * (1 - s) = w * (1 - y) * (1 - s) := by rw [hl]
    grind
  rw [← id] at gain
  have inc := OrderedRing.mul_pos_iff.mp gain
  have nn : s - d = (w - t) * (x - y) := by grind
  by_cases h : x < y
  · have := OrderedRing.mul_neg_of_pos_of_neg ht' (show x - y < 0 by grind)
    grind
  by_cases h' : y < x
  · have := OrderedRing.mul_pos ht' (show 0 < x - y by grind)
    grind
  have eq : x = y := by grind
  rw [eq] at nn
  have : s = d := by grind
  grind

/-- Specialization to the innovation weights in equations (15)–(18).
M denotes market, P denotes planner. Given two interior solutions, no numerical calibration is needed. -/
theorem zero_privacy (N η₁ η₂ γ tM tP sM sP κM κP nM nP : R) (G : R → R)
    (hN : 0 < N) (hg : 1 < γ) (he : 0 < η₁) (he' : η₁ < 1) (hf : η₂ < 1)
    (hG : ∀ a b : R, 0 < a → a ≤ b → G a ≤ G b)
    (hm : ZeroCost N η₁ η₂ G (1 / (γ - 1)) tM sM κM nM)
    (hp : ZeroCost N η₁ η₂ G (γ / (γ - 1) - (1 - η₁)) tP sP κP nP) :
    κM < κP ∧ (sP < sM ↔ η₂ < η₁) ∧ (sM < sP ↔ η₁ < η₂) ∧ (sM = sP ↔ η₁ = η₂) := by
  have positive : 0 < 1 / (γ - 1) := by
    rw [Field.div_eq_mul_inv]
    have p : 0 < (γ - 1) * (γ - 1)⁻¹ := by
      rw [Field.mul_inv_cancel (show γ - 1 ≠ 0 by grind)]
      grind
    have := OrderedRing.mul_pos_iff.mp p
    grind
  exact compare_allocations _ _ _ _ _ _ _ _ _ _ _ _ _ G hN he he' hf
    positive (gamma_gap γ η₁ hg he).2 hG hm hp

end EconSpec.DataCompute

#print axioms EconSpec.DataCompute.gamma_gap
#print axioms EconSpec.DataCompute.zero_privacy
#print axioms EconSpec.DataCompute.planner_incompatible
#print axioms EconSpec.DataCompute.mixed_incompatible
