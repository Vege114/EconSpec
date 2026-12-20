"""Stored OLG certificates have explicit limits and separate independent checks."""

import os
import subprocess
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from econspec import SpecError, olg, pension_proof, proof
from econspec.jsonio import MAX_INPUT, decode_json, encode_json

ROOT = Path(__file__).resolve().parents[1]
LEAN = proof.lean_executable()


def model(**changes):
    raw = decode_json((ROOT / "examples/generations.json").read_bytes())
    raw["parameters"].update(
        {"baseline_tax": "1/10", "payroll_tax": "3/20", "alpha": "1/5", **changes}
    )
    return raw


def export(**changes):
    return pension_proof.proof(model(**changes), check=False)


class PensionCertificates(unittest.TestCase):
    def test_exact_calculation_and_export_do_not_run_solver_or_lean(self):
        with (
            patch.object(olg, "solve", side_effect=AssertionError),
            patch.object(olg, "_next_capital", side_effect=AssertionError),
            patch.object(proof, "_check", side_effect=AssertionError),
        ):
            r = export()
        self.assertEqual(r["status"], "unchecked")
        self.assertEqual(r["evidence"]["birth_zero"], "undetermined")
        self.assertEqual(r["binding"]["model"], r["compiled"]["model"])
        self.assertEqual(r["library_source"], (ROOT / "formal/Pension.lean").read_text())
        self.assertNotRegex(
            r["library_source"] + r["source"], r"\b(sorry|axiom|admit|native_decide)\b"
        )
        self.assertEqual(r["toolchain"], "leanprover/lean4:v4.24.0")
        self.assertEqual(r, pension_proof.proof(r["binding"]["model"], check=False))
        data = encode_json(r, pretty=True).encode()
        self.assertLess(len(data), MAX_INPUT)
        self.assertEqual(decode_json(data), r)
        sol = r["solution"]
        self.assertEqual(sol["old_change_per_wage"], "1/16")
        self.assertEqual(sol["initial_old_sign"], "positive")
        self.assertEqual(sol["baseline_per_wage"], "1/8")
        self.assertEqual(sol["policy_per_wage"], "3/16")
        self.assertEqual(sol["birth_zero"]["sign"], "positive")
        self.assertIn("theorem impact_ce", r["source"])
        self.assertIn("theorem products", r["source"])

    def test_rational_product_intervals_enclose_independent_numerical_allocations(self):
        for alpha in ("1/6", "1/5", "1/4", "1/3", "2/7", "5/12"):
            with self.subTest(alpha=alpha):
                bounds = export(alpha=alpha)["solution"]["birth_zero"]
                self.assertEqual(bounds["status"], "separated")
                data = olg.solve(olg.parse(model(alpha=alpha)))["candidate"]
                for label, name in (("baseline", "baseline"), ("reform", "policy")):
                    low, high = map(Fraction, bounds[label]["product"])
                    r = data[name]["path"][0]
                    value = r["young_consumption"] * r["retirement_consumption"]
                    self.assertLess(low, value)
                    self.assertLess(value, high)
                ce = data["comparison"]["cohorts"][0]["consumption_equivalent"]
                self.assertEqual(bounds["sign"], "positive" if ce > 0 else "negative")
        self.assertEqual(export(alpha="1/3")["solution"]["birth_zero"]["sign"], "negative")

    def test_decreasing_rate_and_decimal_resolution(self):
        sol = export(baseline_tax="3/20", payroll_tax="1/10")["solution"]
        self.assertEqual(sol["initial_old_sign"], "negative")
        self.assertEqual(sol["birth_zero"]["sign"], "negative")
        sol = export(baseline_tax="0.50000000000000001", payroll_tax="0.50000000000000002")[
            "solution"
        ]
        self.assertEqual(sol["initial_old_sign"], "positive")
        self.assertEqual(Fraction(sol["old_change_per_wage"]), Fraction(1, 8 * 10**16))
        self.assertEqual(sol["birth_zero"]["reason"], "overlapping_bounds")

    def test_unresolved_first_cohort_does_not_suppress_payg(self):
        for changes, reason in [
            ({"beta": "6/5"}, "requires_equal_weights"),
            ({"alpha": "0.27"}, "degree_limit"),
            ({"payroll_tax": "1/10"}, "equal_rates"),
        ]:
            with self.subTest(reason=reason):
                out = export(**changes)
                self.assertNotIn("theorem impact_ce", out["source"])
                self.assertNotIn("impact_ce", out["binding"]["theorems"])
                self.assertEqual(
                    out["solution"]["birth_zero"],
                    {"status": "unresolved", "sign": None, "reason": reason},
                )
                self.assertIn("theorem funding", out["source"])
                self.assertIn("theorem checked", out["source"])

    def test_extreme_parameters_safely_bound_polynomial_work(self):
        f = pension_proof._isolate
        for x in (Fraction(5, 4), Fraction(1, 2**45), Fraction(2**33)):
            lo, hi = f(lambda y, x=x: y - x)
            self.assertLess(lo, x)
            self.assertGreater(hi, x)
            self.assertLess((hi - lo) / x, Fraction(1, 100000))
        self.assertIsNone(f(lambda y: y + 1))
        self.assertEqual(
            export(alpha="1/99999999999999999")["solution"]["birth_zero"]["reason"], "degree_limit"
        )
        self.assertEqual(export(population_growth="-2/5")["solution"]["population_factor"], "3/5")

    def test_no_injected_fields_or_literals(self):
        for raw in (
            {**model(), "source": "#eval 17"},
            model(beta="1; #eval 17"),
            model(payroll_tax=1),
            model(initial_capital=-1),
        ):
            with self.assertRaises(SpecError):
                pension_proof.proof(raw, check=False)

    def test_audit_checks_toolchain_and_theorems(self):
        for v, output, code in [
            ("4.23.0", "", "lean_version"),
            ("4.24.0", "", "lean_audit"),
            ("4.24.0", "'EconSpec.Pension.payg' depends on axioms: [sorryAx]", "lean_audit"),
        ]:
            calls = [
                subprocess.CompletedProcess([], 0, f"Lean (version {v}, test)", ""),
                subprocess.CompletedProcess([], 0, output, ""),
            ]
            with (
                patch.object(proof, "lean_executable", return_value="lean"),
                patch.object(proof.subprocess, "run", side_effect=calls),
                self.assertRaises(SpecError) as caught,
            ):
                pension_proof.proof(model(), check=True)
            self.assertEqual(caught.exception.code, code)


@unittest.skipUnless(LEAN, "Install Lean 4.24.0 for pension proofs.")
class PensionKernel(unittest.TestCase):
    def test_signed_bands_and_corruptions(self):
        data = pension_proof.proof(model(), check=True)
        self.assertEqual(data["status"], "checked")
        self.assertEqual(data["evidence"]["birth_zero"], "proved_conditional")
        self.assertEqual(set(data["binding"]["theorems"]), set(data["axioms"]))
        self.assertEqual(len(data["axioms"]), 29)
        for deps in data["axioms"].values():
            self.assertLessEqual(set(deps), {"propext", "Classical.choice", "Quot.sound"})
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lean-toolchain").write_text(data["toolchain"] + "\n", encoding="utf-8")
            (root / "Pension.lean").write_text(data["library_source"], encoding="utf-8")

            def run(*args):
                return subprocess.run(
                    [LEAN, *args],
                    cwd=root,
                    env={**os.environ, "LEAN_PATH": tmp},
                    text=True,
                    capture_output=True,
                    timeout=90,
                    check=False,
                )

            compiled = run("-o", "Pension.olean", "Pension.lean")
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            src = data["source"]
            for body in [
                src,
                export(alpha="1/3")["source"],
                export(beta="3/4", payroll_tax="1/10")["source"],
                export(payroll_tax="1/20")["source"],
            ]:
                (root / "Instance.lean").write_text(body, encoding="utf-8")
                checked = run("Instance.lean")
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
            caps = data["solution"]["birth_zero"]
            for before, after in [
                ("(1/10), (3/20)⟩", "(1/10), (1/20)⟩"),
                ("def q : Nat := 5", "def q : Nat := 6"),
                ("(1/16)", "(1/8)"),
                (caps["reform"]["root"][0], "99/100"),
                (caps["baseline"]["product"][1], "14/1"),
            ]:
                self.assertIn(before, src)
                (root / "Bad.lean").write_text(src.replace(before, after), encoding="utf-8")
                failed = run("Bad.lean")
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn("decide", failed.stdout + failed.stderr)
