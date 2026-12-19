"""Balanced growth certificates, exact boundaries, and tamper rejection."""

import os
import subprocess
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from econspec import SpecError, growth_proof, knowledge_growth, proof
from econspec.jsonio import MAX_INPUT, decode_json, encode_json

ROOT = Path(__file__).resolve().parents[1]
LEAN = proof.lean_executable()


def example():
    return decode_json((ROOT / "examples" / "knowledge_growth.json").read_bytes())


def steady(rate="1/2", **kwargs):
    spec = example()
    spec["policy"].update(timing="permanent", rate=rate)
    spec["parameters"].update(
        beta="1/2", alpha="1/2", sigma="3/2", productivity="3/2", depreciation="1/2"
    )
    spec["parameters"].update(kwargs)
    return spec


def facts(raw):
    return growth_proof.proof(raw, check=False)["solution"]


class GrowthProofTests(unittest.TestCase):
    def test_export_is_rational_independent_and_replayable(self):
        with (
            patch.object(proof, "_check", side_effect=AssertionError("unexpected Lean call")),
            patch.object(knowledge_growth, "solve", side_effect=AssertionError("unexpected solve")),
            patch.object(knowledge_growth, "_tail_conditions", side_effect=AssertionError),
        ):
            result = growth_proof.proof(example(), check=False)
        self.assertEqual(result["status"], "unchecked")
        self.assertEqual(result["evidence"]["theorem"], "undetermined")
        self.assertEqual(result["library"], "KnowledgeGrowth")
        self.assertEqual(
            result["library_source"], (ROOT / "formal" / "KnowledgeGrowth.lean").read_text()
        )
        self.assertNotRegex(
            result["library_source"] + result["source"], r"\b(sorry|axiom|admit|native_decide)\b"
        )
        self.assertEqual(result["toolchain"], "leanprover/lean4:v4.24.0")
        self.assertIn("theorem checked", result["source"])
        self.assertIn("theorem growth_cutoff", result["source"])
        self.assertIn("theorem shadow_price", result["source"])
        self.assertEqual(result, growth_proof.proof(result["binding"]["model"], check=False))
        record = encode_json(result, pretty=True).encode()
        self.assertLess(len(record), MAX_INPUT)
        self.assertEqual(decode_json(record), result)
        s = result["solution"]
        self.assertEqual(s["omega"], "23/25")
        self.assertEqual(s["social_return"], "127/100")
        self.assertEqual(s["growth_cutoff"], "-43/146")
        self.assertEqual(s["corrective_rate"], "11/20")
        self.assertEqual(s["corrective"]["replacement_return"], s["social_return"])
        self.assertEqual(s["candidate"], s["baseline"])
        self.assertEqual(s["candidate"]["discounted_return"], "1293/1250")
        self.assertEqual(s["permanent"]["discounted_return"], "678/625")
        self.assertTrue(s["permanent"]["viable_positive_growth"])

    def test_calendar_and_solver_agree(self):
        for timing, start, same in [
            ("temporary", 4, "baseline"),
            ("announced_temporary", 7, "baseline"),
            ("announced", 3, "permanent"),
            ("permanent", 0, "permanent"),
        ]:
            with self.subTest(timing=timing):
                raw = example()
                raw["policy"]["timing"] = timing
                s = facts(raw)
                self.assertEqual(s["tail_start"], start)
                self.assertEqual(s["candidate"], s[same])
                rows = knowledge_growth.solve(knowledge_growth.parse(raw))
                for key in ("baseline", "permanent", "corrective", "candidate"):
                    tail = rows[key]["tail"]
                    self.assertEqual(s[key]["active"], tail["branch"] == "active")
                    self.assertEqual(s[key]["growth_above_one"], tail["growth_factor"] > 1)
                    self.assertEqual(s[key]["positive_consumption"], tail["consumption_ratio"] > 0)
                    self.assertEqual(s[key]["discount_below_one"], tail["discount_ratio"] < 1)
                raw["policy"]["rate"] = 0
                self.assertEqual(facts(raw)["tail_start"], 0)

    def test_net_growth_threshold_with_indistinguishable_binary64_inputs(self):
        rate = Fraction(1, 2)
        step = Fraction(1, 10**35)
        for shift in (-step, 0, step):
            with self.subTest(shift=shift):
                self.assertEqual(float(rate + shift), 0.5)
                s = facts(steady(str(rate + shift)))
                self.assertEqual(s["growth_cutoff"], "1/2")
                self.assertTrue(s["candidate"]["active"])
                self.assertTrue(s["candidate"]["viable"])
                self.assertEqual(s["candidate"]["viable_positive_growth"], shift > 0)
                self.assertEqual(s["candidate"]["discounted_return"] == "1", shift == 0)

    def test_idle_and_no_depreciation_are_not_decline(self):
        for rate, active in [("1/4", False), ("1/2", False), ("3/5", True)]:
            raw = steady(rate, depreciation=0, productivity=1)
            s = facts(raw)
            self.assertEqual(s["candidate"]["active"], active)
            self.assertEqual(s["candidate"]["growth_above_one"], active)
            self.assertTrue(s["candidate"]["viable"])
            rows = knowledge_growth.solve(knowledge_growth.parse(raw))
            self.assertEqual(rows["candidate"]["tail"]["growth_factor"] == 1, not active)
        # A strict return improvement need not raise growth when both regimes are idle.
        self.assertFalse(s["corrective"]["active"])

    def test_full_depreciation_and_zero_consumption_boundary(self):
        raw = steady("3/4", depreciation=1, sigma=1, productivity=4)
        s = facts(raw)
        self.assertEqual(s["candidate"]["discounted_return"], s["social_return"])
        self.assertTrue(s["candidate"]["active"])
        self.assertTrue(s["candidate"]["growth_above_one"])
        self.assertFalse(s["candidate"]["positive_consumption"])
        self.assertFalse(s["candidate"]["viable_positive_growth"])
        self.assertTrue(s["candidate"]["discount_below_one"])
        with self.assertRaises(SpecError) as exc:
            knowledge_growth.solve(knowledge_growth.parse(raw))
        self.assertEqual(exc.exception.code, "nonpositive_consumption")
        raw["policy"]["timing"] = "temporary"
        s = facts(raw)
        self.assertTrue(s["candidate"]["viable"])
        self.assertFalse(s["permanent"]["viable"])
        self.assertTrue(s["corrective"]["viable_positive_growth"])

    def test_discount_equality_and_opposite_sides_of_unit_sigma(self):
        for sigma, output, improving in [("1/2", 8, "2/5"), (2, 1, "3/5")]:
            with self.subTest(sigma=sigma):
                raw = steady(depreciation=1, alpha="1/4", sigma=sigma, productivity=output)
                s = facts(raw)["candidate"]
                self.assertTrue(s["positive_consumption"])
                self.assertFalse(s["discount_below_one"])
                self.assertFalse(s["viable"])
                with self.assertRaises(SpecError) as exc:
                    knowledge_growth.solve(knowledge_growth.parse(raw))
                self.assertEqual(exc.exception.code, "divergent_welfare")
                raw["policy"]["rate"] = improving
                self.assertTrue(facts(raw)["candidate"]["viable"])

    def test_input_validation_and_source_isolation(self):
        for sigma in ("65/64", "1/65", "7/10001"):
            with self.subTest(sigma=sigma), self.assertRaises(SpecError) as ctx:
                facts(steady(sigma=sigma))
            self.assertEqual(ctx.exception.code, "unsupported_proof")
        self.assertEqual(facts(steady(sigma="126/128")), facts(steady(sigma="63/64")))
        for model in [steady("1; #eval 77"), steady(sigma=0), {**example(), "library": "Unsafe"}]:
            with self.assertRaises(SpecError):
                facts(model)
        result = growth_proof.proof({**example(), "source": "#eval 77"}, check=False)
        self.assertNotIn("#eval 77", result["source"])
        self.assertEqual(result["compiled"]["source"], "#eval 77")

    def test_expected_lean_version_and_axiom_list(self):
        for version, report, code in [
            ("4.23.0", "", "lean_version"),
            ("4.24.0", "", "lean_audit"),
            (
                "4.24.0",
                "'EconSpec.KnowledgeGrowth.returns' depends on axioms: [sorryAx]",
                "lean_audit",
            ),
        ]:
            calls = [
                subprocess.CompletedProcess([], 0, f"Lean (version {version}, test)", ""),
                subprocess.CompletedProcess([], 0, report, ""),
            ]
            with (
                self.subTest(version=version),
                patch.object(proof, "lean_executable", return_value="lean"),
                patch.object(proof.subprocess, "run", side_effect=calls),
                self.assertRaises(SpecError) as ctx,
            ):
                growth_proof.proof(example(), check=True)
            self.assertEqual(ctx.exception.code, code)


@unittest.skipUnless(LEAN, "Install Lean 4.24.0 for kernel verification.")
class GrowthKernelTests(unittest.TestCase):
    def test_kernel_audit_rejection_and_infeasibility(self):
        record = growth_proof.proof(example(), check=True)
        self.assertEqual(record["status"], "checked")
        self.assertEqual(record["evidence"]["theorem"], "proved_conditional")
        self.assertEqual(set(record["axioms"]), set(record["binding"]["theorems"]))
        for name in (
            "positive_growth_iff",
            "unique_tail",
            "growth_boundary",
            "higher_rate",
            "planner",
            "certify",
            "Plan.steady",
        ):
            self.assertIn("EconSpec.KnowledgeGrowth." + name, record["axioms"])
        for deps in record["axioms"].values():
            self.assertLessEqual(set(deps), {"propext", "Classical.choice", "Quot.sound"})
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "lean-toolchain").write_text(record["toolchain"] + "\n")
            (root / "KnowledgeGrowth.lean").write_text(record["library_source"])

            def run(*args):
                return subprocess.run(
                    [LEAN, *args],
                    cwd=root,
                    env={**os.environ, "LEAN_PATH": directory},
                    capture_output=True,
                    text=True,
                    timeout=90,
                    check=False,
                )

            compiled = run("-o", "KnowledgeGrowth.olean", "KnowledgeGrowth.lean")
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            source = record["source"]
            for valid in [
                source,
                growth_proof.proof(
                    steady("3/4", depreciation=1, sigma=1, productivity=4), check=False
                )["source"],
                growth_proof.proof(
                    steady(depreciation=0, productivity=1, sigma="63/64"), check=False
                )["source"],
                growth_proof.proof(
                    steady(depreciation=1, alpha="1/4", sigma="1/2", productivity=8), check=False
                )["source"],
            ]:
                (root / "Instance.lean").write_text(valid)
                good = run("Instance.lean")
                self.assertEqual(good.returncode, 0, good.stdout + good.stderr)
            for old, new in [
                ("def m : Nat := 2", "def m : Nat := 3"),
                ("(-43/146)", "(-42/146)"),
                ("def permanentR : Rat := (113/100)", "def permanentR : Rat := (114/100)"),
                ("def baselineFlags : Flags := ⟨true,", "def baselineFlags : Flags := ⟨false,"),
                ("3, 4, .announcedTemporary", "3, 4, .announced"),
            ]:
                self.assertIn(old, source)
                (root / "Bad.lean").write_text(source.replace(old, new))
                bad = run("Bad.lean")
                self.assertNotEqual(bad.returncode, 0)
                self.assertIn("decide", bad.stdout + bad.stderr)
