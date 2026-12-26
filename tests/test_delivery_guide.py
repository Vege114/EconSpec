"""Run the packaged modeling lessons only. Never load or execute respondent programs."""

import json
import math
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from econspec.delivery import verify_delivery
from econspec.delivery_guide import manual
from tools.trial_manual import build_manual
from tools.trial_session import _manual


class ModelingGuideTests(unittest.TestCase):
    def test_pages_are_offline_searchable_and_separate_from_frozen_material(self):
        with (
            patch("builtins.open", side_effect=AssertionError),
            patch("io.open", side_effect=AssertionError),
            patch("socket.socket", side_effect=AssertionError),
        ):
            base, checks = manual(), manual("C")
        self.assertEqual(base, manual("B"))
        self.assertEqual(base.keys(), checks.keys())
        for arm in ("A", "b", "", None):
            with self.assertRaises(ValueError):
                manual(arm)
        for arm in "ABC":
            self.assertTrue(base.keys().isdisjoint(build_manual(arm)[0]))
        index = base["modeling/index.md"]
        links = re.findall(r"^- (modeling/[a-z]+\.md) ", index, re.MULTILINE)
        self.assertCountEqual(links, base.keys() - {"modeling/index.md"})
        for pages in (base, checks):
            for path, text in pages.items():
                with self.subTest(path=path):
                    self.assertRegex(path, r"^modeling/[a-z]+\.md$")
                    self.assertNotRegex(text, r"(?i)https?://|H[0-9a-f]{16}|\x00|/Users/|\.\./")
                    self.assertLessEqual(len(text), 2200)
                    self.assertTrue(text.endswith("\n"))
                    self.assertEqual("lean_request" in text, pages is checks)
                    self.assertEqual("independent" in text, pages is checks)
                    self.assertEqual(
                        _manual(pages, path, "", 0), {"text": text, "next_offset": None}
                    )
        for term, stem in (("仓储", "market"), ("借贷", "bonds"), ("投入产出", "network")):
            results = _manual(base, "", term, 0)["matches"]
            self.assertIn(f"modeling/{stem}.md", {r["path"] for r in results})
        base.clear()
        self.assertEqual(manual()["modeling/index.md"], index)

    def read_output(self, stem, arm):
        text = manual(arm)[f"modeling/{stem}.md"]
        (program,) = re.findall(r"```python\n(.+?)```", text, re.DOTALL)
        run = subprocess.run(
            [sys.executable, "-E", "-S", "-B", "-c", program],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        self.assertLess(len(run.stdout.encode("utf-8")), 1024 * 1024)
        return json.loads(run.stdout)

    def example(self, stem, votes):
        core = self.read_output(stem, "B")
        with_checks = self.read_output(stem, "C")
        self.assertIsNone(with_checks.pop("lean_request"))
        checks = with_checks.pop("independent")
        self.assertEqual(set(checks), {"base", "alt"})
        for residuals in checks.values():
            self.assertGreaterEqual(len(residuals), 2)
            for value in residuals.values():
                self.assertIn(type(value), (int, float))
                self.assertLessEqual(abs(value), 1e-7)
        self.assertEqual(core, with_checks)
        self.assertEqual(core["claims"], votes)
        self.assertEqual(verify_delivery(core)["status"], "reproduced")
        return core["values"]

    def test_price_taking_and_capacity(self):
        v = self.example("market", [True, False])
        for n, cap in (("base_", 2), ("alt_", 7)):
            # The unit spread, not the derivative of industry profit, vanishes inside.
            f = min(cap, (9 - 2 - 0.5) / 1.25)
            self.assertAlmostEqual(v[n + "f"], f)
            spread = v[n + "east"] - v[n + "west"] - 0.5
            self.assertAlmostEqual(v[n + "shadow"], spread)
            self.assertAlmostEqual(v[n + "net"], spread * f)

    def test_bonds_clear_and_transfer_consumption_between_dates(self):
        v = self.example("bonds", [False, True])
        for n, harvest in (("base_", 24), ("alt_", 40)):
            p, u, w = (v[n + k] for k in ("P", "u", "v"))
            self.assertAlmostEqual(v[n + "gross"], (harvest + 12) / (8 + 28))
            self.assertAlmostEqual(u + w, 0)
            self.assertLess(u, 0)
            self.assertAlmostEqual(8 - p * u, p * (harvest + u))
            self.assertAlmostEqual(28 - p * w, p * (12 + w))

    def test_input_output_rebate_and_labor(self):
        v = self.example("network", [False, True])
        for n, fee in (("base_", 0.25), ("alt_", 1.25)):
            # Invert final demand using prices, expenditures and the rebated fee.
            q = 3.5 + fee
            y = 0.4 * 48 / (q - 0.4 * fee)
            self.assertAlmostEqual(v[n + "q"], q)
            self.assertAlmostEqual(v[n + "Y"], y)
            self.assertAlmostEqual(v[n + "T"], fee * y)
            self.assertAlmostEqual(v[n + "X"], v[n + "c"] + 0.25 * y)
            self.assertAlmostEqual(2 * v[n + "X"] + 3 * y, 48)

    def test_best_responses_include_exit(self):
        v = self.example("game", [True, False])
        for n, cost in (("base_", 4), ("alt_", 24)):
            x, y = v[n + "x"], v[n + "y"]
            self.assertAlmostEqual(x, max(0, (28 - 2 * y - cost) / 4))
            self.assertAlmostEqual(y, max(0, (28 - 2 * x - 7) / 4))
            self.assertAlmostEqual(v[n + "p"], 28 - 2 * (x + y))
        self.assertAlmostEqual(v["alt_x"], 0)

    def test_marginal_return_is_after_tax(self):
        v = self.example("investment", [True, False])
        for n, tax in (("base_", 0.12), ("alt_", 0.52)):
            now, later, seed, levy = (v[n + k] for k in ("now", "later", "seed", "levy"))
            self.assertAlmostEqual(now + seed, 32)
            self.assertAlmostEqual(levy, tax * 6 * math.sqrt(seed))
            self.assertAlmostEqual(later + levy, 11 + 6 * math.sqrt(seed))
            self.assertAlmostEqual(later / now, (1 - tax) * 3 / math.sqrt(seed))

    def test_price_of_time_and_shift_in_log(self):
        v = self.example("budget", [False, False])
        for n, wage in (("base_", 1.25), ("alt_", 3.25)):
            rest, joy, meal = (v[n + k] for k in ("rest", "joy", "meal"))
            self.assertAlmostEqual(joy, rest + 2)
            self.assertAlmostEqual(meal, wage * (16 - rest) + 5)
            self.assertAlmostEqual(meal, 2 * wage * joy)

    def test_contracts_compare_separately_optimized_options(self):
        v = self.example("contracts", [True, True])
        for n, fee in (("base_", 35), ("alt_", 60)):
            advantage = ((20 - 6) ** 2 - (20 - 9) ** 2) / 2 - fee
            self.assertAlmostEqual(v[n + "gain"], advantage)
            self.assertEqual(v[n + "join"], int(advantage > 0))

    def test_total_profit_restores_the_fixed_cost(self):
        v = self.example("accounting", [True, False])
        for n, price in (("base_", 7), ("alt_", 11)):
            self.assertAlmostEqual(v[n + "x"], price / 3)
            self.assertAlmostEqual(v[n + "profit"], price**2 / 6 - 15)
