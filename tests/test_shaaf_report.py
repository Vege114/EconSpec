import csv
import io
import json
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from tools import report_shaaf as report


class ShaafReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = report.build()
        cls.data = json.loads(cls.files["comparisons.json"])

    def test_publication(self):
        for name, content in self.files.items():
            self.assertEqual(content, (report.EVIDENCE / name).read_bytes(), name)
        self.assertEqual(self.data["parameters_fitted_to_targets"], [])
        self.assertEqual(self.data["prediction_commit"], report.LOCK)

    def test_separate_interpretations(self):
        primary = self.data["primary"]["by_group"]
        self.assertEqual(primary["table_direct"]["match"], 132)
        self.assertEqual(
            primary["table_assumption"],
            {"total": 132, "match": 69, "mismatch": 61, "unavailable": 2},
        )
        self.assertEqual(primary["steady_primary"]["match"], 2)
        self.assertEqual(primary["steady_alternative"]["mismatch"], 2)
        self.assertEqual(primary["figure_6"]["unavailable"], 40)
        self.assertEqual(primary["figure_7"]["match"], 1)
        alternative = self.data["alternative"]
        self.assertEqual(
            alternative["figure_7"], {"total": 36, "match": 34, "mismatch": 0, "unavailable": 2}
        )
        for col in ("Gk1", "Gk2"):
            self.assertEqual(alternative["table"][col]["match"], 33)

    def test_outputs(self):
        rows = list(csv.DictReader(io.StringIO(self.files["comparisons.csv"].decode())))
        self.assertEqual(
            len(rows), sum(len(self.data[label]["records"]) for label in ["primary", "alternative"])
        )
        observed = [
            r
            for r in rows
            if r["group"] == "table_assumption" and r["k"] == "4" and r["column"] == "Gk1"
        ]
        self.assertEqual([r["status"] for r in observed], ["mismatch", "match"])
        for item, expected in zip(observed, [0.15, 0.6], strict=True):
            self.assertAlmostEqual(float(item["prediction"]), expected, places=12)
        svg = ET.fromstring(self.files["growth.svg"])
        self.assertEqual(len(svg.findall(".//{*}polyline")), 4)
        self.assertEqual(len(svg.findall(".//{*}circle/{*}title")), 68)

    def test_reject_changed_target_or_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "docs/evidence/v2.5"
            base.mkdir(parents=True)
            lock = report.EVIDENCE / "prediction-lock.json"
            shutil.copyfile(lock, base / lock.name)
            for key in json.loads(lock.read_bytes())["files"]:
                (root / key).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(report.ROOT / key, root / key)
            (base / "targets.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "sealed source"):
                report._locked(root)
            (base / "input-map.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "Frozen input"):
                report._locked(root)
