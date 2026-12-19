"""Review a draft through the public CLI, check families and replay their results."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from econspec import SpecError, call_tool, replay
from econspec.analysis_report import save_report, verify_report
from econspec.jsonio import decode_json

ROOT = Path(__file__).resolve().parents[1]


def cli(*args, spec=None, expected=0):
    p = subprocess.run(
        [sys.executable, "-m", "econspec", *args],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        input=json.dumps(spec) if spec is not None else None,
    )
    if p.returncode != expected:
        raise AssertionError((p.returncode, p.stderr[:200]))
    return json.loads(p.stdout if not expected else p.stderr)


class PublicPolicyTests(unittest.TestCase):
    def test_confirm_and_preserve_changes(self):
        draft = cli(
            "plan-policies", "创新算力补贴25%，数据采购补贴5%，比较组合与分别实施和无政策。"
        )
        self.assertEqual(
            cli("portfolio", "-", spec=draft, expected=2)["error"]["code"], "confirmation_required"
        )
        draft["spec"]["capacities"] = [None, 0.5]
        record = cli("portfolio", "-", "--confirm", "--record", spec=draft)
        self.assertEqual(record["result"]["summary"]["verified"], 8)
        self.assertEqual(replay(record)["tool"], "compare_portfolio")
        draft["question"] = "创新算力补贴25%，国债融资"
        self.assertEqual(
            cli("portfolio", "-", "--confirm", spec=draft, expected=2)["error"]["code"],
            "incomplete_plan",
        )
        record["result"]["points"][1]["candidate"]["production_subsidy"] = 1e-22
        with self.assertRaises(SpecError):
            replay(record)

    def test_comparison_from_exported_models_and_tiny_transfers(self):
        for file, tool in [
            ("instrument_mix", "verify_instruments"),
            ("households", "verify_incidence"),
        ]:
            model = decode_json((ROOT / f"examples/{file}.json").read_bytes())
            normalized = call_tool("validate_model", {"model": model})["model"]
            record = call_tool("export_experiment", {"model": normalized})
            solution = record["result"]["solution"]
            candidate = solution["candidate"]
            self.assertTrue(call_tool(tool, {"model": model, "candidate": candidate})["valid"])
            self.assertEqual(replay(record)["status"], "reproduced")
        raw = json.loads((ROOT / "examples/instrument_mix.json").read_text())
        raw["subsidies"]["production_compute"] = "1e-100"
        record = call_tool("export_experiment", {"model": raw})
        z = record["result"]["solution"]["candidate"]
        self.assertGreater(z["production_subsidy"], 0)
        z["production_subsidy"] = 0
        with self.assertRaises(SpecError):
            replay(record)

    def test_offline_portfolio_reports_and_changes(self):
        source = decode_json((ROOT / "examples/policy_portfolio.json").read_bytes())
        record = call_tool("export_portfolio", source)
        r = record["result"]
        self.assertEqual(r["recommendation"]["policy"], "data")
        self.assertEqual(len(r["baseline_reversals"]), 15)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "policies"
            save_report(folder, record)
            self.assertEqual(verify_report(folder)["verified_files"], 4)
            accounts = folder / "accounts.csv"
            self.assertEqual(len(accounts.read_text().splitlines()), 61)
            accounts.write_bytes(accounts.read_bytes().replace(b"public_rent", b"other"))
            with self.assertRaises(SpecError) as err:
                verify_report(folder)
            self.assertEqual(err.exception.path, "accounts.csv")
