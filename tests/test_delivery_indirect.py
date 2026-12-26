"""Public definitions can hide a marginal effect even with a live private objective."""

import unittest
from copy import deepcopy

from econspec import system
from econspec.delivery_diagnostics import warnings


def actor(label, controls, objective, *rows):
    return {
        "id": label,
        "controls": controls.split(),
        "objective": objective,
        "constraints": [{"id": f"rule{i}", "expression": row} for i, row in enumerate(rows)],
    }


def model(names, agent, *rows):
    return {
        "kind": "economy.system",
        "variables": [{"id": x, "domain": "real", "initial": 1} for x in names.split()],
        "agents": [agent],
        "equations": [{"id": f"eq{i}", "expression": row} for i, row in enumerate(rows)],
    }


class IndirectIncentives(unittest.TestCase):
    def inspect(self, example):
        system.parse(example)  # Fail the test for an invalid fixture, even for silence checks.
        before = deepcopy(example)
        notes = warnings({"base": example})
        self.assertEqual(example, before)
        return notes

    def test_objective_depends_on_private_choice_through_public_definition(self):
        for equation in ("later = 2 + 1.3*seed", "2 + 1.3*seed = later"):
            farmer = actor("farm", "food seed", "log(food) + log(later)", "food + seed = 15")
            m = model("food seed later", farmer, equation)
            (note,) = self.inspect(m)
            for part in ("base/farm", "objective", "later", "seed", "controls", "constraints"):
                self.assertIn(part, note)
            farmer["objective"] = "log(food) + log(2 + 1.3*seed)"
            self.assertEqual(self.inspect(m), [])

    def test_budget_treats_own_cost_as_given(self):
        shop = actor("shop", "cash scale", "log(cash) + 2*log(scale)", "cash + scale + duty = 40")
        m = model("cash scale duty", shop, "duty = 0.12 * scale**2")
        (note,) = self.inspect(m)
        for part in ("constraints.rule0", "scale", "duty"):
            self.assertIn(part, note)
        shop["controls"].append("duty")
        shop["constraints"].append(m["equations"].pop())
        self.assertEqual(self.inspect(m), [])

    def test_exogenous_amounts_and_check_only_rows_are_not_channels(self):
        buyer = actor("buyer", "a b", "log(a) + log(b)", "a + b + fee = 18")
        for definition in ("fee = 4", "fee = 0*a", "fee = 2 + a - a", "fee = tax*sqrt(a)"):
            m = model("a b fee", buyer, definition, "fee = 4*a")
            m["equations"][1]["check_only"] = True
            if "tax" in definition:
                m["parameters"] = {"tax": {"value": 0, "domain": "nonnegative"}}
            with self.subTest(definition=definition):
                self.assertEqual(self.inspect(m), [])

    def test_private_quota_fixes_the_input_to_a_fee(self):
        for quota in (("units = 4",), ("units <= 4", "units >= 4")):
            firm = actor("firm", "units labor", "log(labor) - levy", *quota)
            m = model("units labor levy", firm, "levy = 0.03*units")
            self.assertEqual(self.inspect(m), [])

    def test_market_prices_multiplying_choices_are_not_flagged(self):
        ship = actor("ship", "load", "(east - west - 0.3)*load", "load >= 0")
        m = model("load west east", ship, "west = 2+load", "east = 9-load")
        self.assertEqual(self.inspect(m), [])
        buyer = actor("buyer", "a b", "log(a)+log(b)", "p*a+b=12")
        self.assertEqual(self.inspect(model("a b p", buyer, "p = 2 + a")), [])

    def test_shared_price_or_transfer_and_market_clearing(self):
        buyer = actor("buyer", "a b", "log(a)+log(b)", "a+b=12+rebate")
        m = model("a b labor rebate", buyer, "rebate = 0.8*a")
        m["agents"].append(actor("maker", "labor", "rebate*labor-labor**2"))
        self.assertEqual(self.inspect(m), [])
        m["equations"][0]["expression"] = "a = labor"
        self.assertEqual(self.inspect(m), [])

    def test_own_quantity_is_still_a_choice_at_a_given_market_price(self):
        farm = actor("grower", "food seed", "log(food)+log(revenue)", "food + seed = 9")
        m = model("food seed revenue p demand", farm, "revenue = p*seed", "seed = demand")
        m["agents"].append(actor("buyer", "demand", "sqrt(demand) - p*demand"))
        (note,) = self.inspect(m)
        self.assertIn("revenue", note)
        self.assertIn("seed", note)
