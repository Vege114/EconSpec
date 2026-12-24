"""Reviewer findings for the new engine delivery format."""

import unittest

from econspec.delivery_review import review_usage
from econspec.model import SpecError


class DeliveryReviewTests(unittest.TestCase):
    def test_independent_recalculation_does_not_disqualify_engine_output(self):
        for check in ("none", "diagnostic", "independent"):
            with self.subTest(check=check):
                result = review_usage(arm="B", source="engine", self_check=check)
                self.assertEqual(result, {"status": "accepted", "reasons": []})

    def test_replaying_a_record_does_not_excuse_an_unsupported_answer(self):
        for arm in ("B", "C"):
            for source in ("substituted", "hardcoded", "unrelated"):
                with self.subTest(arm=arm, source=source):
                    result = review_usage(
                        arm=arm, source=source, self_check="independent", independent=True
                    )
                    self.assertEqual(result["status"], "rejected")
                    self.assertEqual(result["reasons"], [f"{source}_source"])

    def test_unknown_source_stays_open_unless_another_condition_failed(self):
        options = {"source": "unknown", "self_check": "none"}
        result = review_usage(arm="B", **options)
        self.assertEqual(result, {"status": "needs_review", "reasons": ["unknown_source"]})
        result = review_usage(arm="C", **options)
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(result["reasons"], ["missing_independent_check", "unknown_source"])

    def test_c_requires_separate_evidence_even_after_an_independent_self_check(self):
        options = {"arm": "C", "source": "engine", "self_check": "independent"}
        result = review_usage(**options, certificate_required=True)
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(
            result["reasons"], ["missing_independent_check", "required_certificate_unverified"]
        )
        self.assertEqual(review_usage(**options, independent=True)["status"], "accepted")
        options.update(independent=True, certificate_required=True)
        self.assertEqual(review_usage(**options)["status"], "rejected")
        self.assertEqual(review_usage(**options, certificate_valid=True)["status"], "accepted")
        options.update(arm="B", independent=False)
        self.assertEqual(review_usage(**options)["status"], "accepted")

    def test_bad_reviewer_inputs_are_errors_even_when_a_flag_is_inapplicable(self):
        valid = {"arm": "B", "source": "engine", "self_check": "none"}
        for key, value in (
            ("arm", "A"),
            ("source", "verified"),
            ("source", []),
            ("self_check", None),
            ("self_check", "implied"),
            ("independent", 1),
            ("certificate_required", "false"),
            ("certificate_valid", 0),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(SpecError) as error:
                review_usage(**{**valid, key: value})
            self.assertEqual(error.exception.path, f"review.{key}")
