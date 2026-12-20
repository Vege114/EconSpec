import csv
import io
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from statistics import median

from tools import pilot_exhibits as pilot


class PilotExhibits(unittest.TestCase):
    def test_published_files_and_individual_observations(self):
        data = pilot.build()
        for name, content in data.items():
            self.assertEqual(content.encode(), (pilot.OUTPUT / name).read_bytes(), name)
        cases = list(csv.DictReader(io.StringIO(data["cases.csv"])))
        self.assertEqual(len(cases), 36)
        self.assertEqual(sum(int(r["numeric"]) for r in cases), 414)
        self.assertEqual(sum(int(r["historical_pass"]) for r in cases), 36)
        self.assertEqual(sum(int(r["eligible"]) for r in cases), 12)
        times = list(csv.DictReader(io.StringIO(data["times.csv"])))
        self.assertEqual(len(times), 18)
        for arm, expected in zip("ABC", (0.017556, 0.125448, 4.247278), strict=True):
            subset = [float(r["six_task_seconds"]) for r in times if r["run"][0] == arm]
            self.assertAlmostEqual(median(subset), expected)
        self.assertEqual(len(ET.fromstring(data["times.svg"]).findall(".//{*}circle")), 18)

    def test_first_delivery_digest_is_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "pilot"
            shutil.copytree(pilot.PILOT, base)
            source = base / "submissions/C2/certificate_P0.json"
            source.write_bytes(source.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "Inconsistent"):
                pilot.exhibit(base)
