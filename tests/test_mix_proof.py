"""Conditional Lean certificates, policy comparisons and an exact rational calibration."""

import os
import subprocess
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from econspec import SpecError, instruments, mix_proof, proof
from econspec.jsonio import decode_json, encode_json

ROOT = Path(__file__).resolve().parents[1]
LEAN = proof.lean_executable()


def example():
    return decode_json((ROOT / "examples" / "instrument_mix.json").read_bytes())


class MixProofTests(unittest.TestCase):
    def test_unchecked_binding_and_round_trip(self):
        with patch.object(proof, "_check", side_effect=AssertionError("Lean must remain optional")):
            result = mix_proof.proof(example(), check=False)
        self.assertEqual(result["status"], "unchecked")
        self.assertEqual(result["evidence"], {"calculation": "verified", "theorem": "undetermined"})
        self.assertEqual(result["library"], "InstrumentMix")
        self.assertEqual(
            result["library_source"], (ROOT / "formal" / "InstrumentMix.lean").read_text()
        )
        self.assertNotRegex(result["library_source"], r"\b(sorry|axiom|admit)\b")
        self.assertEqual(result["toolchain"], "leanprover/lean4:v4.24.0")
        self.assertEqual(result["binding"]["parameters"]["innovation_capacity"], "9/10")
        self.assertEqual(result["binding"]["raised_rate"], "5/8")
        self.assertEqual(
            result["binding"]["coefficients"],
            {
                "A": "13/30",
                "B": "21/95",
                "C": "13/45",
                "D": "14/75",
                "H": "125/32",
                "m": "16/25",
                "j_cap": "9/50",
            },
        )
        self.assertIn("def rate : Rat := (1/4)", result["source"])
        self.assertIn("theorem checked", result["source"])
        self.assertIn("theorem compensated", result["source"])
        self.assertIn("theorem support", result["source"])
        raw = decode_json(encode_json(result["compiled"]["model"]).encode())
        self.assertEqual(mix_proof.proof(raw, check=False), result)

    def test_permit_threshold_and_accounting(self):
        result = mix_proof.proof(example(), check=False)
        original = result["solution"]["candidate"]
        case = result["illustrations"]["permit"]
        self.assertTrue(case["comparison_checks"]["valid"])
        self.assertAlmostEqual(case["extra"], 0.18257457628)
        self.assertAlmostEqual(case["cutoff"], 0.02341394453)
        self.assertAlmostEqual(original["permit_price"], (0.25 - case["cutoff"]) * original["p_Kc"])
        for key in ("subsidy", "capacity_rent"):
            self.assertAlmostEqual(case["deltas"][key], case["extra"])
        for key in ("public_rent", "household_rent", "tax"):
            self.assertAlmostEqual(case["deltas"][key], case["extra"] / 2)
        for key in ("W", "d", "K_c2"):
            self.assertEqual(case["deltas"][key], 0)
        # Removing only the innovation subsidy crosses the branch in this example.
        m = instruments.parse(example())
        for rate, branch in [
            (0, "slack"),
            (case["cutoff"] - 1e-6, "slack"),
            (case["cutoff"] + 1e-6, "binding"),
        ]:
            other = replace(m, subsidies=replace(m.subsidies, innovation_compute=rate))
            z = instruments.solve_market(other)
            self.assertEqual(z["capacity_branch"], branch)
            if branch == "binding":
                self.assertAlmostEqual(z["W"], original["W"])
            else:
                self.assertEqual(z["permit_price"], 0)
                self.assertLess(z["K_c2"], m.innovation_capacity)

    def test_rent_ownership_endpoints(self):
        for share in (0, 1, "2/7"):
            raw = {**example(), "public_rent_share": share}
            m = instruments.parse(raw)
            case = mix_proof.proof(raw, check=False)["illustrations"]["permit"]
            delta = case["deltas"]
            self.assertAlmostEqual(delta["public_rent"], m.public_rent_share * case["extra"])
            self.assertAlmostEqual(
                delta["household_rent"], (1 - m.public_rent_share) * case["extra"]
            )
            self.assertAlmostEqual(delta["tax"], delta["household_rent"])

    def test_data_match_and_equal_nominal_rates(self):
        result = mix_proof.proof(example(), check=False)
        case = result["illustrations"]["data"]
        self.assertAlmostEqual(case["input_gap"], -0.5916692856)
        self.assertAlmostEqual(case["matching_rate"], 0.26889669925)
        self.assertTrue(case["comparison_checks"]["valid"])
        reference = case["clean"]["candidate"]
        row = case["matched"]["candidate"]
        self.assertAlmostEqual(row["data_tax"] + row["public_data_revenue"], row["data_subsidy"])
        for key in ("w", "tax", "W", "d", "c", "permit_price", "K_c2", "household_data_income"):
            self.assertAlmostEqual(reference[key], row[key])
        raw = example()
        raw.update(innovation_capacity="1/2", household_data_share=1)
        raw["subsidies"]["data_purchase"] = raw["data_income_tax"]
        result = mix_proof.proof(raw, check=False)
        row = result["solution"]["candidate"]
        case = result["illustrations"]["data"]
        self.assertAlmostEqual(case["input_gap"], 0.2 * row["w"] * row["L_s"])
        self.assertLess(case["matching_rate"], 0.2)
        raw["base"]["parameters"]["phi"] = 0
        data = mix_proof.proof(raw, check=False)["illustrations"]["data"]
        self.assertEqual(data["matching_rate"], 0)
        self.assertEqual(data["matched"]["candidate"]["raw_data_revenue"], 0)

    def test_exact_case_agrees_with_solver(self):
        raw = example()
        raw["base"]["parameters"].update(
            N=1, theta=0, gamma=2, eta1="1/2", eta2="1/2", chi_c="1/4", chi_s="1/4", phi="1/4"
        )
        raw.update(data_income_tax="1/2", household_data_share=1, innovation_capacity=1)
        raw["subsidies"].update(production_compute=0, innovation_compute="1/2", data_purchase="2/5")
        result = mix_proof.proof(raw, check=False)
        permit = result["illustrations"]["permit"]
        data = result["illustrations"]["data"]
        for row, raw_income, price, tax in (
            (data["clean"]["candidate"], 1, 1 / 4, 1 / 8),
            (result["solution"]["candidate"], 2, 1 / 4, 1 / 8),
            (permit["after"]["candidate"], 2, 3 / 8, 3 / 16),
        ):
            for key, expected in {
                "L_s": 1 / 4,
                "d": 1,
                "K_c1": 2,
                "K_c2": 1,
                "delta_N": 1,
                "c": 4,
                "w": 2,
                "pi": 1,
                "p_Kc": 1 / 2,
                "raw_data_revenue": raw_income,
                "permit_price": price,
                "tax": tax,
            }.items():
                self.assertAlmostEqual(row[key], expected, msg=key)
        self.assertEqual(permit["extra"], 1 / 8)
        self.assertEqual(data["matching_rate"], 2 / 5)

    def test_scope_and_source_boundaries(self):
        m = instruments.parse(example())
        uncapped = instruments.solve_market(replace(m, innovation_capacity=None))
        for cap in [None, 2, uncapped["K_c2"], uncapped["K_c2"] * (1 - 1e-12)]:
            with self.subTest(cap=cap), self.assertRaises(SpecError) as ctx:
                mix_proof.proof({**example(), "innovation_capacity": cap}, check=False)
            self.assertEqual(ctx.exception.code, "unsupported_proof")
        raw = example()
        raw["subsidies"]["innovation_compute"] = "0.99999999999999"
        with self.assertRaises(SpecError) as ctx:
            mix_proof.proof(raw, check=False)
        self.assertEqual(ctx.exception.code, "precision_loss")
        for key, value in [
            ("source", "#eval 99"),
            ("library", "Other"),
            ("public_rent_share", "0; #eval 1"),
        ]:
            with self.assertRaises(SpecError):
                mix_proof.proof({**example(), key: value}, check=False)

    def test_version_and_axiom_guards(self):
        for version, report, code in [
            ("4.23.0", "", "lean_version"),
            ("4.24.0", "", "lean_audit"),
            (
                "4.24.0",
                "'EconSpec.InstrumentMix.data_rights' depends on axioms: [sorryAx]",
                "lean_audit",
            ),
        ]:
            calls = [
                subprocess.CompletedProcess([], 0, f"Lean (version {version}, test)", ""),
                subprocess.CompletedProcess([], 0, report, ""),
            ]
            with (
                self.subTest(code=code),
                patch.object(proof, "lean_executable", return_value="lean"),
                patch.object(proof.subprocess, "run", side_effect=calls),
                self.assertRaises(SpecError) as ctx,
            ):
                mix_proof.proof(example(), check=True)
            self.assertEqual(ctx.exception.code, code)


@unittest.skipUnless(LEAN, "Install Lean 4.24.0 for kernel verification.")
class MixKernelTests(unittest.TestCase):
    def test_library_instance_and_tamper_detection(self):
        checked = mix_proof.proof(example(), check=True)
        self.assertEqual(checked["status"], "checked")
        self.assertEqual(checked["evidence"]["theorem"], "proved_conditional")
        self.assertEqual(set(checked["binding"]["theorems"]), set(checked["axioms"]))
        self.assertEqual(len(checked["axioms"]), 20)
        self.assertIn("EconSpec.InstrumentMix.Example.exact_case", checked["axioms"])
        self.assertIn("EconSpec.InstrumentMix.feasible", checked["axioms"])
        for axioms in checked["axioms"].values():
            self.assertLessEqual(set(axioms), {"propext", "Classical.choice", "Quot.sound"})
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lean-toolchain").write_text(checked["toolchain"] + "\n")
            (root / "InstrumentMix.lean").write_text(checked["library_source"])

            def run(*args):
                return subprocess.run(
                    [LEAN, *args],
                    cwd=root,
                    env={**os.environ, "LEAN_PATH": tmp},
                    capture_output=True,
                    text=True,
                    timeout=90,
                    check=False,
                )

            build = run("-o", "InstrumentMix.olean", "InstrumentMix.lean")
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            valid = checked["source"]
            (root / "Instance.lean").write_text(valid)
            compiled = run("Instance.lean")
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            for old, new in [
                ("def raised : Rat := (5/8)", "def raised : Rat := (3/4)"),
                ("p.retained = (16/25)", "p.retained = (17/25)"),
                ("(9/10), (1/2)⟩", "(8/10), (1/2)⟩"),
            ]:
                self.assertIn(old, valid)
                (root / "Invalid.lean").write_text(valid.replace(old, new))
                bad = run("Invalid.lean")
                self.assertNotEqual(bad.returncode, 0)
                self.assertIn("decide", bad.stdout + bad.stderr)
