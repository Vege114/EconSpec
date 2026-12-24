"""Run only the packaged, hand-written example, never any submitted program."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from econspec.delivery_prompt import example, instructions


class DeliveryPromptTests(unittest.TestCase):
    def test_first_turn_includes_code_and_verification_scope(self):
        self.assertEqual(instructions(), instructions("B"))
        for arm in ("B", "C"):
            with self.subTest(arm=arm):
                text = instructions(arm)
                self.assertIn("```python\n" + example() + "```", text)
                self.assertIn("from econspec.delivery import build_delivery, verify_delivery", text)
                self.assertIn("允许独立试算", text)
                self.assertIn("用自行求解的数值替换结果", text)
                self.assertIn("分数字符串会自动转换", text)
                self.assertIn("勿编造结果", text)
                self.assertIn("joint", text)
                self.assertEqual("须另附独立核验" in text, arm == "C")
                self.assertEqual("Lean" in text, arm == "C")
        for invalid in ("A", "", None):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                instructions(invalid)

    def test_printed_example_runs_offline_and_tracks_price(self):
        from econspec.delivery import verify_delivery

        # Changing just the price moves the optimum off the capacity constraint.
        for price, q, claims in ((10, 4, [True, False]), (4, 2, [False, True])):
            with self.subTest(price=price):
                program = example().replace('("alt", 10)', f'("alt", {price})')
                run = subprocess.run(
                    [sys.executable, "-E", "-S", "-B", "-c", program],
                    cwd=Path(__file__).resolve().parents[1],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=True,
                )
                data = json.loads(run.stdout)
                self.assertEqual(
                    data["values"],
                    {"base_q": 3, "alt_q": q, "base_sales": 18, "alt_sales": price * q},
                )
                self.assertEqual(data["claims"], claims)
                replay = verify_delivery(data)
                self.assertEqual(replay["status"], "reproduced")
                self.assertEqual(replay["records"], {"base": "run_model", "alt": "run_model"})
