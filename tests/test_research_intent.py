"""The requested policy point, the alternatives and the search have different scopes."""

import json
import unittest

from econspec import SpecError, call_tool, replay, research
from tests.test_interfaces import ROOT, cli


class ResearchIntentTests(unittest.TestCase):
    def test_parameter_percentage_is_not_an_implicit_subsidy(self):
        draft = research.plan_research(
            "生产数据弹性20%，政府只补贴创新部门的算力，能否改善数据共享？"
        )
        plan = draft["plan"]
        self.assertEqual(plan["focus_rate"], 0.25)
        self.assertEqual(plan["model"]["parameters"]["eta1"], 0.2)
        self.assertFalse(plan["confirmed"])
        self.assertNotIn("provenance", plan)
        by_path = {item["path"]: item for item in draft["provenance"]}
        self.assertEqual(len(by_path), 1 + len(research.ASSUMPTIONS) + 8)
        self.assertEqual(by_path["focus_rate"]["source"], "default")
        self.assertEqual(by_path["model.parameters.eta1"]["evidence"], "生产数据弹性20%")
        self.assertEqual(by_path["assumptions.financing"]["source"], "default")
        for path, item in by_path.items():
            value = plan
            for part in path.split("."):
                value = value[part]
            self.assertEqual(item["value"], value)
            if item["source"] == "explicit":
                self.assertTrue(item["evidence"])
                self.assertIn(item["evidence"], plan["question"])
            else:
                self.assertEqual(item["source"], "default")
                self.assertEqual(item["evidence"], "")

    def test_mixed_percentages_and_explicit_defaults(self):
        for text in (
            "生产数据弹性20%，研发数据弹性80％，创新算力补贴25%，由当期定额税筹资，能否增加共享量？",
            (
                "Will a 25% subsidy for innovation computing funded by a lump-sum tax "
                "increase data sharing? Production data elasticity 20%, ETA2 = 80 percent."
            ),
        ):
            with self.subTest(text=text):
                draft = call_tool("plan_research", {"question": text})
                explicit = {
                    x["path"]: x["value"] for x in draft["provenance"] if x["source"] == "explicit"
                }
                self.assertEqual(explicit["model.parameters.eta1"], 0.2)
                self.assertEqual(explicit["model.parameters.eta2"], 0.8)
                self.assertEqual(explicit["focus_rate"], 0.25)
                self.assertEqual(explicit["assumptions.financing"], "lump_sum")
                self.assertEqual(explicit["assumptions.sharing"], "higher_quantity")

    def test_clarify_before_proposing_a_model(self):
        for text, expected in (
            ("创新算力补贴能让福利提高20%吗？", "ambiguous_rate"),
            ("创新算力补贴 0.25", "ambiguous_rate"),
            ("Will an innovation compute subsidy increase welfare by 10%?", "ambiguous_rate"),
            ("创新算力补贴涨幅为10%，补贴率多少？", "ambiguous_rate"),
            ("创新算力补贴，如何筹资？", "ambiguous_financing"),
            ("创新算力补贴能否增加共享量并更接近社会最优？", "ambiguous_sharing"),
            ("政府对创新部门的算力补贴采用发行国债融资", "unsupported_policy"),
            ("创新算力补贴由定额税和政府贷款共同支付", "unsupported_policy"),
            ("政府不征收定额税，如何补贴创新部门的算力？", "unsupported_policy"),
            ("创新部门和生产部门的算力都发放补贴", "unsupported_policy"),
            ("Innovation compute subsidy paid for with bonds", "unsupported_policy"),
            ("Innovation compute subsidy without a lump sum tax", "unsupported_policy"),
        ):
            with self.subTest(text=text), self.assertRaises(SpecError) as error:
                research.plan_research(text)
            self.assertEqual(error.exception.code, expected)
            self.assertEqual(error.exception.path, "question")

    def test_confirm_cannot_override_an_explicit_request(self):
        for field in ("model.parameters.eta1", "assumptions.sharing", "focus_rate"):
            plan = research.plan_research("生产数据弹性20%，创新算力补贴30%，能否增加数据共享量？")[
                "plan"
            ]
            plan["confirmed"] = True
            if field == "focus_rate":
                plan["focus_rate"] = 0.25
            elif field == "assumptions.sharing":
                plan["assumptions"]["sharing"] = "closer_to_planner"
            else:
                plan["model"]["parameters"]["eta1"] = 0.65
            with self.subTest(field=field), self.assertRaises(SpecError) as error:
                research.run(plan)
            self.assertEqual(error.exception.code, "question_mismatch")
            self.assertEqual(error.exception.path, "plan." + field)


class FocusAnswerTests(unittest.TestCase):
    def test_no_case_improves_at_95_even_with_a_witness_elsewhere(self):
        question = "政府只补贴创新部门95%的算力支出，能否同时改善数据共享并提高福利？"
        draft = cli("plan", question)
        self.assertEqual(draft.returncode, 0, draft.stderr)
        self.assertIn("provenance", json.loads(draft.stdout))
        result = cli("research", "-", "--confirm", data=draft.stdout)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads(result.stdout)
        focus = record["result"]["focus_answer"]
        self.assertEqual(focus["rate"], 0.95)
        self.assertIn("95%", focus["text"])
        self.assertEqual(focus["primary"]["status"], "not_improved")
        self.assertIs(focus["primary"]["joint"], False)
        self.assertEqual(focus["scenarios"]["improved"], 0)
        self.assertEqual(focus["scenarios"]["not_improved"], 3)
        self.assertEqual(focus["scenarios"]["undetermined"], 0)
        self.assertEqual(record["result"]["answer"]["status"], "witness")
        self.assertEqual(replay(record)["status"], "reproduced")
        focus["scenarios"]["improved"] = 1
        with self.assertRaises(SpecError):
            replay(record)

    def test_primary_alternatives_and_missing_evidence(self):
        plan = research.plan_research(research.QUESTION)["plan"]
        plan.update(confirmed=True, rates=[0, 0.25])
        result = call_tool("run_research", {"plan": plan})
        focus = result["focus_answer"]
        self.assertEqual(focus["primary"]["status"], "not_improved")
        self.assertEqual(focus["primary"]["based_on"], "series[0].points[1]")
        self.assertEqual(focus["scenarios"]["improved"], 2)
        self.assertEqual(focus["scenarios"]["total"], 3)
        self.assertEqual(
            focus["scenarios"]["based_on"], [f"series[{i}].points[1]" for i in range(3)]
        )
        plan["alternative_elasticities"] = []
        plan["model"]["parameters"].update(eta1=0.2, eta2=0.8)
        focus = research.run(plan)["focus_answer"]
        self.assertEqual(focus["primary"]["status"], "improved")
        self.assertIs(focus["primary"]["joint"], True)
        plan["model"]["parameters"].update(eta1=0.65, eta2=0.001, chi_c=40)
        focus = research.run(plan)["focus_answer"]
        self.assertEqual(focus["primary"]["status"], "undetermined")
        self.assertIsNone(focus["primary"]["joint"])
        self.assertEqual(focus["scenarios"]["undetermined"], 1)
        self.assertEqual(focus["scenarios"]["not_improved"], 0)

    def test_historical_record_and_question_keep_their_original_interpretation(self):
        old = json.loads((ROOT / "docs/evidence/v1.0/study.json").read_text())
        plan = old["arguments"]["plan"]
        self.assertEqual(replay(old)["status"], "reproduced")
        plan.update(
            question="生产数据弹性20%，政府只补贴创新部门的算力",
            rates=[0, 0.2],
            focus_rate=0.2,
            alternative_elasticities=[],
        )
        # A v1.0 run treated this unassigned percentage as the policy rate.
        self.assertNotIn("focus_answer", research.run(plan, legacy=True))
        with self.assertRaises(SpecError) as error:
            research.run(plan)
        self.assertEqual(error.exception.path, "plan.model.parameters.eta1")
