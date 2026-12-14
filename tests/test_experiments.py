import json
import random
import unittest
from copy import deepcopy
from fractions import Fraction as Q

from econspec import (
    SpecError,
    call_tool,
    comparative_statics,
    counterfactual,
    example_model,
    parse_model,
    search_counterexample,
    solve_equilibrium,
)
from econspec.resources import bundled_dir


class Experiments(unittest.TestCase):
    def setUp(self):
        self.args = example_model()
        self.raw = self.args["model"]
        self.model = parse_model(self.raw)
        self.transfer = self.args["transfer"]
        self.route = {k: v for k, v in self.transfer.items() if k != "amount"}
        self.claim = {"effect": "increases", "when": "any"}
        self.grid = [0.2, "1/2", "4/5"]

    def test_example_and_reproducible_exact_witness(self):
        original = deepcopy(self.args)
        trial = call_tool("counterfactual", self.args)
        self.assertEqual(trial["after"]["prices"]["x"], "29/25")
        self.assertEqual(trial["relative_price_changes"]["x"], "4/25")
        self.assertEqual(
            trial["two_good_identity"],
            {
                "target": "x",
                "denominator": "5",
                "numerator_before": "5",
                "share_gap": "2/5",
                "slope": "2/25",
            },
        )
        self.assertEqual(parse_model(trial["model"]), self.model)
        self.assertEqual(self.args, original)
        self.assertEqual(
            solve_equilibrium(parse_model(trial["model_after"])).to_dict(), trial["after"]
        )
        self.assertEqual(call_tool("counterfactual", {k: trial[k] for k in self.args}), trial)

    def test_scan_is_not_cumulative_and_preserves_order(self):
        result = comparative_statics(self.model, self.route, ["5", 0, 2, "1/3", 5])
        self.assertEqual(
            [p["prices"]["x"] for p in result["points"]], ["7/5", "1", "29/25", "77/75", "7/5"]
        )
        self.assertEqual(result["points"][0], result["points"][-1])
        self.assertEqual(result["points"][1]["prices"], result["baseline_prices"])
        with self.assertRaises(SpecError) as ctx:
            comparative_statics(self.model, self.route, [0, 1, 6])
        self.assertEqual(ctx.exception.path, "amounts[2]")

    def test_infeasible_or_ambiguous_transfers(self):
        for bad, code in [
            ({"amount": -1}, "infeasible_transfer"),
            ({"amount": "5.0000000000001"}, "infeasible_transfer"),
            ({"amount": True}, "invalid_number"),
            ({"to": "B"}, "self_transfer"),
            ({"from": "nobody"}, "unknown_reference"),
            ({"good": "z"}, "unknown_reference"),
            ({"recycle": True}, "unexpected_field"),
        ]:
            with self.subTest(bad=bad), self.assertRaises(SpecError) as ctx:
                counterfactual(self.model, {**self.transfer, **bad})
            self.assertEqual(ctx.exception.code, code)
        self.raw["agents"][1]["endowment"]["x"] = 0
        with self.assertRaisesRegex(SpecError, "positive wealth"):
            counterfactual(parse_model(self.raw), {**self.transfer, "amount": 5})
        with self.assertRaisesRegex(SpecError, "unsupported field"):
            comparative_statics(self.model, self.transfer, [0, 1])

    def test_analytic_formula_for_random_multi_agent_transfers(self):
        rng = random.Random(725)
        for n in (2, 3, 9, 32):
            for case in range(8):
                raw = deepcopy(self.raw)
                if case % 2:
                    raw["goods"].reverse()
                agents = []
                for k in range(n):
                    a = Q(rng.randrange(1, 100), 100)
                    agents.append(
                        {
                            "id": str(k),
                            "shares": {"x": a, "y": 1 - a},
                            "endowment": {"x": rng.randrange(1, 30), "y": rng.randrange(1, 30)},
                        }
                    )
                raw["agents"] = agents
                m = parse_model(raw)
                gift = Q(agents[0]["endowment"]["y"], case + 1)
                result = counterfactual(m, {"from": "0", "to": "1", "good": "y", "amount": gift})
                d = sum(a["shares"]["y"] * a["endowment"]["x"] for a in agents)
                gap = agents[1]["shares"]["x"] - agents[0]["shares"]["x"]
                self.assertEqual(Q(result["price_changes"]["x"]), gift * gap / d)
                self.assertEqual(result["price_changes"]["y"], "0")
                self.assertTrue(result["after"]["checks"]["valid"])

    def test_general_transfers_do_not_reuse_two_good_formula(self):
        three = parse_model(json.loads((bundled_dir("examples") / "three_goods.json").read_text()))
        transfer = {"from": "alice", "to": "bob", "good": "food", "amount": "5/2"}
        for model, move in [(three, transfer), (self.model, {**self.transfer, "good": "x"})]:
            result = counterfactual(model, move)
            self.assertIsNone(result["two_good_identity"])
            after = parse_model(result["model_after"])
            for g in range(len(model.goods)):
                self.assertEqual(
                    sum(a.endowment[g] for a in model.agents),
                    sum(a.endowment[g] for a in after.agents),
                )
            reverse = {**move, "from": move["to"], "to": move["from"]}
            inverse = counterfactual(after, reverse)
            self.assertEqual(inverse["after"], result["baseline"])
            with self.assertRaisesRegex(SpecError, "two-good"):
                search_counterexample(model, move, self.claim, self.grid)

    def test_grid_witness_is_strict_and_can_be_verified(self):
        report = search_counterexample(self.model, self.transfer, self.claim, self.grid)
        self.assertEqual(report["checked"], 9)
        self.assertEqual(report["directions"], {"increases": 3, "unchanged": 3, "decreases": 3})
        self.assertEqual(report["violations"], 6)
        self.assertEqual(report["status"], "counterexample")
        witness = report["witness"]
        self.assertEqual(witness["after"]["prices"]["x"], "19/25")
        args = {k: witness[k] for k in ("model", "transfer")}
        self.assertEqual(call_tool("counterfactual", args), witness)
        candidate = {k: witness["after"][k] for k in ("prices", "allocations")}
        self.assertTrue(
            call_tool("verify_equilibrium", {"model": witness["model_after"], **candidate})["valid"]
        )

    def test_directions_conditions_and_no_proof_from_finite_search(self):
        self.raw["goods"].reverse()
        self.raw["agents"].reverse()
        for condition, effect, checked, violations in [
            ("recipient_share_higher", "increases", 3, 0),
            ("recipient_share_lower", "decreases", 3, 0),
            ("equal_shares", "unchanged", 3, 0),
            ("any", "nondecreasing", 9, 3),
            ("any", "nonincreasing", 9, 3),
            ("any", "unchanged", 9, 6),
            ("equal_shares", "decreases", 3, 3),
        ]:
            with self.subTest(condition=condition, effect=effect):
                res = search_counterexample(
                    parse_model(self.raw),
                    self.transfer,
                    {"when": condition, "effect": effect},
                    self.grid,
                )
                self.assertEqual(res["checked"], checked)
                self.assertEqual(res["violations"], violations)
                if violations:
                    self.assertEqual(res["status"], "counterexample")
                else:
                    self.assertEqual(res["status"], "no_counterexample_in_grid")
                    self.assertIsNone(res["witness"])

    def test_no_vacuous_success_or_invalid_grid(self):
        args = {**self.args, "grid": self.grid, "claim": self.claim}
        for bad, code in [
            ({"grid": []}, "grid_size"),
            ({"grid": [1]}, "invalid_grid"),
            ({"grid": [0.5, "1/2"]}, "invalid_grid"),
            (
                {"grid": [0.5], "claim": {**self.claim, "when": "recipient_share_higher"}},
                "empty_search",
            ),
            ({"claim": {**self.claim, "effect": "unknown"}}, "unknown_effect"),
            ({"claim": {**self.claim, "when": "unknown"}}, "unknown_condition"),
            ({"transfer": {**self.transfer, "amount": 0}}, "nonpositive_transfer"),
        ]:
            with self.subTest(bad=bad), self.assertRaises(SpecError) as ctx:
                call_tool("search_counterexample", {**args, **bad})
            self.assertEqual(ctx.exception.code, code)
