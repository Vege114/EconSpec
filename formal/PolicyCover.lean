import Std

/-!
# Exact closed-box covers for policy comparisons

All box endpoints, cuts and published enclosures are rational literals.
The quantified point and economic outcomes live in an arbitrary linearly
ordered field. No assumption says that the point is rational or on a grid.
The analytic enclosure at every point of each leaf is an explicit premise.
-/

namespace EconSpec.PolicyCover
open Lean.Grind

/-- A parameter not varied by the partition. The two elasticities, rate
and privacy cost instead appear in each point, possibly as singletons. -/
structure Constants where
  N : Rat
  θ : Rat
  γ : Rat
  χs : Rat
  χc : Rat
  closer : Bool

def Constants.valid (p : Constants) : Bool :=
  decide (0 < p.N ∧ 0 ≤ p.θ ∧ p.θ ≤ 1 ∧ 1 < p.γ ∧ 0 < p.χs ∧ 0 < p.χc)

structure Band where
  lo : Rat
  hi : Rat
  deriving DecidableEq

structure Box where
  e : Band
  f : Band
  rate : Band
  phi : Band
  deriving DecidableEq

def Box.valid (q : Box) : Bool :=
  decide (0 < q.e.lo ∧ q.e.lo < q.e.hi ∧ q.e.hi < 1 ∧
          0 < q.f.lo ∧ q.f.lo < q.f.hi ∧ q.f.hi < 1 ∧
          0 ≤ q.rate.lo ∧ q.rate.lo ≤ q.rate.hi ∧ q.rate.hi < 1 ∧
          0 ≤ q.phi.lo ∧ q.phi.lo ≤ q.phi.hi)

inductive Axis where
  | e | f | rate | phi
  deriving DecidableEq

def Box.read (q : Box) : Axis → Band
  | .e => q.e
  | .f => q.f
  | .rate => q.rate
  | .phi => q.phi

def Box.put (q : Box) (a : Axis) (s : Band) : Box :=
  match a with
  | .e => {q with e := s}
  | .f => {q with f := s}
  | .rate => {q with rate := s}
  | .phi => {q with phi := s}

def Box.left (q : Box) (a : Axis) (v : Rat) := q.put a ⟨(q.read a).lo, v⟩
def Box.right (q : Box) (a : Axis) (v : Rat) := q.put a ⟨v, (q.read a).hi⟩

def Band.width (s : Band) := s.hi - s.lo

/-- Deterministic longest-edge bisection, including the tie-breaking order. -/
def Box.longest (q : Box) : Axis :=
  if q.f.width ≤ q.e.width ∧ q.rate.width ≤ q.e.width ∧ q.phi.width ≤ q.e.width then .e
  else if q.rate.width ≤ q.f.width ∧ q.phi.width ≤ q.f.width then .f
  else if q.phi.width ≤ q.rate.width then .rate else .phi

def Box.cutOK (q : Box) (a : Axis) (v : Rat) : Bool :=
  decide (a = q.longest ∧ (q.read a).lo < v ∧ v < (q.read a).hi ∧
    v + v = (q.read a).lo + (q.read a).hi)

structure Limits where
  welfare : Band
  quantity : Band
  gap : Band
  deriving DecidableEq

def Limits.shared (s : Limits) (closer : Bool) := if closer then s.gap else s.quantity

def Band.encloses (s u : Band) : Bool :=
  decide (s.lo ≤ u.lo ∧ u.lo ≤ u.hi ∧ u.hi ≤ s.hi)

def Limits.encloses (s u : Limits) : Bool :=
  s.welfare.encloses u.welfare && s.quantity.encloses u.quantity && s.gap.encloses u.gap

def tol : Rat := 1 / 10000000000

def Limits.sign (s : Limits) (closer joint : Bool) : Bool :=
  if joint then decide (tol < s.welfare.lo ∧ tol < (s.shared closer).lo)
  else decide (s.welfare.hi < -tol ∨ (s.shared closer).hi < -tol)

inductive Tree where
  | leaf (cell : Box) (bounds : Limits)
  | split (axis : Axis) (cut : Rat) (left right : Tree)

def Tree.count : Tree → Nat
  | .leaf _ _ => 1
  | .split _ _ l r => l.count + r.count

def Band.join (s t : Band) : Band := ⟨min s.lo t.lo, max s.hi t.hi⟩

def Limits.join (s t : Limits) : Limits :=
  ⟨s.welfare.join t.welfare, s.quantity.join t.quantity, s.gap.join t.gap⟩

def Tree.hull : Tree → Limits
  | .leaf _ u => u
  | .split _ _ l r => l.hull.join r.hull

def Tree.has (cell : Box) (bounds : Limits) : Tree → Prop
  | .leaf q u => cell = q ∧ bounds = u
  | .split _ _ l r => l.has cell bounds ∨ r.has cell bounds

/-- Check both complete subtrees against the expected boxes. In particular,
a path cannot skip the other child, change a boundary or duplicate a leaf. -/
def Tree.accept (closer joint : Bool) (published : Limits) (q : Box) : Tree → Bool
  | .leaf cell u =>
    decide (cell = q) && published.encloses u && u.sign closer joint
  | .split a v l r =>
    q.cutOK a v && l.accept closer joint published (q.left a v) &&
      r.accept closer joint published (q.right a v)

variable {R : Type u} [Field R] [LE R] [LT R] [Std.IsLinearOrder R]
  [Std.LawfulOrderLT R] [OrderedRing R]

/-- Interpret rational endpoints in the same ordered space as the point.
Only preservation of order and zero is used by the coverage argument. -/
structure Embed (R : Type u) [LE R] [LT R] [OfNat R 0] where
  val : Rat → R
  le : ∀ a b : Rat, a ≤ b → val a ≤ val b
  lt : ∀ a b : Rat, a < b → val a < val b
  zero : val 0 = 0

structure Point (R : Type u) where
  e : R
  f : R
  rate : R
  phi : R

def Band.inside (s : Band) (i : Embed R) (x : R) : Prop :=
  i.val s.lo ≤ x ∧ x ≤ i.val s.hi

def Box.inside (q : Box) (i : Embed R) (x : Point R) : Prop :=
  q.e.inside i x.e ∧ q.f.inside i x.f ∧ q.rate.inside i x.rate ∧ q.phi.inside i x.phi

theorem closed_split (q : Box) (a : Axis) (v : Rat) (i : Embed R) (x : Point R)
    (ok : q.cutOK a v = true) :
    q.inside i x ↔ (q.left a v).inside i x ∨ (q.right a v).inside i x := by
  simp only [Box.cutOK, decide_eq_true_eq] at ok
  have lower := i.lt _ _ ok.2.1
  have upper := i.lt _ _ ok.2.2.1
  cases a <;>
    simp only [Box.left, Box.right, Box.put, Box.read, Box.inside, Band.inside] at * <;>
    grind

variable {q cell : Box} {s u : Limits} {closer joint : Bool} {t : Tree}

/-- Equality of the union of *closed* leaves and the requested domain.
The reverse implication gives containment of each leaf in the root. -/
theorem coverage (ok : t.accept closer joint s q = true) (i : Embed R) (x : Point R) :
    q.inside i x ↔ ∃ c b, t.has c b ∧ c.inside i x := by
  induction t generalizing q with
  | leaf c b =>
    simp only [Tree.accept, Bool.and_eq_true, decide_eq_true_eq] at ok
    rw [← ok.1.1]
    constructor
    · exact fun h => ⟨c, b, ⟨rfl, rfl⟩, h⟩
    · rintro ⟨d, _, hd, hx⟩
      rw [← hd.1]
      exact hx
  | split a v l r ihl ihr =>
    simp only [Tree.accept, Bool.and_eq_true] at ok
    rw [closed_split q a v i x ok.1.1, ihl ok.1.2, ihr ok.2]
    constructor
    · rintro (⟨c,b,h,hx⟩ | ⟨c,b,h,hx⟩)
      · exact ⟨c,b,Or.inl h,hx⟩
      · exact ⟨c,b,Or.inr h,hx⟩
    · rintro ⟨c,b,h,hx⟩
      cases h with
      | inl hl => exact Or.inl ⟨c,b,hl,hx⟩
      | inr hr => exact Or.inr ⟨c,b,hr,hx⟩

/-- Relative interiors keep the fixed rate and privacy coordinates. -/
def Band.inner (s : Band) (i : Embed R) (x : R) : Prop :=
  s.inside i x ∧ (s.lo < s.hi → i.val s.lo < x ∧ x < i.val s.hi)

def Box.inner (q : Box) (i : Embed R) (x : Point R) : Prop :=
  q.e.inner i x.e ∧ q.f.inner i x.f ∧ q.rate.inner i x.rate ∧ q.phi.inner i x.phi

def Point.read (x : Point R) : Axis → R
  | .e => x.e
  | .f => x.f
  | .rate => x.rate
  | .phi => x.phi

private theorem separate_band (s : Band) (v : Rat) (i : Embed R) (x : R)
    (lo : s.lo < v) (hi : v < s.hi) :
    ((Band.mk s.lo v).inner i x → s.inner i x ∧ ¬ (Band.mk v s.hi).inside i x) ∧
    ((Band.mk v s.hi).inner i x → s.inner i x ∧ ¬ (Band.mk s.lo v).inside i x) := by
  have lower := i.lt _ _ lo
  have upper := i.lt _ _ hi
  constructor
  · intro h
    have strict : i.val s.lo < x ∧ x < i.val v := h.2 lo
    exact ⟨⟨by unfold Band.inside; grind, fun _ => by grind⟩, fun hn => by
      have : i.val v ≤ x := hn.1
      grind⟩
  · intro h
    have strict : i.val v < x ∧ x < i.val s.hi := h.2 hi
    exact ⟨⟨by unfold Band.inside; grind, fun _ => by grind⟩, fun hn => by
      have : x ≤ i.val v := hn.2
      grind⟩

private theorem separate (q : Box) (a : Axis) (v : Rat) (i : Embed R) (x : Point R)
    (ok : q.cutOK a v = true) :
    ((q.left a v).inner i x → q.inner i x ∧ ¬ (q.right a v).inside i x) ∧
    ((q.right a v).inner i x → q.inner i x ∧ ¬ (q.left a v).inside i x) := by
  simp only [Box.cutOK, decide_eq_true_eq] at ok
  have sides := separate_band (q.read a) v i (x.read a) ok.2.1 ok.2.2.1
  cases a <;> constructor <;> intro h <;>
    simp only [Box.left, Box.right, Box.put, Box.read, Box.inside, Box.inner, Point.read] at * <;>
    grind

theorem inner_subset (ok : t.accept closer joint s q = true) (h : t.has cell u)
    {i : Embed R} {x : Point R} (hx : cell.inner i x) : q.inner i x := by
  induction t generalizing q with
  | leaf c b =>
    simp only [Tree.accept, Bool.and_eq_true, decide_eq_true_eq] at ok
    rw [← ok.1.1, ← h.1]
    exact hx
  | split a v l r ihl ihr =>
    simp only [Tree.accept, Bool.and_eq_true] at ok
    have sides := separate q a v i x ok.1.1
    cases h with
    | inl hl => exact (sides.1 (ihl ok.1.2 hl)).1
    | inr hr => exact (sides.2 (ihr ok.2 hr)).1

/-- An interior point of one leaf belongs to no distinct closed leaf. -/
theorem disjoint_interiors {other : Box} {w : Limits}
    (ok : t.accept closer joint s q = true) (h₁ : t.has cell u) (h₂ : t.has other w)
    {i : Embed R} {x : Point R} (hx : cell.inner i x) (hy : other.inside i x) :
    cell = other ∧ u = w := by
  induction t generalizing q with
  | leaf c b =>
    simp only [Tree.has] at h₁ h₂
    exact ⟨h₁.1.trans h₂.1.symm, h₁.2.trans h₂.2.symm⟩
  | split a v l r ihl ihr =>
    simp only [Tree.accept, Bool.and_eq_true] at ok
    have sides := separate q a v i x ok.1.1
    cases h₁ with
    | inl hl =>
      cases h₂ with
      | inl h => exact ihl ok.1.2 hl h
      | inr h =>
        have notRight := (sides.1 (inner_subset ok.1.2 hl hx)).2
        exact False.elim (notRight ((coverage ok.2 i x).mpr ⟨other,w,h,hy⟩))
    | inr hr =>
      cases h₂ with
      | inr h => exact ihr ok.2 hr h
      | inl h =>
        have notLeft := (sides.2 (inner_subset ok.2 hr hx)).2
        exact False.elim (notLeft ((coverage ok.1.2 i x).mpr ⟨other,w,h,hy⟩))

theorem leaf_checks (ok : t.accept closer joint s q = true) (h : t.has cell u) :
    s.encloses u = true ∧ u.sign closer joint = true := by
  induction t generalizing q with
  | leaf c b =>
    simp only [Tree.has] at h
    simp only [Tree.accept, Bool.and_eq_true] at ok
    rw [h.2]
    exact ⟨ok.1.2, ok.2⟩
  | split a v l r ihl ihr =>
    simp only [Tree.accept, Bool.and_eq_true] at ok
    exact Or.elim h (ihl ok.1.2) (ihr ok.2)

structure Outcome (R : Type u) where
  W₀ : R
  W₁ : R
  d₀ : R
  d₁ : R
  planner : R

def Outcome.welfare (y : Outcome R) := y.W₁ - y.W₀
def Outcome.quantity (y : Outcome R) := y.d₁ - y.d₀

noncomputable def magnitude (x : R) := by
  classical
  exact if x < 0 then -x else x

noncomputable def Outcome.gap (y : Outcome R) :=
  magnitude (y.d₀ - y.planner) - magnitude (y.d₁ - y.planner)

noncomputable def Outcome.shared (y : Outcome R) (useGap : Bool) :=
  if useGap then y.gap else y.quantity

def Limits.inside (s : Limits) (i : Embed R) (y : Outcome R) : Prop :=
  s.welfare.inside i y.welfare ∧ s.quantity.inside i y.quantity ∧ s.gap.inside i y.gap

/-- This premise requires uniform estimates, not estimates at a corner or
representative point. It is the boundary between the analytic work and Lean. -/
def Estimates (t : Tree) (p : Constants) (i : Embed R) (solve : Constants → Point R → Outcome R) :=
  ∀ c u, t.has c u → ∀ x, c.inside i x → u.inside i (solve p x)

def Decision (i : Embed R) (closer joint : Bool) (y : Outcome R) : Prop :=
  if joint then
    0 < y.welfare ∧ 0 < y.shared closer ∧
    i.val tol < y.welfare ∧ i.val tol < y.shared closer
  else
    (y.welfare < 0 ∧ y.welfare < i.val (-tol)) ∨
    (y.shared closer < 0 ∧ y.shared closer < i.val (-tol))

theorem band_transfer {inner outer : Band} {i : Embed R} {x : R}
    (inc : outer.encloses inner = true) (hx : inner.inside i x) : outer.inside i x := by
  simp only [Band.encloses, decide_eq_true_eq] at inc
  have := i.le _ _ inc.1
  have := i.le _ _ inc.2.2
  unfold Band.inside at *
  grind

theorem leaf_decision {i : Embed R} {y : Outcome R}
    (sign : u.sign closer joint = true) (estimate : u.inside i y) :
    Decision i closer joint y := by
  have work := estimate.1
  have share : (u.shared closer).inside i (y.shared closer) := by
    cases closer
    · exact estimate.2.1
    · exact estimate.2.2
  unfold Band.inside at work share
  have zero := i.zero
  cases joint
  · simp only [Limits.sign, Bool.false_eq_true, if_false, decide_eq_true_eq] at sign
    simp only [Decision, Bool.false_eq_true, if_false]
    have neg := i.lt _ _ (show -tol < 0 by decide +kernel)
    cases sign with
    | inl left =>
      have := i.lt _ _ left
      grind
    | inr right =>
      have := i.lt _ _ right
      grind
  · simp only [Limits.sign, if_true, decide_eq_true_eq] at sign
    simp only [Decision, if_true]
    have pos := i.lt _ _ (show 0 < tol by decide +kernel)
    have := i.lt _ _ sign.1
    have := i.lt _ _ sign.2
    grind

/-- Every point of the closed root belongs to a checked leaf. Under the
local enclosure premise the three reported global bands hold pointwise,
and so does the strict decision, including the failure disjunction. -/
theorem uniform {p : Constants} {i : Embed R} {solve : Constants → Point R → Outcome R}
    (ok : t.accept p.closer joint s q = true)
    (estimates : Estimates t p i solve) (x : Point R) (inside : q.inside i x) :
    s.inside i (solve p x) ∧ Decision i p.closer joint (solve p x) := by
  obtain ⟨c,b,member,hx⟩ := (coverage ok i x).mp inside
  obtain ⟨inc,sign⟩ := leaf_checks ok member
  have bounded := estimates c b member x hx
  simp only [Limits.encloses, Bool.and_eq_true] at inc
  exact ⟨⟨band_transfer inc.1.1 bounded.1, band_transfer inc.1.2 bounded.2.1,
    band_transfer inc.2 bounded.2.2⟩, leaf_decision sign bounded⟩

end EconSpec.PolicyCover
#print axioms EconSpec.PolicyCover.closed_split
#print axioms EconSpec.PolicyCover.coverage
#print axioms EconSpec.PolicyCover.inner_subset
#print axioms EconSpec.PolicyCover.disjoint_interiors
#print axioms EconSpec.PolicyCover.leaf_checks
#print axioms EconSpec.PolicyCover.band_transfer
#print axioms EconSpec.PolicyCover.leaf_decision
#print axioms EconSpec.PolicyCover.uniform
