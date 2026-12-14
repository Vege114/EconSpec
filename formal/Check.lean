import EconSpec

/-! Small instances exercising the same certificate interface as the Python exporter. -/
open EconSpec

namespace Regression

def exampleModel : Economy := ⟨⟨7 / 10, 5, 5⟩, ⟨3 / 10, 5, 5⟩⟩

theorem benchmark : exampleModel.Certificate 2 1 (29 / 25) :=
  certify exampleModel 2 1 (29 / 25) (by decide +kernel) (by decide +kernel)
    (by decide +kernel) (by decide +kernel)

example : (exampleModel.transfer 2).UniqueEquilibrium (29 / 25) :=
  benchmark.equilibrium_after

example : (1 : Rat) < 29 / 25 := (benchmark.increases (by decide +kernel)).mpr (by decide +kernel)

-- An actual counterexample to "a positive gift always raises the relative price".
theorem reversal : ∃ (e : Economy) (τ p q : Rat), e.Certificate τ p q ∧ 0 < τ ∧ q < p := by
  refine ⟨⟨⟨3 / 10, 5, 5⟩, ⟨7 / 10, 5, 5⟩⟩, 2, 1, 21 / 25, ?_, ?_, ?_⟩
  · apply certify <;> decide +kernel
  · decide +kernel
  · decide +kernel

-- Equal shares and B's entire endowment in y transferred. B retains x.
example : Economy.Certificate ⟨⟨1 / 2, 5, 5⟩, ⟨1 / 2, 5, 5⟩⟩ 5 1 1 := by
  apply certify <;> decide +kernel

example : exampleModel.Certificate 0 1 1 := by apply certify <;> decide +kernel
example : exampleModel.Certificate (2 / 3) 1 (79 / 75) := by apply certify <;> decide +kernel

-- Wrong price, negative gift, overspending, and complete loss of wealth.
example : (exampleModel.transfer 2).price ≠ 28 / 25 := by decide +kernel
example : ¬ exampleModel.Feasible (-1) := by decide +kernel
example : ¬ exampleModel.Feasible 6 := by decide +kernel
example : ¬ Economy.Feasible ⟨⟨1 / 2, 5, 0⟩, ⟨1 / 2, 0, 5⟩⟩ 5 := by decide +kernel
example : ¬ Economy.Valid ⟨⟨0, 1, 1⟩, ⟨1 / 2, 1, 1⟩⟩ := by decide +kernel
example : ¬ Economy.Valid ⟨⟨1 / 2, 1, 0⟩, ⟨1 / 2, 1, 0⟩⟩ := by decide +kernel

end Regression

#print axioms Regression.benchmark
#print axioms Regression.reversal
