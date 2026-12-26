"""Published development evidence and deliberate failures. No model calls."""

import json
import unittest
from copy import deepcopy

from tools import compact_summary as s


class CompactSummaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = s.design.build()
        cls.original = json.loads((s.ROOT / "dev.json").read_bytes())

    def test_development_totals(self):
        rows = s.load("dev", self.plan)
        total = s.summary(rows)["complete"]["all"]
        self.assertEqual(
            [total[k] for k in ("n", "numeric", "judgments", "replayed", "joint", "requests")],
            [96, 71, 81, 48, 43, 745],
        )
        self.assertEqual(total["metered_usd"], 0.9325634)
        self.assertEqual(total["unknown_reserve_usd"], 0)
        self.assertEqual(sum(r["preview"] and r["reason"] == "missing_record" for r in rows), 14)

    def test_reject_replaced_receipt_and_altered_replay(self):
        data = deepcopy(self.original)
        with self.assertRaises(ValueError):
            s.load("dev", self.plan, data[1:])
        data[1] = data[0]
        with self.assertRaises(ValueError):
            s.load("dev", self.plan, data)
        data = deepcopy(self.original)
        next(r for r in data if r["repeats"])["repeats"][1]["source"] = "0" * 64
        with self.assertRaises(ValueError):
            s.load("dev", self.plan, data)
