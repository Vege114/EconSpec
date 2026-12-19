"""Re-run every comparison and distinguish paper mismatches from program agreement."""

import json
from pathlib import Path
from unittest import TestCase

from econspec import replay
from econspec.controls import direct
from tests.test_interfaces import cli


class BenchmarkTests(TestCase):
    def test_published_record(self):
        record = json.loads(
            (Path(__file__).resolve().parents[1] / "docs/evidence/v0.7/benchmark.json").read_text()
        )
        self.assertEqual(replay(record)["status"], "reproduced")
        report = record["result"]
        self.assertEqual(report["comparison_count"], 11)
        self.assertEqual(report["passed_comparisons"], 11)
        self.assertFalse(report["comparison_failures"])
        self.assertEqual(sum(row["matched"] for row in report["comparisons"]), 99)
        self.assertEqual(len(report["negative_controls"]), 5)
        self.assertTrue(
            all(v["rejected"] for r in report["negative_controls"].values() for v in r.values())
        )
        cells = report["published"]["courtault_magnani_A1"]
        for cell, value in zip(cells, (3.29, 11.09), strict=True):
            self.assertAlmostEqual(cell["computed_percent"], value, places=2)
        self.assertEqual(report["published_discrepancies"]["xie_wei_li_tables"]["2"], 1)
        self.assertEqual(report["published"]["figures_9_and_10"]["printed"]["matched"], 1)
        self.assertEqual(report["published"]["figures_9_and_10"]["figure"]["matched"], 67)

    def test_cli_and_independent_controls(self):
        self.assertEqual(direct.test()["passed"], 15)
        run = cli("benchmark")
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        cases = {v["case"]: v for v in result["comparisons"]}
        self.assertEqual(
            cases["benchmark_holdout"]["exact_when_rational"],
            {
                "p.x": "3/5",
                "p.y": "1",
                "income.h1": "4/5",
                "income.h2": "4/5",
                "c.h1.x": "2/3",
                "c.h1.y": "2/5",
                "c.h2.x": "1/3",
                "c.h2.y": "3/5",
            },
        )
        self.assertEqual(cases["benchmark_change"]["exact_when_rational"]["p.x"], "1")
        self.assertEqual(result["counterexample"]["phi"], "1/250")
