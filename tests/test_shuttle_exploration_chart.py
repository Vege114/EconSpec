"""Data fidelity, layout and read-only byte verification for the exploration SVG."""

import csv
import re
import runpy
import subprocess
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "shuttle_exploration_chart.py"
DATA = ROOT / "docs" / "evidence" / "v3.0" / "exploration"
SVG = DATA / "signs.svg"
NS = "{http://www.w3.org/2000/svg}"


class TestShuttleExplorationChart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chart = ET.parse(SVG).getroot()
        cls.rows = cls.chart.findall(f".//{NS}g[@data-intercept]")
        with (DATA / "points.csv").open(encoding="utf-8", newline="") as stream:
            cls.points = list(csv.DictReader(stream))

    def test_regenerate_and_reject_byte_drift(self):
        subprocess.run([sys.executable, "-I", str(TOOL), "--check"], check=True)
        original = SVG.read_bytes()
        # Simulate a single extra byte without touching the archive or a temporary file.
        module = runpy.run_path(str(TOOL))
        with patch.object(sys, "argv", [str(TOOL), "--check"]), \
                patch.object(Path, "read_bytes", return_value=original + b"\n"), \
                patch.object(Path, "write_bytes") as write, patch.object(sys, "stderr"):
            with self.assertRaises(SystemExit) as exc:
                module["main"]()
            self.assertEqual(exc.exception.code, 2)
            write.assert_not_called()
        self.assertEqual(SVG.read_bytes(), original)

    def test_observations_and_zero(self):
        self.assertEqual(len(self.rows), 21)
        self.assertEqual([r.get("data-intercept") for r in self.rows],
                         [p["A_H"] for p in self.points])
        reversals = [r for r in self.rows if r.get("data-reversal") == "true"]
        self.assertEqual([r.get("data-intercept") for r in reversals],
                         ["3.19375", "3.20", "3.25", "3.275"])
        self.assertIn("最小反转点", "".join(reversals[0].itertext()))
        text = "".join(self.chart.itertext())
        for phrase in ("未取样", "0.10 元", "（元）", "一阶候选"):
            self.assertIn(phrase, text)
        zero = self.chart.find(f".//{NS}path[@id='zero']")
        self.assertRegex(zero.get("d"), r"^M420\.000 148V758$")
        self.assertIsNone(self.chart.find(f".//{NS}polyline"))

    def test_amounts_positions_and_spacing(self):
        previous = 0
        for row, point in zip(self.rows, self.points):
            labels = row.findall(f"{NS}text")
            key = point["A_H"]
            self.assertEqual(labels[0].text, key)
            circle = row.find(f"{NS}circle")
            y = int(circle.get("cy"))
            self.assertGreaterEqual(y-previous, 28)
            previous = y
            x = []
            for i, level in enumerate(("low", "high")):
                value = Decimal(point[level + "_delta_riders"]) * 10000
                label = labels[-2+i]
                self.assertEqual(label.text, f"{value:+.2f}".replace("-", "−"))
                self.assertEqual(label.get("fill"), "#007c6d" if value > 0 else "#b14128")
                x.append(f"{420 + value / 2:.3f}")
            self.assertEqual(row.get("data-reversal"), point["reversal"].lower())
            self.assertEqual(circle.get("cx"), x[0])
            connector, diamond = row.findall(f"{NS}path")
            self.assertEqual(connector.get("d"), f"M{x[0]} {y}H{x[1]}")
            self.assertTrue(diamond.get("d").startswith(f"M{x[1]} {y-7}l"))
            # Two marks fit within this row without covering each other or either label.
            self.assertGreater(abs(float(x[0])-float(x[1])), 13)
            self.assertGreater(min(map(float, x)), 185)
            self.assertLess(max(map(float, x)), 672)

    def test_label_bounds(self):
        # Conservative width estimates for the short CJK headings and tabular numerals.
        width, height = (int(self.chart.get(k)) for k in ("width", "height"))
        boxes = []
        for label in self.chart.iter(f"{NS}text"):
            x, y, size = (float(label.get(k)) for k in ("x", "y", "font-size"))
            span = sum(0.64 if re.match(r"[\x00-\x7f−ρ]", c) else 1.0
                       for c in label.text) * size
            x -= {"middle": 0.5, "start": 0, "end": 1}[label.get("text-anchor")] * span
            top, bottom = y-0.92*size, y+0.26*size
            self.assertTrue(0 <= x < x+span <= width and 0 <= top < bottom <= height,
                            label.text)
            for left, right, up, down, other in boxes:
                self.assertTrue(x+span <= left or x >= right or top >= down or bottom <= up,
                                (label.text, other))
            boxes.append((x, x+span, top, bottom, label.text))


if __name__ == "__main__":
    unittest.main()
