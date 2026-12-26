"""Check the two bundled manual programs against independently computed values."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from tools import compact_examples, compact_proof, compact_session, trial_proof, trial_submission


class CompactExamplesTests(unittest.TestCase):
    def test_one_complete_page_per_template(self):
        pages = compact_examples.manual()
        self.assertEqual(set(pages), {"checks/exchange.md", "checks/production.md"})
        for page in pages.values():
            self.assertLessEqual(len(page), 2350)
            self.assertEqual(page.count("```"), 2)
            self.assertIn("request_json", page)
        pages.clear()
        self.assertEqual(len(compact_examples.manual()), 2)

    def check_example(self, name, targets, theorem):
        # Only the examples bundled in source control, never a session transcript.
        path = f"checks/{name}.md"
        page = compact_examples.manual()[path]
        program = page.split("```python\n")[1].split("\n```")[0]
        raw = subprocess.run(
            [sys.executable, "-E", "-S", "-B", "-c", program],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        ).stdout
        d = trial_submission._decode(raw)
        question = {
            "id": "H0000000000000000",
            "prompt": page.split("\n")[1],
            "fields": list(targets),
            "claims": ["价格上涨", "第二项判断"],
        }
        receipt = {
            "answer": {
                "id": question["id"],
                "status": "solved",
                "values": targets,
                "claims": [True, False],
            },
            "independent_method": "将候选代回预算和经济条件",
            "lean_scope": theorem,
        }
        checked = compact_session.check_output(d, question, "C", parsed=receipt)
        self.assertTrue(checked["receipt_checked"] and checked["task_checked"])
        self.assertLessEqual(compact_session.check_extra(d, receipt), 1e-12)
        self.assertEqual(set(d["lean_request"]), {"base", "alt"})
        for key, request in d["lean_request"].items():
            self.assertEqual(trial_proof.parse_request(json.dumps(request)), request)
            self.assertEqual(len(d["independent"][key]), 6)
        bound = compact_proof._prepare(d, raw)
        self.assertEqual([t for t, _ in bound.values()], [theorem, theorem])

    def test_exchange_from_market_clearing(self):
        targets = {}
        for k, gift in (("base", 2), ("alt", 8)):
            # Aggregate reed expenditure equals the value of the reed stock.
            p = (5 * (7 + gift) + (23 - gift)) / (3 * 18 + 7 * 6)
            north = 18 * p + 7 + gift
            south = 6 * p + 23 - gift
            targets[k + "_p"] = p
            targets[k + "_north_reed"] = 5 * north / (8 * p)
            targets[k + "_north_salt"] = 3 * north / 8
            targets[k + "_south_reed"] = south / (8 * p)
            targets[k + "_south_salt"] = 7 * south / 8
        self.check_example("exchange", targets, "EconSpec.certify")

    def test_production_from_factor_demand(self):
        targets = {}
        for k, efficiency in (("base", 1.25), ("alt", 2.75)):
            targets[k + "_p"] = efficiency / 14
            targets[k + "_x"] = 49
            targets[k + "_q"] = 7 * efficiency
            targets[k + "_profit"] = 3.5 * efficiency
            targets[k + "_c"] = 7 * efficiency
        self.check_example("production", targets, "EconSpec.Production.certify")


if __name__ == "__main__":
    unittest.main()
