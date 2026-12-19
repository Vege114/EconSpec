"""Closed-cover certificates, including negative decisions and rejected kernel edits."""

import os
import subprocess
import unittest
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from econspec import SpecError, cover_proof, enclosures, proof
from econspec.jsonio import MAX_INPUT, decode_json, encode_json
from econspec.records import make_record

ROOT = Path(__file__).resolve().parents[1]
LEAN = proof.lean_executable()


def example(*indices):
    spec = decode_json((ROOT / "examples" / "policy_box.json").read_bytes())
    if indices:
        spec["boxes"] = [spec["boxes"][i] for i in indices]
    return spec


def variable_axes():
    spec = example(3, 1, 2)
    spec["sharing"] = "higher_quantity"
    spec["boxes"][0].update(eta1=["17/100", "1/5"], eta2=["13/20", "7/10"])
    spec["boxes"][1].update(rate=["6/25", "13/50"], phi=["9/100", "11/100"])
    return spec


class CoverProofTests(unittest.TestCase):
    def test_published_bounds_and_unchecked_status(self):
        with patch.object(proof, "_check", side_effect=AssertionError("No Lean dependency")):
            result = cover_proof.proof(example(), check=False)
        self.assertEqual(result["status"], "unchecked")
        self.assertEqual(
            result["evidence"],
            {
                "coverage": "undetermined",
                "calculation": "verified",
                "theorem": "undetermined",
            },
        )
        self.assertEqual(result["library"], "PolicyCover")
        self.assertEqual(
            result["library_source"], (ROOT / "formal" / "PolicyCover.lean").read_text()
        )
        self.assertTrue(result["source"].startswith("import PolicyCover\n"))
        self.assertNotRegex(
            result["library_source"] + result["source"], r"\b(sorry|admit|axiom|native_decide)\b"
        )
        self.assertTrue(result["verification"]["valid"])
        self.assertFalse(result["certificate"]["method"]["lean_checked"])
        self.assertEqual(result["verification"]["leaves"], 66)
        regions = result["binding"]["regions"]
        self.assertEqual([r["joint"] for r in regions], [False, True, True, True])
        rectangle = regions[3]
        self.assertEqual(rectangle["id"], "v11_rectangle")
        self.assertEqual(rectangle["leaves"], 63)
        self.assertEqual(
            rectangle["box"],
            {
                "eta1": ["1/10", "1/5"],
                "eta2": ["3/5", "19/20"],
                "rate": ["1/4", "1/4"],
                "phi": ["1/10", "1/10"],
            },
        )
        leaves = result["certificate"]["regions"][3]["leaves"]
        self.assertEqual(rectangle["leaf_order"], sorted(row["path"] for row in leaves))
        for key, lower in (("delta_W", "1.40e-6"), ("gap_gain", "1.94e-5")):
            bound = Fraction(rectangle["bounds"][key][0])
            self.assertGreater(bound, Fraction(lower))
            self.assertEqual(bound, min(Fraction(row["bounds"][key][0]) for row in leaves))
            self.assertIn(proof._literal(bound), result["source"])
        self.assertIn("partition3.count = 63", result["source"])
        self.assertIn("theorem separated3", result["source"])
        self.assertIn("theorem margins3", result["source"])
        self.assertIn("Estimates partition3 model i solve", result["source"])
        self.assertIn("(x : Point R)", result["source"])
        self.assertIn("0 < (solve model x).gap", result["source"])
        self.assertIn("(solve model x).gap < 0", result["source"])
        self.assertEqual(result["source"].count("(.split "), 62)

    def test_variable_axes_quantity_and_record(self):
        spec = variable_axes()
        result = cover_proof.proof(spec, check=False)
        first, second, third = result["binding"]["regions"]
        self.assertEqual(first["leaf_order"], ["0", "1"])
        self.assertEqual(second["box"]["rate"], ["6/25", "13/50"])
        self.assertEqual(second["box"]["phi"], ["9/100", "11/100"])
        self.assertFalse(third["joint"])
        self.assertLess(Fraction(third["bounds"]["delta_d"][1]), 0)
        self.assertGreater(Fraction(third["bounds"]["gap_gain"][0]), 0)
        self.assertIn("0 < (solve model x).quantity", result["source"])
        self.assertIn("(solve model x).quantity < 0", result["source"])
        record = make_record("export_cover", {"spec": spec}, result)
        rendered = encode_json(record, pretty=True).encode()
        self.assertLess(len(rendered), MAX_INPUT)
        decoded = decode_json(rendered)
        self.assertEqual(cover_proof.proof(decoded["arguments"]["spec"], check=False), result)

    def test_reject_missing_or_altered_leaf_before_lean(self):
        spec = variable_axes()
        original = enclosures.run(spec)
        for key in ("missing", "axis", "lower", "path", "sign", "bracket"):
            data = deepcopy(original)
            leaves = data["regions"][0]["leaves"]
            if key == "missing":
                leaves.pop()
            elif key == "axis":
                leaves[0]["box"]["eta2"][1] = "2/3"
            elif key == "lower":
                leaves[0]["bounds"]["delta_W"][0] = "0.9"
            elif key == "sign":
                leaves[0]["joint"] = False
            elif key == "bracket":
                leaves[0]["solutions"]["market"]["r"][0] = "1.1"
            else:
                leaves[0]["path"] = leaves[1]["path"]
            with (
                self.subTest(key=key),
                patch.object(enclosures, "run", return_value=data),
                patch.object(proof, "_check", side_effect=AssertionError("Stop before Lean")),
                self.assertRaises(SpecError) as ctx,
            ):
                cover_proof.proof(spec, check=True)
            self.assertEqual(ctx.exception.code, "invalid_certificate")

    def test_reject_partial_zero_policy_and_oversized_records(self):
        for change in ({"max_depth": 0}, {"max_leaves": 1}, {"rate": 0}):
            with self.subTest(change=change), self.assertRaises(SpecError) as ctx:
                cover_proof.proof({**example(3), **change}, check=False)
            self.assertEqual(ctx.exception.code, "unsupported_proof")
        with patch.object(cover_proof, "MAX_INPUT", 100), self.assertRaises(SpecError) as ctx:
            cover_proof.proof(example(1), check=False)
        self.assertEqual(ctx.exception.code, "record_too_large")

    def test_source_uses_only_normalized_numbers_and_fixed_identifiers(self):
        spec = example(1)
        label = "标签#eval99"
        spec["boxes"][0]["id"] = label
        output = cover_proof.proof(spec, check=False)
        self.assertEqual(output["binding"]["regions"][0]["id"], label)
        self.assertNotIn(label, output["source"])
        self.assertEqual(output["source"], cover_proof.proof(example(1), check=False)["source"])
        for key in ("source", "library", "certificate", "binding"):
            with self.assertRaises(SpecError):
                cover_proof.proof({**spec, key: "#eval 7"}, check=False)
        spec["boxes"][0]["eta1"][0] = "0.1\n#eval 7"
        with self.assertRaises(SpecError):
            cover_proof.proof(spec, check=False)


@unittest.skipUnless(LEAN, "Install Lean 4.24.0 for kernel verification.")
class CoverKernelTests(unittest.TestCase):
    def test_complete_rectangle_and_failure_branch(self):
        spec = example()
        result = cover_proof.proof(spec, check=True)
        self.assertEqual(result["status"], "checked")
        self.assertEqual(result["evidence"]["coverage"], "proved")
        self.assertEqual(result["evidence"]["theorem"], "proved_conditional")
        self.assertEqual(set(result["binding"]["theorems"]), set(result["axioms"]))
        self.assertIn("EconSpec.PolicyCover.uniform", result["axioms"])
        self.assertIn("EconSpec.PolicyCover.disjoint_interiors", result["axioms"])
        self.assertIn("checked0", result["axioms"])
        self.assertIn("margins3", result["axioms"])
        self.assertIn("checked3", result["axioms"])
        self.assertFalse(result["binding"]["regions"][0]["joint"])
        self.assertEqual(result["binding"]["regions"][3]["leaves"], 63)
        for names in result["axioms"].values():
            self.assertLessEqual(set(names), {"propext", "Classical.choice", "Quot.sound"})
        record = make_record("check_cover", {"spec": spec}, result)
        self.assertLess(len(encode_json(record, pretty=True).encode()), MAX_INPUT)

    def test_standalone_compile_and_four_kernel_rejections(self):
        result = cover_proof.proof(variable_axes(), check=False)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "PolicyCover.lean").write_text(result["library_source"])
            (root / "lean-toolchain").write_text(result["toolchain"] + "\n")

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

            built = run("-o", "PolicyCover.olean", "PolicyCover.lean")
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            src = result["source"]
            (root / "Instance.lean").write_text(src)
            valid = run("Instance.lean")
            self.assertEqual(valid.returncode, 0, valid.stdout + valid.stderr)
            # First region splits [13/20,7/10] along eta2. A changed middle,
            # a missing strip, a zero lower bound and a false count all fail.
            first = result["certificate"]["regions"][0]["leaves"][0]
            lower = proof._literal(Fraction(first["bounds"]["delta_W"][0]))
            for marker, old, new in [
                ("def partition0", ".split .f (27/40)", ".split .f (17/25)"),
                ("(.leaf ", "(13/20), (27/40)", "(13/20), (2/3)"),
                ("(.leaf ", lower, "0"),
                ("theorem summary0", "partition0.count = 2", "partition0.count = 3"),
            ]:
                with self.subTest(old=old):
                    prefix, part, tail = src.partition(marker)
                    self.assertTrue(part)
                    self.assertIn(old, tail)
                    (root / "Invalid.lean").write_text(prefix + part + tail.replace(old, new, 1))
                    bad = run("Invalid.lean")
                    self.assertNotEqual(bad.returncode, 0)
                    self.assertIn("decide", bad.stdout + bad.stderr)
