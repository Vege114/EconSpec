"""End-to-end model, report, and provenance checks. No article file required."""

import csv
import io
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from econspec import SpecError, call_tool, replay
from econspec.data_compute import METRICS, REGIMES, Parameters, solve
from econspec.decimal_audit import reference
from econspec.jsonio import decode_json
from econspec.report import artifacts, lab_data, save_report
from tests.test_interfaces import cli, request


class ReplicationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = lab_data()

    def test_table_discrepancies_are_preserved(self):
        data = self.data
        self.assertEqual(data["model"], Parameters().to_dict())
        for name in REGIMES:
            self.assertEqual(data["baseline"][name], solve(Parameters(), name))
            self.assertLess(data["independent_check"][name]["max_absolute_error"], 1e-13)
        for table, expected in zip(
            data["tables"].values(), ((13, 14), (20, 28), (0, 16), (12, 16)), strict=True
        ):
            self.assertEqual((table["matched"], table["total"]), expected)
            for c in table["cells"]:
                self.assertEqual(c["error"], c["computed"] - c["published"])
                self.assertEqual(c["passed"], abs(c["error"]) <= 0.00005)
        self.assertFalse(data["summary"]["mixed_identity"]["rounding_compatible"])
        self.assertAlmostEqual(data["elasticity"]["eta"], 0.61202767429484)
        self.assertEqual(data["elasticity"]["used"], 0.65)
        self.assertEqual(data["elasticity"]["reported"], 0.6494)

    def test_independent_figure_samples(self):
        figures = self.data["figures"]
        refs = [c for fig in figures.values() for c in fig["printed"]["checks"]]
        self.assertEqual(len(refs), 178)
        panels = {(c["figure"], c["metric"], c["parameter"]) for c in refs}
        self.assertEqual(len(panels), 38)
        self.assertEqual(
            len({(c["figure"], c["metric"], c["parameter"], c["x"], c["regime"]) for c in refs}),
            178,
        )
        base = [c for c in refs if c["figure"] <= 7]
        self.assertEqual(len(base), 108)
        self.assertTrue(all(c["passed"] for c in base))
        self.assertTrue(all(c["tolerance"] > 0 for c in refs))
        for num, variant in figures.items():
            for mode, z in variant.items():
                with self.subTest(figure=num, mode=mode):
                    self.assertLess(z["max_residual"], 1e-10)
                    self.assertEqual(
                        sum(abs(c["computed"] - c["y"]) <= c["tolerance"] for c in z["checks"]),
                        z["matched"],
                    )
        self.assertEqual([f["matched"] for f in figures["9"].values()], [1, 14, 28, 34])
        self.assertEqual([f["matched"] for f in figures["10"].values()], [0, 15, 15, 33])
        failures = [c for c in figures["10"]["figure"]["checks"] if not c["passed"]]
        self.assertTrue(all(c["regime"] == "open" and c["metric"] == "W" for c in failures))

    def test_derived_thresholds_and_separate_chart_welfare(self):
        self.assertAlmostEqual(self.data["summary"]["crossings"]["eta1"]["x"], 0.7752257228)
        self.assertAlmostEqual(self.data["summary"]["crossings"]["eta2"]["x"], 0.5196432771)
        nine = self.data["figures"]["9"]
        self.assertEqual(nine["foc"]["series"], nine["figure"]["series"])
        self.assertEqual(nine["figure"]["evaluated_keys"], {"W": "W_chart"})
        self.assertEqual(nine["printed"]["evaluated_keys"], {})
        for fig in nine.values():
            for pt in fig["series"][0]["points"]:
                for r in REGIMES:
                    self.assertAlmostEqual(pt[r]["W"], pt[r]["log_c"] + pt[r]["privacy"])

    def test_every_baseline_curve_point_with_decimal_newton(self):
        # All grid values, distinct from the limited image-based spot checks.
        tested = 0
        for number in ("2", "3", "4", "5", "6", "7"):
            figure = self.data["figures"][number]["printed"]
            for group in figure["series"]:
                parameter = group["parameter"]
                for point in group["points"]:
                    p = {**figure["parameters"], parameter: point["x"]}
                    for regime in REGIMES:
                        with self.subTest(
                            figure=number, key=parameter, x=point["x"], regime=regime
                        ):
                            audit = reference(p, regime)
                            self.assertLessEqual(Decimal(audit["gradient_norm"]), Decimal("1e-45"))
                            for metric in METRICS:
                                high = Decimal(audit["values"][metric])
                                fast = Decimal.from_float(point[regime][metric])
                                self.assertLess(abs(high - fast), Decimal("1e-12"), metric)
                                tested += 1
        self.assertEqual(tested, 7210)

    def test_offline_files_and_safe_regeneration(self):
        files = artifacts(self.data)
        self.assertIn('id="payload"', files["index.html"])
        self.assertNotIn('src="/', files["index.html"])
        self.assertNotIn('href="/paper.css"', files["index.html"])
        self.assertEqual(json.loads(files["results.json"]), self.data)
        self.assertEqual(
            replay(decode_json(files["baseline.json"].encode()))["status"], "reproduced"
        )
        self.assertEqual(len(list(csv.DictReader(io.StringIO(files["tables.csv"])))), 74)
        rows = list(csv.DictReader(io.StringIO(files["curves.csv"])))
        self.assertTrue(all(set(METRICS) <= set(r) for r in rows))
        self.assertTrue(
            any(
                r["figure"] == "9" and r["mode"] == "figure" and r["W"] != r["W_plotted"]
                for r in rows
            )
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            save_report(out, self.data)
            save_report(out, self.data)
            index = out / "index.html"
            index.write_text("local notes", encoding="utf-8")
            with self.assertRaises(SpecError):
                save_report(out, self.data)
            self.assertEqual(index.read_text(), "local notes")


class PaperInterfaces(unittest.TestCase):
    def test_cli_and_replay(self):
        p = cli("reproduce", "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        report = json.loads(p.stdout)
        self.assertEqual(report["proof"]["status"], "unchecked")
        self.assertEqual(report["tables"]["2"], {"matched": 13, "total": 14})
        raw = cli("solve", "examples/data_compute.json")
        self.assertEqual(json.loads(raw.stdout), report["baseline"])
        args = call_tool("data_compute_example", {})
        for name in ("compile_model", "solve_equilibrium"):
            result = call_tool(name, args)
            rec = {"tool": name, "arguments": args, "result": result}
            parsed = decode_json(json.dumps(rec).encode())
            self.assertEqual(replay(parsed)["status"], "reproduced")
            parsed["result"]["Gamma"] = True
            with self.assertRaisesRegex(SpecError, "Gamma"):
                replay(parsed)

    def test_http_and_verification(self):
        for route in (
            "/data-compute",
            "/DataCompute.lean",
            "/paper.js",
            "/paper.css",
            "/data_compute.json",
        ):
            self.assertEqual(request(route)[0], 200)
        status, body = request("/paper.json")
        self.assertEqual(status, 200)
        data = json.loads(body)
        args = {"model": data["model"]}
        code, raw = request("/api/solve_equilibrium", json.dumps(args).encode())
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw), data["baseline"])
        check = {**args, "regime": "market", "candidate": data["baseline"]["market"]}
        self.assertTrue(call_tool("verify_data_compute", check)["valid"])
        check["candidate"]["d"] += 0.1
        self.assertFalse(call_tool("verify_data_compute", check)["valid"])
        self.assertEqual(request("/api/verify_data_compute", json.dumps(check).encode())[0], 200)
        for tool, payload in (
            ("reproduce_paper", {"section": "figure1"}),
            ("check_paper_lean", {"source": "#eval 1"}),
            ("verify_data_compute", {**args, "regime": "market", "candidate": {}}),
            ("scan_data_compute", {**args, "parameter": "N", "values": [0]}),
        ):
            status, body = request("/api/" + tool, json.dumps(payload).encode())
            self.assertEqual(status, 400)
            self.assertIn("error", json.loads(body))
