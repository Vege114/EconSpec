"""Cohorts, periods and asymptotic comparisons must retain their economic meaning."""

import json
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, olg, replay
from tests.test_interfaces import cli

ROOT = Path(__file__).resolve().parents[1]


def load(stem):
    return json.loads((ROOT / "examples" / (stem + ".json")).read_text())


def single(observation, metric, stem=None):
    spec = load("pension_claim")
    spec["domain"].update(values=["1/5"], enclose=False)
    spec["comparison"].update(observation=observation, metric=metric)
    if stem:
        spec["model"] = load(stem)
    return spec


def run(args):
    return call_tool("test_proposition", args)


class DynamicClaims(unittest.TestCase):
    def test_grid_and_endpoint_evidence(self):
        spec = load("pension_claim")
        result = run(spec)
        self.assertEqual(result["conjecture"], spec["comparison"]["conjecture"])
        self.assertEqual(result["status"], "counterexample")
        self.assertEqual(result["revision"]["holds_at"], ["27/100", "1/3"])
        self.assertEqual(result["revision"]["fails_at"], ["1/6", "1/5", "1/4"])
        self.assertEqual(result["witness"]["value"], "1/6")
        self.assertEqual(
            result["evidence_levels"],
            {"grid": "counterexample", "continuous": "partial", "lean": "not_checked"},
        )
        self.assertLess(
            1 - Fraction(result["enclosure"]["certified_fraction"]), Fraction(1, 10_000_000)
        )
        expected = [
            (5.776, 1.565, 0.464),
            (5.557, 0.967, -0.433),
            (5.198, 0.194, -1.699),
            (5.047, -0.083, -2.188),
            (4.545, -0.864, -3.705),
        ]
        for row, values in zip(result["points"], expected, strict=True):
            self.assertTrue(row["checks"]["lifetime"])
            self.assertLess(row["max_lifetime_error"], 1e-12)
            for k, n in zip(("initial_old", "birth_zero", "steady"), values, strict=True):
                self.assertAlmostEqual(row["policy_cev_vs_baseline"][k] * 100, n, delta=0.0005)
        (b,) = result["boundaries"]
        self.assertTrue(
            0.263902 < float(Fraction(b["lower"])) < float(Fraction(b["upper"])) < 0.263904
        )
        self.assertLessEqual(b["width"], 1e-9)
        self.assertIsNone(b["unique"])
        self.assertGreater(b["gaps"][0], result["tolerance"])
        self.assertLess(b["gaps"][1], -result["tolerance"])
        for e, key in zip(b["endpoints"], ("lower", "upper"), strict=True):
            self.assertEqual(e["value"], b[key])
            self.assertTrue(e["checks"]["lifetime"]["valid"])
            self.assertTrue(olg.verify(olg.parse(e["model"]), e["solutions"])["valid"])

    def test_age_and_time_differ(self):
        for obs, positive in [("initial_old", True), ({"birth": 0}, True), ("steady", False)]:
            spec = single(obs, "consumption_equivalent")
            forward = run(spec)["points"][0]["gap"]
            self.assertEqual(forward > 0, positive)
            spec["comparison"].update(left="baseline", right="policy")
            reverse = run(spec)["points"][0]["gap"]
            self.assertAlmostEqual((1 + forward) * (1 + reverse), 1)
        for metric in ("retirement_consumption", "young_consumption", "delta_W", "W", "saving"):
            self.assertEqual(run(single({"birth": 7}, metric))["unsolved"], [])
        self.assertEqual(run(single({"period": 0}, "capital"))["status"], "undetermined")
        self.assertLess(run(single({"period": 1}, "capital"))["points"][0]["gap"], 0)

    def test_other_paths_and_replay(self):
        for stem, ob, metric in [
            ("ramsey", {"period": 4}, "output"),
            ("ramsey", "steady", "capital"),
            ("ramsey", "lifetime", "W"),
            ("knowledge_growth", {"period": 4}, "innovation_compute"),
            ("knowledge_growth", "steady", "long_run_growth"),
            ("knowledge_growth", "lifetime", "W"),
        ]:
            with self.subTest(stem=stem, ob=ob):
                spec = single(ob, metric, stem)
                result = run(spec)
                self.assertEqual(result["unsolved"], [])
                gap = result["points"][0]["gap"]
                spec["comparison"].update(quantifier="exists", relation="gt" if gap > 0 else "lt")
                record = call_tool("export_proposition", spec)
                if abs(gap) > 1e-12:
                    self.assertEqual(record["result"]["status"], "witness")
                self.assertEqual(replay(record)["status"], "reproduced")

    def test_missing_points_and_inconclusive_interval(self):
        spec = single({"birth": 0}, "consumption_equivalent")
        spec["domain"]["values"] = [0, "1/5", "1/3", 1]
        result = run(spec)
        self.assertEqual(len(result["unsolved"]), 2)
        self.assertEqual(len(result["unresolved_intervals"]), 2)
        self.assertEqual(len(result["boundaries"]), 1)
        spec["domain"]["values"] = ["1/5", "1/3"]
        spec["comparison"]["tolerance"] = 1
        result = run(spec)
        self.assertEqual(result["status"], "undetermined")
        self.assertEqual(result["revision"]["holds_at"], [])
        with patch("econspec.dynamic_claim.lifetime.audit", return_value={"valid": False}):
            result = run(spec)
        self.assertIsNone(result["witness"])
        self.assertFalse(result["boundaries"])
        self.assertTrue(result["unsolved"])

    def test_invalid_observations(self):
        for ob, metric in [
            ({"birth": True}, "W"),
            ({"period": 8}, "output"),
            ({"birth": -1}, "delta_W"),
            ("steady", "invalid"),
            ({"birth": 0, "period": 0}, "saving"),
            ({"period": 0}, "delta_W"),
            ("birth", "W"),
            ("lifetime", "W"),
            (["steady"], "W"),
            ({"birth": 0}, []),
        ]:
            with self.subTest(ob=ob), self.assertRaises(SpecError):
                run(single(ob, metric))
        for key, value in (
            ("observation", "steady"),
            ("conjecture", " "),
            ("left", "baseline"),
            ("metric", "saving"),
        ):
            args = load("pension_claim")
            args["comparison"][key] = value
            with self.assertRaises(SpecError):
                run(args)
        for key, value in (
            ("enclose", 1),
            ("parameter", "payroll_tax"),
            ("parameter", {}),
            ("values", [0, "1/2"]),
        ):
            args = load("pension_claim")
            args["domain"][key] = value
            with self.assertRaises(SpecError):
                run(args)

    def test_cli_archived_solutions_and_tampering(self):
        path = ROOT / "examples/pension_claim.json"
        proc = cli("claim", str(path), "--record")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        record = json.loads(proc.stdout)
        self.assertEqual(replay(record)["status"], "reproduced")
        row = record["result"]["boundaries"][0]["endpoints"][0]
        row["solutions"]["policy"]["path"][0]["capital"] += 1e-14
        with self.assertRaises(SpecError) as error:
            replay(record)
        self.assertIn("endpoints[0].solutions.policy", error.exception.path)
