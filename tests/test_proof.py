"""The Lean tests are optional; they exercise the actual kernel, including rejection."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, example_model
from econspec.proof import _audit, lean_executable
from econspec.resources import bundled_dir

LEAN = lean_executable()


class ProofBoundaryTests(unittest.TestCase):
    def test_export_never_marks_source_as_checked(self):
        args = example_model()
        result = call_tool("export_lean", args)
        self.assertEqual(result["status"], "unchecked")
        self.assertIn("model.Certificate 2 1 (29/25)", result["source"])
        self.assertIn("updated.compile = ⟨5, (-29/5), 0, 1, 0, 1⟩", result["source"])
        self.assertIn("updated.a.demandX (29/25) = (224/29)", result["source"])
        self.assertNotIn("sorry", result["source"])
        self.assertNotIn("native_decide", result["source"])

    def test_binding_reorders_agents_and_goods_without_pasting_identifiers(self):
        args = example_model()
        source = call_tool("export_lean", args)["source"]
        model = args["model"]
        model["goods"].reverse()
        model["agents"].reverse()
        model["agents"][0]["id"] = args["transfer"]["from"] = "end--"
        model["agents"][1]["id"] = args["transfer"]["to"] = "甲"
        new = call_tool("export_lean", args)
        self.assertEqual(new["source"], source)
        self.assertEqual(new["binding"], {"a": "甲", "b": "end--", "x": "x", "y": "y"})

    def test_scope_is_enforced_on_both_operations(self):
        args = example_model()
        args["transfer"]["good"] = "x"
        for tool in ("export_lean", "check_lean"):
            with self.assertRaises(SpecError) as error:
                call_tool(tool, args)
            self.assertEqual(error.exception.code, "unsupported_proof")
        args = example_model()
        extra = {**args["model"]["agents"][0], "id": "C"}
        args["model"]["agents"].append(extra)
        with self.assertRaisesRegex(SpecError, "two households"):
            call_tool("export_lean", args)

    def test_no_custom_code_or_executable_in_tool_arguments(self):
        for key in ("source", "script", "executable", "lean_bin"):
            with self.assertRaises(SpecError) as error:
                call_tool("check_lean", {**example_model(), key: "ignored"})
            self.assertEqual(error.exception.code, "unexpected_field")
        with patch("econspec.proof.lean_executable", return_value=None):
            with self.assertRaises(SpecError) as error:
                call_tool("check_lean", example_model())
            self.assertEqual(error.exception.code, "missing_lean")

    def test_unexpected_or_missing_axiom_report_is_failure(self):
        for output in (
            "",
            "'checked' depends on axioms: [sorryAx]",
            "'checked' depends on axioms: [MyAxiom]",
        ):
            with self.assertRaises(SpecError) as error:
                _audit(output, "checked")
            self.assertEqual(error.exception.code, "lean_audit")
        self.assertEqual(_audit("'checked' does not depend on any axioms", "checked"), [])


@unittest.skipUnless(LEAN, "Install Lean 4.24.0 to check the proof and its negative controls.")
class KernelTests(unittest.TestCase):
    def test_real_certificate_of_a_computed_counterexample(self):
        result = call_tool(
            "search_counterexample",
            {
                **example_model(),
                "grid": ["1/5", "1/2", "4/5"],
                "claim": {"effect": "increases", "when": "any"},
            },
        )
        witness = result["witness"]
        report = call_tool("check_lean", {k: witness[k] for k in ("model", "transfer")})
        self.assertEqual(report["status"], "checked")
        self.assertIn("model.Certificate 2 1 (19/25)", report["source"])
        self.assertEqual(
            set(report["axioms"]), {"EconSpec.certify", "checked", "coefficients", "quantities"}
        )
        for used in report["axioms"].values():
            self.assertLessEqual(set(used), {"Classical.choice", "propext", "Quot.sound"})

    def test_regressions_and_rejection_of_independent_mutations(self):
        source = call_tool("export_lean", example_model())["source"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)

            def lean(*names):
                return subprocess.run(
                    [LEAN, *map(str, names)],
                    check=False,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    cwd=bundled_dir("formal"),
                    env={**os.environ, "LEAN_PATH": tmp},
                    capture_output=True,
                    timeout=90,
                )

            for command in (("-o", path / "EconSpec.olean", "EconSpec.lean"), ("Check.lean",)):
                result = lean(*command)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn("sorry", result.stdout + result.stderr)
            bad = path / "Tampered.lean"
            for old, new in [("29/25", "28/25"), ("-29/5", "-28/5"), ("224/29", "221/29")]:
                with self.subTest(modified=old):
                    self.assertIn(old, source)
                    bad.write_text(source.replace(old, new), encoding="utf-8")
                    rejected = lean(bad)
                    self.assertNotEqual(rejected.returncode, 0)
                    self.assertIn("decide", rejected.stdout + rejected.stderr)
