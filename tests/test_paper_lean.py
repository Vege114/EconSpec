"""Exact cross-checks for the rounded values and the paper-specific Lean theorems."""

import subprocess
import unittest
from fractions import Fraction

from econspec.proof import _audit, lean_executable
from econspec.resources import bundled_dir

LEAN = lean_executable()
HALF_UNIT = Fraction(1, 20000)


class RoundingTests(unittest.TestCase):
    def test_table2_planner_upper_endpoints_force_another_share(self):
        d = Fraction("2.4336") + HALF_UNIT
        K = Fraction("2.5663") + HALF_UNIT
        chi = Fraction("0.20")
        s = chi * d
        self.assertEqual(s + chi * K, 1)
        k = 1 - (Fraction("0.65") - s) / (Fraction("0.10") * d * d * (1 - s))
        self.assertEqual(k, Fraction(56288790302783, 121596790302783))
        self.assertGreater(k, Fraction("0.4628") + HALF_UNIT)

    def test_table3_mixed_necessary_condition_separates_whole_intervals(self):
        k_min = Fraction("0.3932") - HALF_UNIT
        n_min = Fraction("1.1114") - HALF_UNIT
        n_max = Fraction("1.1114") + HALF_UNIT
        self.assertGreater(60 * k_min + 61 * k_min * n_min, 40 * n_max)


# Positive control for the two equations in isolation. At the printed ΔN a
# different κ and ψ work, so the rejection is specific to the rounding box.
_CONTROLS = """
open EconSpec.DataCompute

-- η₁ = η₂ = 1/2, γ = 3, χs = χc = 1/2. The two ratios s/t are
-- 9/2 and 2. This affine map agrees with √(2x) at both evaluations.
def testTech (x : Rat) : Rat := (2 * x + 6) * (1 / 5)

theorem zero_witness : (1 / 9 : Rat) < 1 / 4 ∧ (1 / 2 : Rat) = 1 / 2 := by
  have hM : ZeroCost 1 (1/2) (1/2) testTech (1 / (3 - 1)) (1/9) (1/2) (1/9) (1/3) := by
    constructor <;> decide +kernel
  have hP : ZeroCost 1 (1/2) (1/2) testTech (3 / (3 - 1) - (1 - 1/2))
      (1/4) (1/2) (1/4) (1/2) := by
    constructor <;> decide +kernel
  have hG : ∀ a b : Rat, 0 < a → a ≤ b → testTech a ≤ testTech b := by
    intro a b _ hab
    unfold testTech
    apply Rat.mul_le_mul_of_nonneg_right
    · grind
    · decide +kernel
  have h := zero_privacy 1 (1/2) (1/2) 3 _ _ _ _ _ _ _ _ testTech
    (by decide +kernel) (by decide +kernel) (by decide +kernel)
    (by decide +kernel) (by decide +kernel) hG hM hP
  exact ⟨h.1, h.2.2.2.mpr rfl⟩

#print axioms zero_witness

theorem mixed_witness :
    MixedFOCs (1 / (5 / 2)) (13 / 20) (13 / 20) 1
      (222280 / 638977 : Rat) (11114 / 10000) (222280 / 416697) := by
  unfold MixedFOCs
  decide +kernel

theorem impossible_with_printed_n (k ψ : Rat) (h : Rounds4 k 3932) :
    ¬ MixedFOCs (1 / (5 / 2)) (13 / 20) (13 / 20) 1 k (11114 / 10000) ψ :=
  mixed_incompatible _ _ _ h (by unfold Rounds4; decide +kernel)

#print axioms mixed_witness
#print axioms impossible_with_printed_n
"""


@unittest.skipUnless(LEAN, "Install Lean 4.24.0 for the paper consistency proofs.")
class PaperKernelTests(unittest.TestCase):
    def test_proofs_and_rational_controls(self):
        formal = bundled_dir("formal")
        source = (formal / "DataCompute.lean").read_text(encoding="utf-8")
        run = subprocess.run(
            [LEAN, "--stdin"],
            cwd=formal,
            input=source + _CONTROLS,
            text=True,
            capture_output=True,
            check=False,
            timeout=90,
        )
        output = run.stdout + run.stderr
        self.assertEqual(run.returncode, 0, output)
        self.assertNotIn("sorry", output)
        for name in (
            "EconSpec.DataCompute.gamma_gap",
            "EconSpec.DataCompute.zero_privacy",
            "zero_witness",
            "EconSpec.DataCompute.planner_incompatible",
            "EconSpec.DataCompute.mixed_incompatible",
            "mixed_witness",
            "impossible_with_printed_n",
        ):
            with self.subTest(theorem=name):
                _audit(output, name)  # Rejects missing reports and nonstandard axioms.
