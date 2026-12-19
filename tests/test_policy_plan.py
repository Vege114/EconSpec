import json
import unittest
from unittest.mock import patch

from econspec import SpecError, instruments, policy_plan, portfolio

ZH = (
    "生产算力补贴5%，创新算力补贴25%，数据采购补贴10%，数据所得税20%，"
    "家庭数据收益权80%，政府许可证租金份额50%，创新算力上限0.9，总额预算0.6，"
    "比较组合与分别实施和无政策。"
)
EN = (
    "Compare a 5% production compute subsidy, a 25% innovation compute subsidy and "
    "a 10% data purchase subsidy, data income tax 20%, households own 80% of data rights, "
    "government receives 50% of permit rents, innovation capacity 0.9, gross budget 0.6, "
    "combined and separately vs no policy."
)


class PolicyPlanTest(unittest.TestCase):
    def draft(self, text):
        proposal = policy_plan.plan(text)
        self.assertTrue(proposal["ready"], proposal["issues"])
        self.assertEqual(proposal["status"], "needs_confirmation")
        self.assertTrue(proposal["questions"])
        self.assertEqual(proposal["issues"], [])
        return proposal

    def blocked(self, text, code=None):
        proposal = policy_plan.plan(text)
        self.assertFalse(proposal["ready"], text)
        self.assertEqual(proposal["status"], "needs_clarification")
        self.assertIsNone(proposal["spec"])
        self.assertTrue(proposal["issues"])
        if code:
            self.assertIn(code, [item["code"] for item in proposal["issues"]])
        return proposal

    def test_bilingual_menu_only_solves_after_review(self):
        with (
            patch.object(portfolio, "run", side_effect=AssertionError),
            patch.object(instruments, "solve", side_effect=AssertionError),
        ):
            zh = self.draft(ZH)
            en = self.draft(EN)
            self.assertEqual(zh["spec"], en["spec"])
        self.assertEqual(zh["mode"], "both")
        self.assertTrue(all(item["source"] == "explicit" for item in zh["provenance"]))
        spec = json.loads(json.dumps(zh["spec"], allow_nan=False))
        self.assertEqual(spec["capacities"], [0.9])
        self.assertEqual((spec["budget"], spec["budget_basis"]), (0.6, "gross"))
        policies = spec["policies"]
        self.assertEqual(
            [p["id"] for p in policies], ["neutral", "mix", "production", "innovation", "data"]
        )
        self.assertEqual(policies[0], {"id": "neutral"})
        self.assertEqual(
            policies[1]["subsidies"],
            {
                "production_compute": 0.05,
                "innovation_compute": 0.25,
                "data_purchase": 0.10,
            },
        )
        for p in policies[1:]:
            self.assertEqual(p["data_income_tax"], 0.2)
            self.assertEqual(p["household_data_share"], 0.8)
            self.assertEqual(p["public_rent_share"], 0.5)
        for p, key in zip(policies[2:], instruments.SUBSIDIES, strict=True):
            self.assertEqual([k for k, v in p["subsidies"].items() if v], [key])
            self.assertEqual(p["subsidies"][key], policies[1]["subsidies"][key])
        self.assertEqual(portfolio.run(spec)["summary"]["verified"], 5)

    def test_defaults_original_evidence_and_no_mutable_state(self):
        text = "创新算力补贴２５％，生产算力补贴0%"
        draft = self.draft(text)
        origin = {p["path"]: p for p in draft["provenance"]}
        self.assertEqual(origin["subsidies.innovation_compute"]["evidence"], "创新算力补贴２５％")
        self.assertEqual(origin["subsidies.innovation_compute"]["value"], 0.25)
        self.assertEqual(origin["subsidies.production_compute"]["source"], "explicit")
        self.assertEqual(origin["subsidies.data_purchase"]["source"], "default")
        self.assertEqual(origin["budget_basis"]["source"], "default")
        self.assertEqual(origin["household_data_share"]["value"], 1.0)
        self.assertEqual(origin["mode"]["source"], "default")
        self.assertIsNone(draft["spec"]["budget"])
        self.assertEqual(draft["spec"]["base"]["parameters"], {})
        self.assertEqual(draft["spec"]["shocks"], [])
        draft["spec"]["capacities"].append(1)
        self.assertEqual(origin["capacities"]["value"], [None])
        self.assertEqual(self.draft(text)["spec"]["capacities"], [None])

    def test_modes_do_not_create_duplicate_effective_policies(self):
        pair = "生产算力补贴5%，创新算力补贴25%"
        for text, expected in (
            (pair, ["neutral", "mix"]),
            ("比较组合与无政策，" + pair, ["neutral", "mix"]),
            ("比较" + pair, ["neutral", "production", "innovation"]),
            (pair + "，分别实施", ["neutral", "production", "innovation"]),
            (
                "Compare a 5% subsidy on production computing vs a 25% subsidy for innovation compute.",
                ["neutral", "production", "innovation"],
            ),
            ("无政策", ["neutral"]),
            ("创新算力补贴0%，家庭数据产权100%", ["neutral"]),
            ("无补贴，政府许可证份额1/2", ["neutral", "institution"]),
            ("数据所得税10%，创新算力补贴25%，无补贴", ["neutral", "institution", "innovation"]),
            (
                "数据所得税10%，创新算力补贴25%，数据采购补贴0%，分别实施",
                ["neutral", "institution", "innovation"],
            ),
        ):
            with self.subTest(question=text):
                spec = self.draft(text)["spec"]
                self.assertEqual([p["id"] for p in spec["policies"]], expected)
                self.assertEqual(portfolio.run(spec)["summary"]["verified"], len(expected))

    def test_units_fractions_and_bracketed_bounds(self):
        text = (
            "对创新部门使用的算力给予25%的补贴，家庭持有4 / 5的数据收益权，"
            "政府持有100%的许可证，净额预算不超过0，创新容量上限为.9，能否改善数据共享并提高福利？"
        )
        spec = self.draft(text)["spec"]
        self.assertEqual(
            spec,
            self.draft(
                "Subsidize innovation compute by 25 percent, household data ownership share 80%, "
                "public permit rent share 1, net budget at most 0, cap on innovation compute 9e-1."
            )["spec"],
        )
        self.assertEqual(spec["budget_basis"], "net")
        self.assertEqual(spec["budget"], 0)
        self.assertEqual(spec["policies"][1]["household_data_share"], 0.8)
        self.assertEqual(spec["policies"][1]["public_rent_share"], 1)

    def test_unclear_numbers_and_repeated_fields_stop_the_draft(self):
        for text, code in (
            ("补贴25%", "ambiguous_percentage"),
            ("生产和创新算力补贴25%", "unsupported_text"),
            ("创新算力补贴25%，10%", "ambiguous_percentage"),
            ("data purchase subsidy 25% and 30 percent", "ambiguous_percentage"),
            ("创新算力补贴10%至25%", "ambiguous_percentage"),
            ("创新算力补贴，数据所得税20%", "unspecified_policy"),
            ("数据采购补贴25%，预算0.5", "ambiguous_budget"),
            ("gross budget 1", "missing_policy"),
            ("创新算力补贴25%，净预算1，总预算1", "duplicate_field"),
            ("生产算力补贴5%，生产算力补贴5%", "duplicate_field"),
            ("创新算力上限1，创新算力上限0.8", "duplicate_field"),
            ("数据采购补贴10%，创新算力上限90%", "invalid_unit"),
            ("生产算力补贴5%，净预算20%", "invalid_unit"),
            ("比较创新算力补贴25%与数据所得税20%", "ambiguous_comparison"),
        ):
            with self.subTest(question=text):
                self.blocked(text, code)

    def test_rejects_nonrepresentable_and_out_of_range_values(self):
        for text in (
            "生产算力补贴-5%",
            "创新算力补贴25",
            "数据采购补贴1",
            "数据所得税100%",
            "家庭数据收益权0%",
            "政府许可证租金份额110%",
            "创新容量上限0",
            "总预算-0.1，无政策",
            "净额预算1e309，无政策",
            "创新算力补贴1/0",
            "生产算力补贴1e-330",
            "数据所得税0.9999999999999999999999",
            "家庭数据收益权1e-306，数据所得税99.99999%",
        ):
            with self.subTest(question=text):
                self.blocked(text)

    def test_unsupported_conditions_never_disappear(self):
        for text, code in (
            ("发行国债为创新算力补贴25%融资", "unsupported_financing"),
            ("Debt-financed 25% innovation compute subsidy", "unsupported_financing"),
            ("生产算力补贴10%，上调增值税", "unsupported_tax"),
            ("VAT 5%, data income tax 20%", "unsupported_tax"),
            ("是否改善不同家庭的收入分配？创新算力补贴10%", "household_model"),
            ("Sensitivity grid for a 25% innovation compute subsidy", "region_analysis"),
            ("取消创新算力补贴10%", "unsupported_text"),
            ("提高数据采购补贴5%", "unsupported_text"),
            ("Do not apply a 25% innovation compute subsidy", "unsupported_text"),
            ("创新算力补贴5%，家庭消费额2", "unsupported_text"),
            ("创新算力补贴5%，总预算0.2万元", "unsupported_text"),
            ("创新算力补贴5%，净预算0.2万元", "unsupported_text"),
        ):
            with self.subTest(question=text):
                self.blocked(text, code)

    def test_invalid_question_envelope(self):
        for text in (None, [], "", "  ", "无政策\n", "x" * 501):
            with self.subTest(question=text), self.assertRaises(SpecError) as exc:
                policy_plan.plan(text)
            self.assertEqual(exc.exception.code, "invalid_question")
