"""Synthetic wire-format checks. Neither programs nor archived outputs are executed."""

import hashlib
import json
import unittest
from copy import deepcopy

from tools import trial_review
from tools import trial_submission as delivery

ITEM = "H0000000000000000"
RUN = "1" * 64
RECEIVED = {
    "run": RUN,
    "source_sha256": "2" * 64,
    "received_at": "2026-01-01T00:00:00+00:00",
}


def sample():
    return {
        "id": ITEM,
        "status": "solved",
        "values": [{"name": "synthetic", "value": 1.0}],
        "claims": [True, None],
        "assumptions": ["synthetic condition"],
        "questions": [],
        "limitations": [],
        "summary": {key: "Anonymous economic statement" for key in trial_review.SUMMARY},
        "program": "raise RuntimeError('this untrusted string must never be run')",
        "replay_instructions": "Only in an isolated coordinator environment",
        "independent_method": "Synthetic independent comparison",
        "lean_scope": "No applicable theorem in this fixture",
    }


def encoded(**changes):
    return json.dumps({**sample(), **changes}, ensure_ascii=False)


def parse(**changes):
    return delivery.parse_submission(encoded(**changes), ITEM)


class DeliveryTests(unittest.TestCase):
    def test_strict_json_schema_is_reusable_and_closed_at_every_object(self):
        wire = delivery.response_format()
        self.assertTrue(wire["strict"])
        self.assertEqual(wire["type"], "json_schema")
        self.assertEqual(set(wire["schema"]["required"]), sample().keys())

        def check(node):
            if node["type"] == "object":
                self.assertEqual(node["required"], list(node["properties"]))
                self.assertIs(node["additionalProperties"], False)
                for prop in node["properties"].values():
                    check(prop)
            if node["type"] == "array":
                check(node["items"])

        check(wire["schema"])
        props = wire["schema"]["properties"]
        self.assertEqual(props["claims"]["items"]["type"], ["boolean", "null"])
        self.assertEqual(props["values"]["items"]["required"], ["name", "value"])
        props["id"]["type"] = "bad"
        self.assertEqual(delivery.response_format()["schema"]["properties"]["id"]["type"], "string")
        for arm in "ABC":
            self.assertIn("values", delivery.submission_instructions(arm))
        self.assertIn("record", delivery.submission_instructions("B"))
        self.assertIn("lean_request", delivery.submission_instructions("C"))
        with self.assertRaises(ValueError):
            delivery.submission_instructions("D")

    def test_original_application_and_text_fingerprints_stay_separate(self):
        raw = "  " + encoded(assumptions=["仅用于测试"]) + "\n"
        parsed = delivery.parse_submission(raw, ITEM)
        self.assertEqual(parsed["receipt_status"], "submitted")
        self.assertEqual(parsed["answer"]["values"], {"synthetic": 1.0})
        self.assertEqual(parsed["answer"]["claims"], [True, None])
        self.assertEqual(parsed["program"], sample()["program"])
        receipt = delivery.make_receipt(parsed, **RECEIVED)
        self.assertEqual(receipt["submission_sha256"], hashlib.sha256(raw.encode()).hexdigest())
        self.assertEqual(receipt["source_sha256"], RECEIVED["source_sha256"])
        self.assertNotIn("program", receipt)
        packet = trial_review.prepare({RUN: ITEM}, [receipt])
        self.assertNotIn("untrusted", json.dumps(packet))
        self.assertNotIn("answer", packet["rows"][0])
        receipt["answer"]["values"]["synthetic"] = 0
        self.assertEqual(parsed["answer"]["values"]["synthetic"], 1.0)

    def test_duplicates_nonfinite_boolean_and_wrong_shape_are_retained_failures(self):
        raw = encoded()
        cases = [
            raw.replace('{"id":', '{"id":"wrong","id":'),
            raw.replace('"name":', '"name":"prior", "name":'),
            raw.replace("1.0", "NaN"),
            raw.replace("1.0", "1e999"),
            raw.replace("1.0", "-Infinity"),
            raw.replace("1.0", "1e-999"),
            raw.replace("1.0", "true"),
            raw.replace("1.0", '"1"'),
            raw + raw,
            "",
            "null",
            "[]",
            "{malformed",
            '{"id":"\\ud800"}',
            encoded(id="another"),
            encoded(extra="field"),
            encoded(status="other"),
            encoded(claims=[1, False]),
            encoded(claims=[True]),
            encoded(assumptions=[1]),
            encoded(program=" "),
            encoded(replay_instructions=""),
            encoded(summary={}),
            encoded(values={"synthetic": 1}),
            encoded(values=[{"value": 1, "name": ""}]),
            encoded(values=sample()["values"] * 2),
            encoded(values=[]),
        ]
        for content in cases:
            with self.subTest(index=cases.index(content)):
                parsed = delivery.parse_submission(content, ITEM)
                receipt = delivery.make_receipt(parsed, **RECEIVED)
                self.assertEqual(receipt["receipt_status"], "invalid")
                self.assertIsNone(receipt["answer"])
                self.assertIsNone(receipt["summary"])
                self.assertTrue(receipt["error"])
                self.assertEqual(
                    receipt["submission_sha256"], hashlib.sha256(content.encode()).hexdigest()
                )
                blind = trial_review.prepare({RUN: ITEM}, [receipt])
                self.assertEqual(blind["rows"][0]["status"], "missing")

    def test_status_is_checked_for_internal_consistency_without_a_reference_solution(self):
        for status in ("clarify", "unsupported", "abstain"):
            fields = {
                "status": status,
                "values": [],
                "claims": [],
                "program": "",
                "replay_instructions": "",
                "questions": ["What is the missing assumption?"] if status == "clarify" else [],
                "limitations": ["Cannot identify"] if status == "unsupported" else [],
            }
            parsed = parse(**fields)
            self.assertEqual(parsed["receipt_status"], "submitted")
            self.assertEqual(parsed["answer"]["values"], {})
            for invalid in ({"claims": [None, None]}, {"values": sample()["values"]}):
                self.assertEqual(parse(**{**fields, **invalid})["error"], "unsolved_with_results")
            with self.assertRaisesRegex(ValueError, "nothing_to_replay"):
                delivery.parse_replay_output("{}", parsed, "A")
        self.assertEqual(parse(status="clarify", values=[], claims=[])["error"], "missing_question")
        self.assertEqual(
            parse(status="unsupported", values=[], claims=[])["error"], "missing_limitation"
        )

    def test_leaks_require_human_masking_without_replacing_the_answer(self):
        original = sample()["summary"]
        original["agents"] = "由 Python 和 EconSpec 处理。"
        original["ownership"] = "C组计算了产权安排。"
        parsed = parse(summary=original)
        self.assertEqual(parsed["receipt_status"], "submitted")
        self.assertEqual(parsed["redaction_fields"], ["agents", "ownership"])
        self.assertTrue(parsed["needs_redaction"])
        row = delivery.make_receipt(parsed, **RECEIVED)
        with self.assertRaisesRegex(ValueError, "manual redaction"):
            trial_review.prepare({RUN: ITEM}, [row])
        with self.assertRaisesRegex(ValueError, "manual_redaction"):
            delivery.make_receipt(parsed, **RECEIVED, redacted_summary=original)
        corrected = delivery.make_receipt(parsed, **RECEIVED, redacted_summary=sample()["summary"])
        self.assertTrue(corrected["summary_redacted"])
        self.assertFalse(corrected["needs_redaction"])
        for key in ("answer", "source_sha256", "submission_sha256", "receipt_status"):
            self.assertEqual(corrected[key], row[key])
        packet = trial_review.prepare({RUN: ITEM}, [corrected])
        self.assertNotIn("EconSpec", json.dumps(packet))
        self.assertEqual(parsed["summary"], original)
        with self.assertRaisesRegex(ValueError, "cannot_repair"):
            delivery.make_receipt(
                parse(program=""), **RECEIVED, redacted_summary=sample()["summary"]
            )

    def test_stdout_is_a_single_json_with_original_values_and_claims(self):
        answer = parse()
        expected = {"values": {"synthetic": 1}, "claims": [True, None]}
        result = delivery.parse_replay_output(json.dumps(expected), answer, "A")
        self.assertEqual(result, expected)
        for failure in (
            "debug\n" + json.dumps(expected),
            json.dumps(expected) + "{}",
            json.dumps({**expected, "extra": 1}),
            '{"values":{"synthetic":1,"synthetic":2},"claims":[true,null]}',
            json.dumps({**expected, "values": {"synthetic": False}}),
            json.dumps({**expected, "values": {"synthetic": 0}}),
            json.dumps({**expected, "claims": [1, None]}),
            json.dumps({**expected, "claims": [True, False]}),
        ):
            with self.assertRaises(ValueError):
                delivery.parse_replay_output(failure, answer, "A")

    def test_engine_independence_and_certificate_requests_are_checked_only_as_data(self):
        parsed = parse()
        base = {"values": {"synthetic": 1}, "claims": [True, None]}
        with self.assertRaisesRegex(ValueError, "missing_engine"):
            delivery.parse_replay_output(json.dumps(base), parsed, "B")
        base["record"] = {
            "tool": "run_model",
            "arguments": {"model": {"sample": "x"}},
            "result": {"mock": 1},
        }
        self.assertEqual(delivery.parse_replay_output(json.dumps(base), parsed, "B"), base)
        with self.assertRaisesRegex(ValueError, "independent"):
            delivery.parse_replay_output(json.dumps(base), parsed, "C")
        base.update(independent={"check": False}, lean_request=None)
        self.assertEqual(
            delivery.parse_replay_output(json.dumps(base), parsed, "C", eligible=False), base
        )
        with self.assertRaisesRegex(ValueError, "eligibility"):
            delivery.parse_replay_output(json.dumps(base), parsed, "C", eligible=True)
        request = {"model": {"sample": "x"}, "transfer": {"amount": "1"}}
        base["lean_request"] = request
        self.assertEqual(
            delivery.parse_replay_output(json.dumps(base), parsed, "C", eligible=True), base
        )
        bad = deepcopy(base)
        bad["lean_request"]["source"] = "untrusted"
        with self.assertRaisesRegex(ValueError, "certificate_request"):
            delivery.parse_replay_output(json.dumps(bad), parsed, "C", eligible=True)
        with self.assertRaisesRegex(ValueError, "check_scope"):
            delivery.parse_replay_output(json.dumps(base), parse(lean_scope=""), "C")


if __name__ == "__main__":
    unittest.main()
