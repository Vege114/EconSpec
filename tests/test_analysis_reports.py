"""Replay of the actual CLI, MCP payloads and the complete static report."""

import csv
import io
import json
import math
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from econspec import SpecError, call_tool, replay
from econspec.analysis_report import save_report, verify_report
from econspec.api import tool_definitions
from econspec.jsonio import decode_json

ROOT = Path(__file__).resolve().parents[1]


def example(name):
    return decode_json((ROOT / f"examples/{name}.json").read_bytes())


def small_region():
    source = example("policy_regions")
    source["axes"] = [
        {"parameter": "eta1", "values": [0.2, 0.65]},
        {"parameter": "eta2", "values": [0.65, 0.8]},
        {"parameter": "rate", "values": [0.05, 0.25, 0.7]},
    ]
    return {**source, "budget": "7/100"}


class AnalysisReports(unittest.TestCase):
    def test_discovery_and_small_three_axis_report(self):
        registry = {row["name"]: row["inputSchema"] for row in tool_definitions()}
        for solver, export in (
            ("scan_regions", "export_regions"),
            ("choose_policy", "export_choice"),
        ):
            self.assertEqual(registry[solver], registry[export])
            self.assertFalse(registry[solver]["additionalProperties"])
            self.assertNotIn("arguments", registry[solver]["properties"])
            with self.assertRaises(SpecError):
                call_tool(solver, {"arguments": {}})
        source = small_region()
        experiment = call_tool("export_regions", source)
        result = experiment["result"]
        self.assertEqual(result, call_tool("scan_regions", source))
        self.assertEqual(result["summary"]["feasible_improvements"], 3)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / "scan"
            save_report(folder, experiment)
            self.assertEqual(verify_report(folder)["verified_files"], 5)
            html = (folder / "index.html").read_text()
            self.assertEqual(html.count('class="matrix"'), 3)
            self.assertNotIn("<script", html)
            with (folder / "points.csv").open() as stream:
                reader = csv.DictReader(stream)
                self.assertEqual(reader.fieldnames.count("rate"), 1)
                self.assertEqual(len(list(reader)), 12)
            self.assertIn("budget_slack", (folder / "boundaries.csv").read_text())
            with self.assertRaisesRegex(SpecError, "new report"):
                save_report(folder, experiment)
            for name in (
                "index.html",
                "points.csv",
                "boundaries.csv",
                "contours.csv",
                "record.json",
            ):
                with self.subTest(file=name):
                    path = folder / name
                    original = path.read_bytes()
                    path.write_bytes(original + b" ")
                    with self.assertRaises(SpecError) as err:
                        verify_report(folder)
                    self.assertEqual(err.exception.path, name)
                    path.write_bytes(original)

    def test_replay_requires_fiscal_sign_and_coordinates(self):
        record = call_tool("export_choice", example("budget_choice"))
        self.assertEqual(replay(record)["tool"], "choose_policy")
        changed = deepcopy(record)
        changed["result"]["budget"] = math.nextafter(record["result"]["budget"], 0)
        with self.assertRaises(SpecError) as err:
            replay(changed)
        self.assertEqual(err.exception.path, "record.result.budget")
        for key, change in (
            ("budget_slack", lambda x: -x),
            ("rate", lambda x: x + 1e-15),
            ("max_subsidy", lambda x: x + 1e-5),
        ):
            with self.subTest(field=key):
                bad = deepcopy(record)
                best = bad["result"]["robust"]["candidate"]
                best[key] = change(best[key])
                with self.assertRaises(SpecError) as err:
                    replay(bad)
                self.assertTrue(err.exception.path.endswith("." + key))
        record = call_tool("export_regions", small_region())
        record["result"]["axes"][0]["values"][0] += 1e-15
        with self.assertRaises(SpecError):
            replay(record)

    def test_budget_residuals_are_errors_not_policy_limits(self):
        # A residual can be a bare field or the last part of a named equation.
        # Reproduce cross-platform roundoff on both live and archived results.
        for rel, fields in (
            ("v2.0/ramsey/record.json", ("budget",)),
            ("v1.2/households.json", ("households.A.budget", "households.B.budget")),
            ("v1.3/economic_system.json", ("household.budget",)),
        ):
            with self.subTest(example=rel):
                record = json.loads((ROOT / "docs/evidence" / rel).read_bytes())
                solution = record["result"]["solution"]
                residuals = solution["checks"]["residuals"]
                for key in fields:
                    residuals[key] += 4e-16
                if "baseline_checks" in solution:
                    solution["baseline_checks"]["residuals"]["budget"] = 0.0
                self.assertEqual(replay(record)["status"], "reproduced")
                residuals[fields[0]] = 2e-13
                with self.assertRaises(SpecError) as err:
                    replay(record)
                self.assertEqual(err.exception.code, "replay_mismatch")
                self.assertTrue(err.exception.path.endswith(".residuals." + fields[0]))

    def test_constructed_zero_fiscal_accounts_stay_exact(self):
        raw = (ROOT / "docs/evidence/v1.2/instrument_mix.json").read_bytes()
        for path in (("candidate",), ("checks", "residuals")):
            record = json.loads(raw)
            row = record["result"]["solution"]
            for key in path:
                row = row[key]
            self.assertEqual(row["government_balance"], 0)
            row["government_balance"] = 1e-16
            with self.subTest(path=path), self.assertRaises(SpecError) as err:
                replay(record)
            self.assertTrue(err.exception.path.endswith(".government_balance"))

    def test_underflow_does_not_pass_zero_budget(self):
        source = small_region()
        source["axes"] = source["axes"][:2]
        source.update(rate=5e-324, budget=0)
        points = call_tool("scan_regions", source)["points"]
        self.assertIn("unsolved", [p["status"] for p in points])
        self.assertFalse(any(p["within_budget"] for p in points))

    def test_cli_and_non_feasible_choice(self):
        def run(*args, data=None):
            proc = subprocess.run(
                [sys.executable, "-m", "econspec", *args],
                cwd=ROOT,
                check=False,
                capture_output=True,
                input=json.dumps(data) if data else None,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "choices"
            source = json.loads((ROOT / "examples/budget_choice.json").read_text())
            source["domain"]["lower"] = 0.1
            source["budget"] = 0
            run("choose", "-", "--output", path, data=source)
            record = run("choose", "-", "--record", data=source)
            self.assertIsNone(record["result"]["robust"]["candidate"])
            self.assertEqual(record, json.loads((path / "record.json").read_text()))
            self.assertIn("未找到可行样本", (path / "index.html").read_text())
            rows = list(csv.DictReader(io.StringIO((path / "points.csv").read_text())))
            self.assertTrue(all(row["status"] == "infeasible" for row in rows))
            self.assertEqual(run("verify-report", path)["verified_files"], 3)
            self.assertEqual(run("replay", path / "record.json")["status"], "reproduced")
