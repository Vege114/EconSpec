"""Public BEA example, alternative settings and integrity of all offline outputs."""

import csv
import hashlib
import json
import math
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from econspec import SpecError, call_tool
from econspec.analysis_report import save_report, verify_report
from econspec.jsonio import decode_json

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "estimation.json"
FILES = {
    "record.json",
    "index.html",
    "data.csv",
    "targets.csv",
    "parameters.csv",
    "holdout.csv",
    "policy.csv",
}


class EstimationReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = decode_json(EXAMPLE.read_bytes())
        cls.record = call_tool("export_estimation", cls.spec)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "report"

    def rows(self, name):
        with (self.path / name).open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            rows = list(reader)
            self.assertEqual(len(set(reader.fieldnames)), len(reader.fieldnames))
            self.assertTrue(all(None not in row and None not in row.values() for row in rows))
            return rows

    def test_estimate_cli_and_offline_report(self):
        def cli(*args):
            run = subprocess.run(
                [sys.executable, "-m", "econspec", *args],
                cwd=ROOT,
                capture_output=True,
                check=False,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            return json.loads(run.stdout)

        output = cli("estimate", EXAMPLE, "--output", self.path)
        self.assertEqual(output["tool"], "estimate_moments")
        self.assertEqual(set(output["files"]), FILES)
        self.assertEqual({p.name for p in self.path.iterdir()}, FILES)
        self.assertEqual(json.loads((self.path / "record.json").read_bytes()), self.record)
        self.assertEqual(cli("verify-report", self.path)["verified_files"], 7)
        self.assertEqual(cli("replay", self.path / "record.json")["status"], "reproduced")
        html = (self.path / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<script", html)
        self.assertIn("default-src 'none'", html)
        for name in FILES - {"index.html"}:
            self.assertIn(f'href="{name}"', html)
        for phrase in (
            "模拟恢复",
            "目标矩",
            "拟合误差",
            "留出检验",
            "年度数据",
            "分块重抽样",
            "养老金政策",
            "识别局限",
            "稳态代表代",
            "第 0 期出生者",
            "0.33623025",
            "8.92764%",
        ):
            self.assertIn(phrase, html)
        self.assertNotIn("与发布时的参考快照不一致", html)
        self.assertIn(self.spec["source"]["assets"]["rows_sha256"], html)
        with self.assertRaisesRegex(SpecError, "new report"):
            save_report(self.path, self.record)

    def test_data_csv_reconstructs_raw_series_and_each_share(self):
        save_report(self.path, self.record)
        data = self.rows("data.csv")
        self.assertEqual([int(x["year"]) for x in data], list(range(1991, 2026)))
        self.assertEqual(
            [row["window"] for row in data], ["early"] * 15 + ["late"] * 15 + ["holdout"] * 5
        )
        stock = "k1pnofi2es00"
        raw = {}
        for row in data:
            year = int(row["year"])
            for code in ("A455RC", "B456RC", "A460RC", "W325RC", "W326RC"):
                raw[code, year] = int(row[code])
            first, last = int(row[stock + "_open"]), int(row[stock + "_close"])
            self.assertEqual(raw.setdefault((stock, year - 1), first), first)
            raw[stock, year] = last
            income = int(row["A455RC"]) - int(row["W325RC"])
            self.assertEqual(int(row["factor_income"]), income)
            self.assertEqual(float(row["average_stock"]), (first + last) / 2)
            self.assertAlmostEqual(float(row["stock_to_income"]), (first + last) / (2 * income))
            for code, share in (
                ("B456RC", "depreciation_share"),
                ("A460RC", "labor_share"),
                ("W326RC", "net_surplus_share"),
            ):
                self.assertAlmostEqual(float(row[share]), int(row[code]) / income)
            self.assertLessEqual(abs(int(row["accounting_gap"])), 1)
        self.assertEqual(len(raw), 211)
        for source in ("nipa", "assets"):
            for code, year, amount in csv.reader(self.spec["source"][source]["rows"]):
                self.assertEqual(raw[code, int(year)], int(amount.replace(",", "")))

    def test_weighted_targets_simulation_and_uncertainty(self):
        save_report(self.path, self.record)
        targets = self.rows("targets.csv")
        estimates = {row["case"]: row for row in self.rows("parameters.csv")}
        self.assertEqual(len(targets), 16)
        self.assertEqual(set(estimates), {"simulation", "estimated", "late_weight_x4", "markup"})
        proof = estimates["simulation"]
        self.assertEqual(proof["alpha"], proof["truth_alpha"])
        self.assertEqual(proof["annual_depreciation"], proof["truth_annual_depreciation"])
        self.assertEqual(float(proof["max_parameter_error"]), 0)
        base = estimates["estimated"]
        self.assertEqual(base["draws"], "499")
        self.assertAlmostEqual(float(base["alpha_p025"]), 0.33052209)
        self.assertAlmostEqual(float(base["annual_depreciation_p975"]), 0.09070474)
        self.assertEqual(base["objective"], estimates["markup"]["objective"])
        self.assertNotEqual(base["alpha"], estimates["markup"]["alpha"])
        for case, row in estimates.items():
            moments = [t for t in targets if t["case"] == case]
            self.assertEqual(len(moments), 4)
            total = 0
            for moment in moments:
                error = float(moment["fitted"]) - float(moment["target"])
                self.assertAlmostEqual(float(moment["error"]), error)
                weighted = float(moment["weight"]) * error**2
                self.assertAlmostEqual(float(moment["weighted_squared_error"]), weighted)
                total += weighted
            self.assertAlmostEqual(float(row["objective"]), total)

    def test_holdout_recalculation_and_cohort_reversals(self):
        save_report(self.path, self.record)
        held = self.rows("holdout.csv")
        self.assertEqual(len(held), 15)
        for key in ("labor_share", "depreciation_share", "net_surplus_share"):
            rows = [row for row in held if row["moment"] == key]
            self.assertEqual([int(row["year"]) for row in rows], list(range(2021, 2026)))
            errors = [float(row["fitted"]) - float(row["actual"]) for row in rows]
            for row, err in zip(rows, errors):
                self.assertAlmostEqual(float(row["error"]), err)
                self.assertAlmostEqual(float(row["mean_error"]), sum(errors) / 5)
                self.assertAlmostEqual(
                    float(row["rmse"]), math.sqrt(sum(x * x for x in errors) / 5)
                )
        policies = {row["case"]: row for row in self.rows("policy.csv")}
        self.assertEqual(len(policies), 6)
        for row in policies.values():
            self.assertAlmostEqual(
                float(row["period_depreciation"]),
                1 - (1 - float(row["annual_depreciation"])) ** int(row["years_per_period"]),
            )
            self.assertLess(float(row["equation_residual"]), 1e-10)
        self.assertLess(float(policies["estimated"]["ce_steady"]), 0)
        self.assertGreater(float(policies["markup"]["ce_steady"]), 0)
        self.assertEqual(policies["markup"]["reversed_steady"], "True")
        self.assertEqual(policies["alternative_period"]["reversed_birth_0"], "True")
        self.assertEqual(policies["estimated"]["preferred_birth_0"], "policy")

    def test_alternative_dates_tied_policy_and_escaped_source(self):
        spec = deepcopy(self.spec)
        spec["design"].update(early_end=2002, fit_end=2018)
        spec["design"]["weights"]["late"]["labor_share"] = "3/2"
        spec["design"]["bootstrap"]["draws"] = 99
        spec["policy"]["parameters"]["payroll_tax"] = "1/10"
        source = spec["source"]["nipa"]
        source["last_modified"] = "</td><script>alert(1)</script>"
        source["rows"].reverse()
        source["rows_sha256"] = hashlib.sha256(
            ("\n".join(source["rows"]) + "\n").encode()
        ).hexdigest()
        save_report(self.path, call_tool("export_estimation", spec))
        self.assertEqual(verify_report(self.path)["verified_files"], 7)
        self.assertEqual(len(self.rows("holdout.csv")), 21)
        self.assertEqual(self.rows("data.csv")[-1]["A455RC"], "15736706")
        html = (self.path / "index.html").read_text(encoding="utf-8")
        self.assertIn("参考快照不一致", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script", html)
        self.assertIn("1991–2002", html)
        self.assertIn("2019–2025", html)
        self.assertIn("99 次", html)
        self.assertIn("未发现严格反转", html)
        self.assertIn("待定", html)
        for row in self.rows("policy.csv"):
            self.assertEqual(row["preferred_initial_old"], "unresolved")
            self.assertEqual(row["reversed_steady"], "False")

    def test_verify_report_rejects_every_changed_file_and_inconsistent_rebuild(self):
        save_report(self.path, self.record)
        for name in sorted(FILES):
            with self.subTest(name=name):
                file = self.path / name
                original = file.read_bytes()
                file.write_bytes(original + b" ")
                with self.assertRaises(SpecError) as err:
                    verify_report(self.path)
                self.assertEqual(err.exception.path, name)
                file.write_bytes(original)
        # Re-rendering every file from a subtly altered point cannot defeat the independent audit.
        bad = deepcopy(self.record)
        estimate = bad["result"]["estimate"]["parameters"]
        estimate["alpha"] = math.nextafter(estimate["alpha"], 1.0)
        forged = self.path.parent / "regenerated"
        save_report(forged, bad)
        with self.assertRaises(SpecError) as err:
            verify_report(forged)
        self.assertEqual(err.exception.code, "replay_mismatch")
