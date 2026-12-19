"""Bind proofs to assumptions, code and coefficients, including independent kernel rejection."""

import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from econspec import SpecError, call_tool, replay
from econspec.proof import lean_executable
from tests.test_interfaces import cli

LEAN = lean_executable()
ROOT = Path(__file__).resolve().parents[1]


def inputs(name):
    raw = json.loads((ROOT / "examples" / (name + ".json")).read_text())
    return raw if "model" in raw else {"model": raw}


class CertificateTests(unittest.TestCase):
    def test_templates_and_replay(self):
        for name, library in (
            ("production", "Production"),
            ("zero_privacy", "DataCompute"),
            ("transfer_certificate", "EconSpec"),
        ):
            args = inputs(name)
            result = call_tool("export_certificate", args)
            self.assertEqual(result["status"], "unchecked")
            self.assertEqual(result["library"], library)
            self.assertEqual(
                result["library_source"], (ROOT / "formal" / (library + ".lean")).read_text()
            )
            record = {"tool": "export_certificate", "arguments": args, "result": result}
            self.assertEqual(replay(record)["status"], "reproduced")
            result["source"] = "#eval 999"
            with self.assertRaises(SpecError) as ctx:
                replay(record)
            self.assertEqual(ctx.exception.path, "record.result.source")

    def test_binding_changes(self):
        for field in ("equations", "reduced_system", "binding", "parameters"):
            args = inputs("production")
            out = call_tool("export_certificate", args)
            if field == "equations":
                out["compiled"]["equations"][0]["expression"] = "changed"
            elif field == "reduced_system":
                out["compiled"]["reduced_system"]["matrix"][0][0] = "1/3"
            elif field == "binding":
                out["binding"]["household"] = "other"
            else:
                args["model"]["parameters"]["A"]["value"] = 4
            with self.assertRaises(SpecError) as ctx:
                replay({"tool": "export_certificate", "arguments": args, "result": out})
            self.assertEqual(ctx.exception.code, "replay_mismatch")
        args = inputs("zero_privacy")
        out = call_tool("export_certificate", args)
        args["model"]["parameters"]["phi"] = "0.001"
        with self.assertRaises(SpecError) as ctx:
            replay({"tool": "export_certificate", "arguments": args, "result": out})
        self.assertEqual(ctx.exception.path, "model.parameters.phi")

    def test_scope_and_no_user_source(self):
        for name in ("two_sectors", "capacity", "data_compute"):
            with self.assertRaises(SpecError):
                call_tool("export_certificate", inputs(name))
        args = inputs("production")
        args["model"]["resources"]["labor"] = 2
        args["model"]["households"][0]["endowment"]["labor"] = 2
        with self.assertRaises(SpecError) as ctx:
            call_tool("export_certificate", args)
        self.assertEqual(ctx.exception.code, "unsupported_proof")
        for key in ("source", "library", "axioms", "executable"):
            with self.assertRaises(SpecError):
                call_tool("check_certificate", {**inputs("production"), key: "untrusted"})


@unittest.skipUnless(LEAN, "Install Lean 4.24.0 to check fresh certificates.")
class KernelTests(unittest.TestCase):
    def test_production_checked_record(self):
        args = inputs("production")
        m = args["model"]
        m["parameters"]["A"]["value"] = "3/7"
        m["resources"]["labor"] = m["households"][0]["endowment"]["labor"] = "9/25"
        result = call_tool("check_certificate", args)
        self.assertEqual(result["evidence"]["theorem"], "proved")
        self.assertIn("EconSpec.Production.compiled_iff_equilibrium", result["axioms"])
        self.assertEqual(result["solution"]["prices"]["labor"], "5/14")
        self.assertEqual(result["solution"]["firms"]["farm"]["profit"], "9/70")
        checked = replay({"tool": "check_certificate", "arguments": args, "result": result})
        self.assertEqual(checked["status"], "reproduced")

    def test_paper_instance(self):
        result = call_tool("check_certificate", inputs("zero_privacy"))
        self.assertEqual(result["evidence"]["theorem"], "proved_conditional")
        self.assertIn("EconSpec.DataCompute.zero_privacy", result["axioms"])
        self.assertIn("checked", result["axioms"])

    def test_clean_directory_and_bad_proof_inputs(self):
        for name, library, mutations in (
            (
                "production",
                "Production",
                [("(1/2), 1, 4, 1", "(1/3), 1, 4, 1"), ("2, 0, 2⟩", "2, 0, 1⟩")],
            ),
            ("zero_privacy", "DataCompute", [("phi : Rat := 0", "phi : Rat := 1/100")]),
        ):
            with self.subTest(name=name), TemporaryDirectory() as tmp:
                path = Path(tmp) / "export"
                exported = cli("certificate", f"examples/{name}.json", "--output", str(path))
                self.assertEqual(exported.returncode, 0, exported.stderr)

                def run(*args, path=path):
                    return subprocess.run(
                        [LEAN, *args],
                        check=False,
                        cwd=path,
                        env={**os.environ, "LEAN_PATH": str(path)},
                        text=True,
                        capture_output=True,
                        timeout=90,
                    )

                build = run("-o", library + ".olean", library + ".lean")
                self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
                check = run("Instance.lean")
                self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
                source = (path / "Instance.lean").read_text()
                for old, new in mutations:
                    self.assertIn(old, source)
                    (path / "Bad.lean").write_text(source.replace(old, new))
                    invalid = run("Bad.lean")
                    self.assertNotEqual(invalid.returncode, 0)
                    self.assertIn("decide", invalid.stdout + invalid.stderr)
