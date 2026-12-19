"""A date or percentage can describe the policy or the outcome being studied."""

import unittest

from econspec import SpecError, call_tool


def draft(question):
    return call_tool("plan_growth", {"question": question})


class GrowthLanguageTests(unittest.TestCase):
    def assert_ambiguous(self, question, field):
        result = draft(question)
        self.assertFalse(result["ready"])
        self.assertIsNone(result["model"])
        self.assertEqual(result["status"], "needs_clarification")
        self.assertIn(field, [row["field"] for row in result["issues"]])
        self.assertNotIn(field, result["provenance"])

    def test_explicit_policy_calendar_in_either_language(self):
        for q in (
            "创新算力补贴率25%，从第3期开始，持续4期，如何影响长期增长率？",
            "从第3期开始，创新算力补贴率25%，持续4期",
            "政府第３期起发放２５％的研发算力补贴，连续４期，如何影响消费？",
            "创新算力补贴率1/4，由家庭当期定额税筹资，第3期生效，实施4期。",
            (
                "What is the effect of a 25% innovation compute subsidy from period 3 "
                "for 4 periods on long-run growth?"
            ),
            "Does a 25% innovation compute subsidy from period 3 for 4 periods increase consumption?",
            "25% innovation computing subsidy for 4 periods starting in period 3",
        ):
            with self.subTest(q=q):
                result = draft(q)
                self.assertTrue(result["ready"], result["issues"])
                self.assertEqual(
                    result["model"]["policy"],
                    {"rate": "1/4", "delay": 3, "duration": 4, "timing": "announced_temporary"},
                )
                for key in ("rate", "delay", "duration"):
                    self.assertIn(result["provenance"][key]["text"], q)

    def test_outcome_date_is_not_the_subsidy_start(self):
        for q in (
            "创新算力补贴25%，永久实施，如何影响当期消费？",
            "创新算力补贴25%，永久实施，当期消费会提高吗？",
            "创新算力补贴25%，永久实施，第3期起消费会提高吗？",
            "创新算力补贴率25%，消费从第3期开始提高，持续4期。",
            "Does a 25% innovation compute subsidy for 4 periods increase consumption in period 3?",
            "25% innovation compute subsidy for 4 periods, does output change today?",
        ):
            with self.subTest(q=q):
                self.assert_ambiguous(q, "delay")

    def test_outcome_persistence_is_not_the_subsidy_duration(self):
        for q in (
            "创新算力补贴25%，立即实施，福利永久提高吗？",
            "创新算力补贴25%，立即实施，永久提高福利吗？",
            "创新算力补贴25%，立即实施，持续4期的福利是否提高？",
            "创新算力补贴率25%，第3期起，消费增加持续4期吗？",
            "Does a 25% innovation compute subsidy from period 3 increase welfare for 4 periods?",
            "Does a 25% innovation compute subsidy from period 3 permanently increase welfare?",
        ):
            with self.subTest(q=q):
                self.assert_ambiguous(q, "duration")

    def test_target_and_rate_change_are_not_policy_levels(self):
        for q in (
            "改善福利10%的创新算力补贴，立即实施4期。",
            "增加消费10%的研发算力补贴，立即永久实施。",
            "福利提高了25%的创新算力补贴，立即永久实施。",
            "Reduce a 25% innovation compute subsidy from period 3 for 4 periods",
            (
                "How would an immediate increase of a 25% innovation compute subsidy "
                "for 4 periods affect welfare?"
            ),
        ):
            with self.subTest(q=q):
                self.assert_ambiguous(q, "rate")

    def test_static_planner_redirects_dates_including_duration_synonyms(self):
        for q in (
            "改善福利10%的创新算力补贴，立即实施4期。",
            "立即实施25%的创新算力补贴，连续4期",
            "创新算力补贴25%，为期４期",
            "创新算力补贴25%，共4期",
            "创新算力补贴25%，实施4期",
            "Will a 25% innovation compute subsidy permanently increase welfare?",
            "25% innovation compute subsidy starting today",
        ):
            with self.subTest(q=q), self.assertRaises(SpecError) as error:
                call_tool("plan_research", {"question": q})
            self.assertEqual(error.exception.code, "dynamic_question")

    def test_static_planner_requires_a_level_too(self):
        for q in (
            "改善福利10%的创新算力补贴",
            "福利提高了25%的创新算力补贴",
            "提高创新算力补贴率25%",
            "Reduce a 25% innovation compute subsidy",
            "An increase of a 25% subsidy for innovation computing",
        ):
            with self.subTest(q=q), self.assertRaises(SpecError) as error:
                call_tool("plan_research", {"question": q})
            self.assertEqual(error.exception.code, "ambiguous_rate")

    def test_contemporaneous_financing_does_not_date_the_policy(self):
        for financing in ("由当期定额税筹资", "以当期征收的定额税筹资"):
            q = f"25%的创新算力补贴，{financing}"
            with self.subTest(q=q):
                static = call_tool("plan_research", {"question": q + "，能否提高福利？"})
                self.assertEqual(static["status"], "needs_confirmation")
                self.assertEqual(static["plan"]["focus_rate"], 0.25)
                self.assert_ambiguous(q + "，永久实施", "delay")
                self.assertTrue(draft(q + "，立即永久实施")["ready"])
