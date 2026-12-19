"""Check the two frozen runs against the independent derivation, not solver snapshots alone."""

import json
import unittest
from pathlib import Path

from econspec import SpecError, call_tool, replay

ROOT = Path(__file__).resolve().parents[1]


class HeldOutTests(unittest.TestCase):
    def test_paper_and_perturbation(self):
        for name, p, income, c1, c2 in (
            ("heldout", "2", "4", ["1"] * 3, ["1"] * 3),
            ("heldout_change", "10/7", "24/7", ["6/5", "6/7", "6/7"], ["4/5", "8/7", "8/7"]),
        ):
            raw = json.loads((ROOT / "examples" / (name + ".json")).read_text())
            record = json.loads((ROOT / "docs/evidence/v0.3" / (name + ".json")).read_text())
            self.assertEqual(raw, record["arguments"]["model"])
            self.assertEqual(replay(record)["status"], "reproduced")
            sol = record["result"]["solution"]
            self.assertEqual(list(sol["prices"].values()), [p, "1", "1"])
            self.assertEqual(list(sol["incomes"].values()), [income] * 2)
            self.assertEqual(list(sol["allocations"]["consumer1"].values()), c1)
            self.assertEqual(list(sol["allocations"]["consumer2"].values()), c2)
            self.assertTrue(sol["checks"]["valid"])
            raw["households"][0]["endowment"]["good1"] += 1
            with self.assertRaises(SpecError) as ctx:
                call_tool("validate_model", {"model": raw})
            self.assertEqual(ctx.exception.path, "model.resources.good1")
            self.assertEqual(ctx.exception.code, "resource_mismatch")
            raw.pop("numeraire")
            with self.assertRaises(SpecError) as ctx:
                call_tool("validate_model", {"model": raw})
            self.assertEqual(ctx.exception.path, "model.numeraire")
