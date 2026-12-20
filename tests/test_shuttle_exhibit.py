"""Reconciliation and byte-for-byte checks for the offline v3.0 exhibit."""

import contextlib
import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

from tools import shuttle_exhibit as exhibit

AUDIT = exhibit.EVIDENCE / "audit"


class ShuttleExhibitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = exhibit.load_data(AUDIT)

    def test_all_ten_predeclared_differences_in_yuan(self):
        expected = {
            "G0": (-308.78, -424.66),
            "G1": (-200.65, -392.17),
            "G2": (33.22, 133.19),
            "G3": (-137.30, -335.61),
            "G4": (-288.01, -288.80),
        }
        self.assertEqual(set(self.data), set(expected))
        for group, pair in expected.items():
            for mode, amount in zip(("low", "high"), pair):
                with self.subTest(group=group, mode=mode):
                    case = self.data[group][mode]
                    delta = case["delta"][-1]
                    self.assertEqual(round(delta["cs_total"], 2), amount)
                    self.assertGreater(delta["cs_out"], 0)
                    self.assertLess(delta["cs_in"], 0)
                    for side in ("base", "policy", "delta"):
                        rows = case[side]
                        self.assertEqual(len(rows), 5)
                        for key in exhibit.METRICS:
                            self.assertAlmostEqual(sum(t[key] for t in rows[:4]), rows[4][key], 8)
                    for b, p, d in zip(case["base"], case["policy"], case["delta"]):
                        for key in exhibit.METRICS:
                            self.assertAlmostEqual(p[key] - b[key], d[key], 8)
                        self.assertAlmostEqual(d["cs_out"] + d["cs_in"], d["cs_total"], 8)

    def test_currency_volume_and_period_scope(self):
        row = self.data["G0"]["low"]
        self.assertAlmostEqual(row["base"][-1]["cs_total"], 10117.5570168, 6)
        self.assertAlmostEqual(row["policy"][-1]["cs_total"], 9808.7773136, 6)
        self.assertAlmostEqual(row["delta"][-1]["cs_out"], 134.4428775, 6)
        self.assertAlmostEqual(row["delta"][-1]["cs_in"], -443.2225807, 6)
        self.assertAlmostEqual(row["delta"][-1]["loaded_out"], 1.7940165, 6)
        self.assertAlmostEqual(row["delta"][-1]["loaded_in"], -7.5379245, 6)
        self.assertAlmostEqual(row["delta"][-1]["empty_in_peak"], 9.0323195, 6)
        self.assertAlmostEqual(row["delta"][0]["empty_in_peak"], 2.5)
        self.assertAlmostEqual(row["delta"][3]["cs_total"], 42.54921455, 6)
        self.assertEqual(self.data["G2"]["high"]["base"][-1]["empty_in_peak"], 0)

    def test_inconsistent_sources_cannot_be_silently_plotted(self):
        original = exhibit._index

        def changed(path, *keys):
            rows = original(path, *keys)
            if path.name == "periods.csv":
                rows["g2_high_policy", "2"]["loaded_in"] = "0"
            return rows

        with (
            patch.object(exhibit, "_index", changed),
            self.assertRaisesRegex(ValueError, "g2_high_policy period totals"),
        ):
            exhibit.load_data(AUDIT)

    def test_standalone_html_and_svg(self):
        html = exhibit.render_html(self.data)
        payload = html.split('id="audit-data">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(payload), self.data)
        for href in ("design/approval.md", "audit/effects.csv", "portable.zip", "effects.svg"):
            self.assertIn(f'href="{href}"', html)
        for token in ("http://", "https://", "fetch(", "XMLHttpRequest", " src="):
            self.assertNotIn(token, html)
        svg = ET.fromstring(exhibit.render_svg(self.data))
        labels = [el.text for el in svg.iter("{http://www.w3.org/2000/svg}text")]
        for key, group in self.data.items():
            self.assertIn(key, labels)
            for mode in exhibit.MODES:
                self.assertIn(exhibit._signed(group[mode]["delta"][-1]["cs_total"]), labels)

    def test_reproduction_and_nonwriting_byte_check(self):
        self.assertTrue(exhibit.build(AUDIT, exhibit.EVIDENCE, check=True))
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            self.assertTrue(exhibit.build(AUDIT, out))
            self.assertTrue(exhibit.build(AUDIT, out, check=True))
            path = out / "effects.svg"
            altered = path.read_bytes().replace(b"\n", b"\r\n")
            path.write_bytes(altered)
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertFalse(exhibit.build(AUDIT, out, check=True))
            self.assertEqual(path.read_bytes(), altered)


if __name__ == "__main__":
    unittest.main()
