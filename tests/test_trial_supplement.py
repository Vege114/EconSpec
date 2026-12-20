"""The post-collection case rules applied to constructed records, never real scores."""

import io
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from tests.test_trial_breakdown import synthetic
from tests.test_trial_tables import one, read_csv
from tools import trial_breakdown, trial_tables
from tools import trial_supplement as supplement


class TrialSupplementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        result, receipts, votes = synthetic()
        cls.fixtures = trial_tables.render(result, synthetic=True)
        cls.fixtures.update(trial_breakdown.render(result, receipts, votes))

    def setUp(self):
        context = tempfile.TemporaryDirectory()
        self.addCleanup(context.cleanup)
        self.root = Path(context.name)
        for name, text in self.fixtures.items():
            (self.root / name).write_bytes(text.encode())

    def test_coverage_and_blanks(self):
        files = supplement.render(self.root, synthetic=True)
        rows = read_csv(files, "examples.csv")
        self.assertEqual(tuple(r["label"] for r in rows), supplement.LABELS)
        self.assertEqual([int(r["count"]) for r in rows], [0, 7, 0, 0, 2, 2, 237, 2, 0, 0])
        self.assertTrue(all((r["run"] == "") == (r["count"] == "0") for r in rows))
        self.assertEqual(rows[1]["run"], f"{7:064x}")
        self.assertEqual(rows[6]["run"], f"{5:064x}")
        self.assertEqual(len(read_csv(files, "conditions.csv")), 9)
        group = one(files, "conditions.csv", system="pooled", eligibility="all")
        self.assertEqual((group["n"], group["prior_met"], group["passed"]), ("480", "479", "475"))
        for r in read_csv(files, "conditions.csv"):
            stages = ("passed", "independent_first_failed", "theorem_first_failed")
            self.assertEqual(int(r["prior_met"]), sum(int(r[k]) for k in stages))

    def test_order_and_overlaps(self):
        cells = supplement.reader._read(self.root, "sessions", "id", "system", "arm")
        # Submitted B fails review despite matching values and reproducing.
        row = cells["H0000000000000009", "S1", "B"]
        row.update(first_failed_check="semantics", passed="0")
        cells["H0000000000000009", "S1", "A"]["false_claim"] = "accept"
        row = cells["H000000000000000a", "S2", "C"]
        row.update(first_failed_check="replay", passed="0")
        cells["H000000000000012c", "S1", "A"]["action"] = "abstain"
        examples = supplement._examples(dict(reversed(cells.items())))
        self.assertEqual(supplement._examples(cells), examples)
        rows = {r["label"]: r for r in examples}
        for key in ("A_only", "values_only", "wrong_claim", "outside_scope", "replay"):
            self.assertEqual(rows[key]["count"], 1)
        self.assertEqual(rows["A_only"]["run"], rows["wrong_claim"]["run"])
        self.assertEqual(rows["values_only"]["arm"], "B")

    def test_paired_matrix_and_reordered_input(self):
        files = supplement.render(self.root, synthetic=True)
        svg = files["matched.svg"]
        doc = ET.fromstring(svg)
        self.assertIn("合成资料", svg)
        self.assertNotIn("H00000000", svg)
        self.assertIn(">+35<", svg)
        symbols = sum(len(doc.findall("{*}" + tag)) for tag in ("circle", "g"))
        self.assertEqual(symbols, 480 + 4)
        path = self.root / "sessions.csv"
        header, *rows = path.read_text().splitlines()
        path.write_text("\n".join([header] + rows[::-1]) + "\n", encoding="utf-8")
        self.assertEqual(supplement.render(self.root, synthetic=True), files)
        self.assertNotIn("合成资料", supplement.render(self.root)["matched.svg"])

    def test_coverage_and_eligibility_must_reconcile(self):
        path = self.root / "coverage.csv"
        text = path.read_text().replace("S1,all,240,", "S1,all,239,")
        path.write_bytes(text.encode())
        with self.assertRaisesRegex(ValueError, "mismatch"):
            supplement.render(self.root)
        cells = supplement.reader._read(self.root, "sessions", "id", "system", "arm")
        cells["H0000000000000001", "S2", "C"]["eligible"] = "1"
        with self.assertRaisesRegex(ValueError, "Inconsistent eligibility"):
            supplement._conditions(cells, {})

    def test_no_overwrite_and_exact_check(self):
        output = self.root / "supplement"
        args = ["supplement", str(self.root), "--output", str(output), "--synthetic"]
        with patch.object(sys, "argv", args), redirect_stderr(io.StringIO()):
            supplement.main()
            with self.assertRaises(SystemExit):
                supplement.main()
            args.append("--check")
            supplement.main()
            (output / "examples.csv").write_bytes(b"altered")
            with self.assertRaises(SystemExit):
                supplement.main()
