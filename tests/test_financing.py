"""Financing with an endogenous data-income tax base."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from econspec import SpecError, call_tool, financing, replay
from econspec.analysis_report import save_report, verify_report
from econspec.jsonio import MAX_INPUT, decode_json, encode_json


def example():
    return decode_json(
        (Path(__file__).resolve().parents[1] / "examples/income_financing.json").read_bytes()
    )


class Funding(unittest.TestCase):
    def test_capacity_reversal_and_independent_cash_flows(self):
        record = call_tool("export_financing", example())
        result = record["result"]
        self.assertEqual(result["summary"]["reversals"], [0, 1, 2, 3])
        self.assertEqual(result["summary"]["unresolved"], 0)
        first = result["cases"][0]
        initial = first["reference"]
        root = first["candidates"][0]
        self.assertAlmostEqual(initial["delta_W"], 0.0221802916)
        self.assertAlmostEqual(root["point"]["rate"], 0.1585381105)
        self.assertAlmostEqual(root["delta_W"], -0.00848556989)
        self.assertNotEqual(root["point"]["tax_base"], first["grid"][0]["tax_base"])
        for case in result["cases"]:
            for choice in case["candidates"]:
                self.assertLessEqual(choice["upper"] - choice["lower"], result["max_width"])
                self.assertLessEqual(choice["upper_gap"] * choice["lower_gap"], 0)
                m = choice["model"]
                z = choice["candidate"]
                receipts = (
                    m["data_income_tax"] * m["household_data_share"] * z["p_d"] * z["d"]
                    + z["public_data_revenue"]
                    + z["public_rent"]
                )
                self.assertAlmostEqual(receipts, z["subsidy"], delta=1e-9 * z["subsidy"])
                self.assertLessEqual(z["tax"], 0)
                self.assertTrue(
                    call_tool("verify_instruments", {"model": m, "candidate": z})["valid"]
                )
        self.assertEqual(replay(decode_json(encode_json(record).encode()))["status"], "reproduced")
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "funding"
            save_report(folder, record)
            self.assertEqual(verify_report(folder)["verified_files"], 3)
            self.assertIn("15.853811", (folder / "index.html").read_text())
        root["candidate"]["tax"] = -root["candidate"]["tax"]
        with self.assertRaises(SpecError):
            replay(record)

    def test_zero_revenue_no_root_and_zero_subsidy(self):
        spec = example()
        spec["capacities"] = [None]
        spec["model"]["base"]["parameters"] = {"phi": 0}
        case = financing.run(spec)["cases"][0]
        self.assertEqual(case["status"], "no_crossing")
        self.assertTrue(all(row["tax_base"] == 0 and row["gap"] > 0 for row in case["grid"]))
        spec["model"]["subsidies"] = {}
        case = financing.run(spec)["cases"][0]
        self.assertEqual(case["status"], "already_balanced")
        self.assertFalse(case["candidates"])

    def test_public_ownership_and_royalties(self):
        spec = example()
        spec["model"].update(household_data_share="97/100", public_rent_share="1/3")
        cases = financing.run(spec)["cases"]
        self.assertLess(cases[0]["candidates"][0]["point"]["rate"], 0.15853)
        self.assertTrue(cases[-1]["grid"][0]["revenue"] > cases[-1]["grid"][0]["subsidy"])
        self.assertEqual(cases[-1]["status"], "no_crossing")

    def test_missing_evaluation_never_bridged(self):
        spec = {**example(), "steps": 2, "capacities": [None]}
        original = financing._sample

        def with_gap(m, t):
            if 0 < t < 0.45:
                return {"status": "unsolved", "rate": t, "error": {"code": "no_solution"}}
            return original(m, t)

        with patch.object(financing, "_sample", side_effect=with_gap):
            case = financing.run(spec)["cases"][0]
        self.assertEqual(case["status"], "undetermined")
        self.assertFalse(case["candidates"])
        self.assertTrue(case["unresolved_intervals"])

    def test_malformed_inputs_and_max_grid(self):
        spec = example()
        for change in (
            {"upper": 0},
            {"upper": "1"},
            {"steps": True},
            {"steps": 81},
            {"capacities": [0.5, 1]},
            {"model": {**spec["model"], "data_income_tax": 0.1}},
            {"model": {**spec["model"], "innovation_capacity": 1}},
        ):
            with self.subTest(invalid=change), self.assertRaises(SpecError):
                financing.run({**spec, **change})
        spec.update(steps=80, capacities=[None, *[i / 10 for i in range(11, 0, -1)]])
        record = call_tool("export_financing", spec)
        self.assertLess(len(encode_json(record, pretty=True).encode()) + 1, MAX_INPUT)
        self.assertEqual(record["result"]["summary"]["schedules"], 12)
