import unittest
from dataclasses import FrozenInstanceError
from decimal import Decimal
from fractions import Fraction as Q

from econspec import SpecError, example_model, parse_model
from econspec.jsonio import MAX_INPUT, decode_json
from econspec.model import rational


class ModelTests(unittest.TestCase):
    def test_canonical_round_trip_and_no_aliasing(self):
        raw = example_model()["model"]
        raw["agents"][0]["id"] = "消费者甲"
        raw["agents"][0]["shares"] = {"y": "1/3", "x": "2/3"}
        model = parse_model(raw)
        raw["agents"][0]["shares"]["x"] = 0
        self.assertEqual(model.agents[0].shares, (Q(2, 3), Q(1, 3)))
        self.assertEqual(model, parse_model(model.to_dict()))
        with self.assertRaises(FrozenInstanceError):
            model.numeraire = "x"

    def test_inconsistent_economies_are_rejected(self):
        cases = [
            ("duplicate_good", lambda m: m.update(goods=["x", "x"])),
            ("invalid_id", lambda m: m["goods"].__setitem__(0, "x.y")),
            ("unknown_numeraire", lambda m: m.update(numeraire="z")),
            ("missing_field", lambda m: m.pop("numeraire")),
            ("missing_field", lambda m: m["agents"][1]["endowment"].pop("x")),
            ("unexpected_field", lambda m: m.update(tax=0.3)),
            ("unexpected_field", lambda m: m["agents"][1]["shares"].update(z=0)),
            ("unsupported_kind", lambda m: m.update(kind="production")),
            ("goods_count", lambda m: m.update(goods=["x"])),
            ("agent_count", lambda m: m.update(agents=[])),
            ("duplicate_agent", lambda m: m["agents"][1].update(id="A")),
            ("invalid_share", lambda m: m["agents"][0].update(shares={"x": 0, "y": 1})),
            ("share_sum", lambda m: m["agents"][0]["shares"].update(x="0.69999999999999999")),
            ("negative_endowment", lambda m: m["agents"][1]["endowment"].update(y=-1)),
            ("zero_wealth", lambda m: m["agents"][1].update(endowment={"x": 0, "y": 0})),
            ("zero_supply", lambda m: [a["endowment"].update(x=0) for a in m["agents"]]),
        ]
        for expected, mutate in cases:
            with self.subTest(expected=expected):
                raw = example_model()["model"]
                mutate(raw)
                with self.assertRaises(SpecError) as ctx:
                    parse_model(raw)
                self.assertEqual(ctx.exception.code, expected)
                self.assertTrue(ctx.exception.path.startswith("model."))
                self.assertTrue(ctx.exception.message)

    def test_positive_aggregate_supply_allows_individual_zeroes(self):
        raw = example_model()["model"]
        raw["agents"][0]["endowment"]["y"] = 0
        raw["agents"][1]["endowment"]["x"] = 0
        self.assertEqual(parse_model(raw).agents[0].endowment, (5, 0))

    def test_lcm_guard(self):
        raw = example_model()["model"]
        agents = []
        for j, d in enumerate((2**57, 3**36, 5**24, 7**20, 11**16)):
            agents.append(
                {
                    "id": str(j),
                    "shares": {"x": f"1/{d}", "y": f"{d - 1}/{d}"},
                    "endowment": {"x": 1, "y": 1},
                }
            )
        with self.assertRaises(SpecError) as ctx:
            parse_model({**raw, "agents": agents})
        self.assertEqual(ctx.exception.code, "model_too_precise")

    def test_exact_numeric_contract(self):
        for q in (0.1, "1/10", Q(1, 10), Decimal("0.1"), "1e-1", ".10"):
            self.assertEqual(rational(q, "q"), Q(1, 10))
        for q in (
            None,
            True,
            False,
            {},
            [],
            float("nan"),
            float("inf"),
            "1/0",
            "2.3.4",
            "1e-99999999",
            " 1/3",
            "1_000",
            10**18,
            "1/1000000000000000000",
        ):
            with self.subTest(value=q), self.assertRaises(SpecError):
                rational(q, "q")

    def test_strict_json(self):
        q = decode_json(b'{"q":0.12345678901234567}')["q"]
        self.assertEqual(rational(q, "q"), Q(12345678901234567, 10**17))
        for data, code in [
            (b'{"x":1,"x":2}', "duplicate_key"),
            (b'{"sub":{"a":0,"a":1}}', "duplicate_key"),
            (b'{"num":NaN}', "invalid_number"),
            (b'{"num":Infinity}', "invalid_number"),
            (b'["a"]', "expected_object"),
            (b"\xff", "invalid_json"),
            (b" " * (MAX_INPUT + 1), "input_too_large"),
        ]:
            with self.subTest(code=code), self.assertRaises(SpecError) as ctx:
                decode_json(data)
            self.assertEqual(ctx.exception.code, code)
