"""The fiscal proof is regenerated from the package and checked by Lean itself."""

import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from econspec import SpecError, call_tool, replay
from econspec.proof import lean_executable
from tests.test_interfaces import ROOT

LEAN = lean_executable()


class FiscalTests(unittest.TestCase):
    def test_audit_scope_and_replay(self):
        result = call_tool("export_fiscal_lean", {})
        self.assertEqual(result["status"], "unchecked")
        self.assertEqual(result["source"], (ROOT / "formal/Fiscal.lean").read_text())
        names = result["binding"]["theorems"]
        self.assertEqual(len(set(names)), 13)
        self.assertIn("EconSpec.Fiscal.table_welfare", names)
        self.assertIn("EconSpec.Fiscal.budget_identity", names)
        self.assertIn("Response", result["binding"]["assumptions"])
        record = {"tool": "export_fiscal_lean", "arguments": {}, "result": result}
        self.assertEqual(replay(record)["status"], "reproduced")
        result["source"] = "#eval 1"
        with self.assertRaises(SpecError) as ctx:
            replay(record)
        self.assertEqual(ctx.exception.path, "record.result.source")
        for name in ("check_fiscal_lean", "export_fiscal_lean"):
            with self.assertRaises(SpecError):
                call_tool(name, {"source": "something else"})
        with patch("econspec.proof.lean_executable", return_value=None):
            with self.assertRaises(SpecError) as ctx:
                call_tool("check_fiscal_lean", {})
            self.assertEqual(ctx.exception.code, "missing_lean")

    @unittest.skipUnless(LEAN, "Install Lean 4.24.0 to audit the fiscal theorems.")
    def test_kernel_audit_and_changed_tax_base(self):
        result = call_tool("check_fiscal_lean", {})
        self.assertEqual(result["status"], "checked")
        self.assertEqual(list(result["axioms"]), result["binding"]["theorems"])
        for dependencies in result["axioms"].values():
            self.assertLessEqual(set(dependencies), {"Classical.choice", "propext", "Quot.sound"})
        source = result["source"]
        old = "x.tax = τ * (x.pK * x.K₂)"
        self.assertEqual(source.count(old), 1)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "lean-toolchain").write_text(result["toolchain"] + "\n")
            bad = source.replace(old, "x.tax = τ * (x.pK * x.K₁)")
            (path / "WrongTax.lean").write_text(bad)
            compiled = subprocess.run(
                [str(Path(LEAN).absolute()), "WrongTax.lean"],
                cwd=tmp,
                text=True,
                capture_output=True,
                timeout=90,
                check=False,
            )
            self.assertNotEqual(compiled.returncode, 0)
            self.assertIn("error", compiled.stdout + compiled.stderr)
