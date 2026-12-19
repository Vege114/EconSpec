"""Human-facing commands, independent arithmetic and archived policy proofs."""

import csv
import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, replay, tool_definitions
from econspec.analysis_report import save_report, verify_report
from econspec.box_audit import _geometry
from econspec.jsonio import decode_json

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evidence/v1.5"


def spec():
    data = json.loads((ROOT / "examples/policy_box.json").read_bytes())
    data["boxes"] = data["boxes"][:2]
    return data


def cli(*args, data=None, code=0):
    run = subprocess.run(
        [sys.executable, "-m", "econspec", *args],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        input=json.dumps(data) if data is not None else None,
        timeout=45,
    )
    if run.returncode != code:
        raise AssertionError(run.stderr or run.stdout[:400])
    return json.loads(run.stderr if code else run.stdout)


class BoxWorkflows(unittest.TestCase):
    def test_contracts_and_proof_bindings(self):
        schemas = {item["name"]: item["inputSchema"] for item in tool_definitions()}
        self.assertEqual(schemas["certify_box"], schemas["export_box"])
        self.assertEqual(schemas["certify_box"], schemas["check_cover"]["properties"]["spec"])
        for key, tool, library in (
            ("mix_certificate", "export_certificate", "InstrumentMix"),
            ("cover_certificate", "export_cover", "PolicyCover"),
        ):
            row = call_tool("search_library", {"id": key})
            self.assertEqual(row["items"][0]["mcp"], tool)
            self.assertEqual(row["items"][0]["proof"], "lean")
            payload = dict(row["arguments"])
            if key == "cover_certificate":
                payload["spec"] = spec()
            result = call_tool(tool, payload)
            self.assertEqual(result["library"], library)
            self.assertEqual(result["evidence"]["theorem"], "undetermined")
            if key == "mix_certificate":
                with self.assertRaises(SpecError):
                    call_tool(tool, {**payload, "transfer": {}})

    def test_archives_agree_without_running_lean(self):
        self.assertEqual(verify_report(EVIDENCE / "boxes")["verified_files"], 3)
        original = decode_json((EVIDENCE / "boxes/record.json").read_bytes())
        for name, count, tool in (("cover", 33, "export_cover"), ("mix", 20, "export_certificate")):
            record = decode_json((EVIDENCE / f"{name}.json").read_bytes())
            current = call_tool(tool, record["arguments"])
            for key in ("source", "library_source", "binding", "toolchain", "theorem"):
                self.assertEqual(record["result"][key], current[key])
            self.assertEqual(len(record["result"]["axioms"]), count)
            if name == "cover":
                self.assertEqual(record["result"]["certificate"], original["result"])

    def test_independent_arithmetic_is_required(self):
        source = spec()
        obj = call_tool("certify_box", source)
        args = {"spec": source, "certificate": obj}
        self.assertEqual(
            call_tool("audit_box", args),
            {"valid": True, "status": "verified", "checked": 2, "failures": [], "skipped": 0},
        )
        with patch("econspec.box_audit.audit_leaf", side_effect=AssertionError):
            result = call_tool("audit_box", args)
            self.assertFalse(result["valid"])
            self.assertEqual(len(result["failures"]), 2)
        obj["regions"][0]["leaves"][0]["solutions"]["market"]["r"][0] = "1e-99999999"
        self.assertFalse(call_tool("verify_box", args)["valid"])
        self.assertFalse(call_tool("audit_box", args)["valid"])

    def test_partial_cannot_masquerade_as_complete(self):
        s = spec()
        s["boxes"][1]["rate"] = ["0", "1/4"]
        s["max_depth"] = 0
        r = call_tool("export_box", s)
        self.assertEqual(replay(r)["status"], "reproduced")
        args = {"spec": s, "certificate": r["result"]}
        incomplete = call_tool("audit_box", args)
        self.assertFalse(incomplete["valid"])
        self.assertEqual(
            (incomplete["status"], incomplete["checked"], incomplete["skipped"]), ("partial", 1, 1)
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "incomplete"
            save_report(root, r)
            self.assertEqual(verify_report(root)["verified_files"], 3)
            self.assertIn("未决", (root / "index.html").read_text())
        r["result"]["regions"][1]["leaves"][0]["joint"] = True
        self.assertEqual(call_tool("audit_box", args)["status"], "failed")
        with self.assertRaises(SpecError):
            replay(r)

    def test_independent_geometry_rejects_equal_volume_overlap(self):
        root = {
            "box": {"a": [0, 1]},
            "leaves": [{"box": {"a": [0, "1/2"]}}, {"box": {"a": ["1/2", 1]}}],
        }
        self.assertTrue(_geometry(root))
        bad = deepcopy(root)
        bad["leaves"][1]["box"]["a"] = ["1/4", "3/4"]
        self.assertFalse(_geometry(bad))
        bad["leaves"][1]["box"]["a"] = ["3/4", "5/4"]
        self.assertFalse(_geometry(bad))

    def test_cli_artifacts_and_mismatches(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "boxes"
            cli("enclose", "-", "--output", folder, data=spec())
            record = cli("enclose", "-", "--record", data=spec())
            self.assertEqual(record, json.loads((folder / "record.json").read_bytes()))
            self.assertTrue(cli("verify-box", "-", data=record)["valid"])
            self.assertEqual(
                cli("verify-box", folder / "record.json", "--independent")["checked"], 2
            )
            self.assertEqual(cli("verify-report", folder)["verified_files"], 3)
            with (folder / "leaves.csv").open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(
                rows[1]["delta_W_lo"], record["result"]["regions"][1]["bounds"]["delta_W"][0]
            )
            (folder / "leaves.csv").write_text("changed")
            self.assertEqual(cli("verify-report", folder, code=2)["error"]["path"], "leaves.csv")
            proof = Path(temp) / "proof"
            result = cli("cover", "-", "--output", proof, data=spec())
            self.assertEqual(result["status"], "unchecked")
            self.assertEqual(cli("replay", proof / "certificate.json")["status"], "reproduced")
            self.assertEqual(
                cli("verify-box", proof / "certificate.json", code=2)["error"]["code"],
                "wrong_record",
            )
            self.assertEqual(
                {p.name for p in proof.iterdir()},
                {"lean-toolchain", "certificate.json", "PolicyCover.lean", "Instance.lean"},
            )
            with self.assertRaises(SpecError):
                replay({**record, "format_version": "4"})

    def test_long_power_denominator_still_checks_log_margins(self):
        s = spec()
        s["boxes"][1]["eta2"][0] = "0.7900000123"
        obj = call_tool("certify_box", s)
        self.assertTrue(call_tool("audit_box", {"spec": s, "certificate": obj})["valid"])
