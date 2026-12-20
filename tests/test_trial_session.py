"""Offline scripted Responses exchanges. No submission, proof or worker code runs."""

import json
import unittest
from types import MappingProxyType
from unittest.mock import Mock

from tests.test_trial_submission import ITEM, encoded
from tools import trial_budget, trial_session, trial_submission

MODEL = "gpt-6-luna"
QUESTION = {"id": ITEM, "prompt": "Synthetic case", "fields": ["synthetic"], "claims": ["X", "Y"]}
WORKER = {"status": "ok", "stdout": "synthetic", "stderr": ""}
REASONING = {"type": "reasoning", "id": "rs1", "summary": [], "encrypted_content": "opaque"}
SPEC = {"model": {"kind": "olg.diamond", "periods": 3}}


def message(text=None, **changes):
    return {
        "type": "message",
        "role": "assistant",
        "content": [{"type": "output_text", "text": encoded() if text is None else text}],
        **changes,
    }


def call(key="call1", name="python", **args):
    return {
        "type": "function_call",
        "name": name,
        "call_id": key,
        "arguments": json.dumps(args or {"source": "inert"}),
    }


def response(*items, tokens=50, **changes):
    return {
        "model": MODEL,
        "service_tier": "default",
        "status": "completed",
        "output": list(items),
        "usage": {
            "input_tokens": 100,
            "output_tokens": tokens,
            "total_tokens": 100 + tokens,
            "output_tokens_details": {"reasoning_tokens": tokens // 2},
        },
        **changes,
    }


def outputs(payload):
    return [
        (item["call_id"], json.loads(item["output"]))
        for item in payload["input"]
        if item.get("type") == "function_call_output"
    ]


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.worker = Mock(return_value=WORKER)
        self.request = Mock()
        self.turns = []

    def session(self, *responses, **changes):
        self.request.side_effect = responses
        options = {
            "model": MODEL,
            "arm": "A",
            "question": QUESTION,
            "python": self.worker,
            "request": self.request,
            "on_turn": self.turns.append,
        }
        return trial_session.run_session(**{**options, **changes})

    def payload(self, index=0):
        return self.request.call_args_list[index].args[0]

    def test_pinned_options_and_fresh_sessions(self):
        for model in (MODEL, "gpt-5.6-luna"):
            result = self.session(response(message(), model=model), model=model)
            self.assertEqual(result["outcome"], "submitted")
            self.assertEqual(result["raw_submission"], encoded())
            self.assertEqual(result["parsed"]["answer"]["values"], {"synthetic": 1.0})
            data = self.payload(-1)
            self.assertEqual(data["model"], model)
            self.assertEqual(data["reasoning"], {"effort": "low"})
            self.assertEqual(data["include"], ["reasoning.encrypted_content"])
            self.assertEqual(data["prompt_cache_options"], {"mode": "explicit"})
            self.assertEqual(data["service_tier"], "default")
            self.assertNotIn("prompt_cache_breakpoint", json.dumps(data))
            self.assertIs(data["store"], False)
            self.assertNotIn("previous_response_id", data)
            self.assertNotIn("conversation", data)
            self.assertEqual(data["max_output_tokens"], 16384)
            self.assertEqual(data["text"], {"format": trial_submission.response_format()})
            self.assertEqual(len(data["input"]), 1)
            self.assertEqual(data["input"][0]["role"], "user")
            self.assertEqual(json.loads(data["input"][0]["content"]), QUESTION)
            self.assertEqual([tool["name"] for tool in data["tools"]], ["python"])
        self.worker.assert_not_called()

    def test_replay_preserves_all_output_items_and_call_order(self):
        first = response(
            REASONING,
            message("working", phase="commentary", id="c1"),
            call("one", source="first"),
            call("two", "manual", path="index.md", query="", offset=0),
            tokens=80,
        )
        second = response(call("three", source="second"), tokens=40)
        final = response(message(phase="final_answer"), tokens=30)
        docs = MappingProxyType(
            {"index.md": "Public guide", "syntax/s.md": "Do not send initially"}
        )
        result = self.session(first, second, final, arm="B", documents=docs)
        self.assertEqual(result["outcome"], "submitted")
        self.assertEqual((result["input_tokens"], result["output_tokens"]), (300, 150))
        self.assertEqual(result["local_calls"], 3)
        self.assertEqual([t["local_calls"] for t in self.turns], [2, 1, 0])
        self.assertEqual([t["outcome"] for t in self.turns], ["tool", "tool", "submitted"])
        self.assertEqual([t["index"] for t in self.turns], [1, 2, 3])
        self.assertEqual(self.turns, result["turns"])
        self.assertNotIn("opaque", json.dumps(result))
        p1, p2, p3 = (self.payload(i) for i in range(3))
        self.assertEqual([p["max_output_tokens"] for p in [p1, p2, p3]], [16384, 16304, 16264])
        self.assertNotIn("Do not send initially", json.dumps(p1))
        self.assertIn("index.md", p1["instructions"])
        self.assertEqual([t["name"] for t in p1["tools"]], ["python", "manual"])
        self.assertEqual(len(p1["input"]), 1)
        self.assertEqual(p2["input"][:5], p1["input"] + first["output"])
        self.assertEqual(p3["input"][:-1], p2["input"] + second["output"])
        self.assertEqual([k for k, _ in outputs(p3)], ["one", "two", "three"])
        self.assertEqual(outputs(p2)[1][1], {"text": "Public guide", "next_offset": None})
        self.assertEqual([c.args for c in self.worker.call_args_list], [("first",), ("second",)])
        self.assertEqual(p1["text"], p3["text"])
        self.assertEqual(p1["tools"], p3["tools"])
        again = self.session(final)
        self.assertEqual(again["local_calls"], 0)
        self.assertEqual(len(self.payload(-1)["input"]), 1)

    def test_manual_search_is_literal_bounded_and_confined(self):
        body = "x" * 200 + "[A]" + "z" * 3000
        docs = {"example.txt": body, **{str(i): "none" for i in range(10)}}
        find = trial_session._manual
        self.assertEqual(find(docs, "", "", 0)["next_offset"], 10)
        self.assertEqual(find(docs, "", "", 10)["matches"][0]["path"], "example.txt")
        self.assertEqual(
            find(docs, "", "[a]", 0)["matches"], [{"path": "example.txt", "offset": 100}]
        )
        self.assertEqual(find(docs, "", ".*", 0)["matches"], [])
        page = find(docs, "example.txt", "[a]", 0)
        self.assertEqual(page, {"text": body[100:2500], "next_offset": 2500})
        tail = find(docs, "example.txt", "", 2500)
        self.assertEqual(tail, {"text": body[2500:], "next_offset": None})
        for path, query, offset in [
            ("../x", "", 0),
            ("0", "missing", 0),
            ("", "", -1),
            ("", "x" * 129, 0),
        ]:
            self.assertIn("error", find(docs, path, query, offset))

    def test_worker_only_returns_bounded_output(self):
        self.worker.return_value = {
            "status": "error",
            "arm": "A",
            "stdout": "x" * 2500,
            "stderr": "y" * 650 + "end",
            "private": "host metadata",
        }
        result = self.session(response(call(), call("bad", source="\0")), response(message()))
        self.assertEqual(result["local_calls"], 2)
        self.worker.assert_called_once_with("inert")
        data = outputs(self.payload(1))
        self.assertEqual(
            data[0][1],
            {
                "status": "error",
                "stdout": "x" * 2400,
                "stderr": "y" * 597 + "end",
                "truncated": True,
            },
        )
        self.assertEqual(data[1][1], {"error": "invalid_source"})

    def test_only_approved_certificate_data_reaches_the_callback(self):
        check = Mock(
            return_value={
                "status": "checked",
                "verified": True,
                "certificate": {"theorem": "T", "claim": "C", "evidence": "internal material"},
                "request_sha256": "internal digest",
            }
        )
        bad = [
            '{"model":{},"model":{}}',
            '{"model":{},"command":"x"}',
            '{"model":{"kind":"olg.diamond","source":"x"}}',
            "not json",
        ]
        result = self.session(
            response(
                call("valid", "lean", request_json=json.dumps(SPEC)),
                *(call(str(i), "lean", request_json=v) for i, v in enumerate(bad)),
            ),
            response(message()),
            arm="C",
            lean=check,
            documents={"checks/lean.md": "guide", "index.md": "index"},
        )
        self.assertEqual(result["local_calls"], len(bad) + 1)
        check.assert_called_once_with(SPEC)
        data = self.payload()
        self.assertIn("checks/", data["instructions"])
        self.assertEqual([t["name"] for t in data["tools"]], ["python", "manual", "lean"])
        for tool in data["tools"]:
            self.assertIs(tool["strict"], True)
            params = tool["parameters"]
            self.assertIs(params["additionalProperties"], False)
            self.assertEqual(params["required"], list(params["properties"]))
        values = [v for _, v in outputs(self.payload(1))]
        self.assertEqual(
            values[0], {"status": "checked", "theorem": "T", "claim": "C", "verified": True}
        )
        self.assertEqual(values[1:], [{"error": "invalid_certificate_request"}] * len(bad))

    def test_configuration_rejects_cross_arm_tools_and_extra_fields(self):
        for change in [
            {"model": ""},
            {"arm": "D"},
            {"question": {**QUESTION, "reference": {}}},
            {"question": {**QUESTION, "claims": ["x"]}},
            {"question": {**QUESTION, "fields": []}},
            {"question": {**QUESTION, "fields": ["x", "x"]}},
            {"documents": {"x": "unauthorized"}},
            {"lean": Mock()},
            {"arm": "B", "lean": Mock()},
            {"python": None},
            {"deadline": float("nan")},
            *(
                {"arm": "B", "documents": {path: "bad"}}
                for path in ["/etc", "a/../b", "x//y", "../x", "a\\b"]
            ),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.session(**change)
        self.request.assert_not_called()

    def test_entire_batch_is_validated_before_a_worker_runs(self):
        for bad, reason in [
            (call(), "invalid_call_id"),
            (call("b", "manual", path="index.md", query="", offset=0), "unavailable_tool"),
            (call("b", "lean", request_json="{}"), "unavailable_tool"),
            (call("b", source="x", arm="B"), "invalid_arguments"),
            (call("b", source=False), "invalid_arguments"),
            ({**call("b"), "arguments": '{"source":"x","source":"x"}'}, "invalid_arguments"),
            ({**call("b"), "arguments": '{"source":NaN}'}, "invalid_arguments"),
            ({"type": "reasoning"}, "missing_encrypted_reasoning"),
            ({"type": "web_search_call"}, "unsupported_output_item"),
            (message(), "ambiguous_output"),
            (
                message(phase="commentary", prompt_cache_breakpoint={"mode": "explicit"}),
                "invalid_output",
            ),
        ]:
            with self.subTest(reason=reason):
                result = self.session(response(call(), bad))
                self.assertEqual((result["outcome"], result["error"]), ("invalid", reason))
                self.assertEqual(result["local_calls"], 0)
        self.worker.assert_not_called()

    def test_call_ids_are_unique_across_rounds(self):
        result = self.session(response(call()), response(call()))
        self.assertEqual(result["error"], "invalid_call_id")
        self.worker.assert_called_once()

    def test_terminal_first_text_is_never_regenerated(self):
        for raw in ["bad", encoded(id="wrong"), encoded(status="clarify")]:
            result = self.session(response(message(raw)), response(message()))
            self.assertEqual(result["outcome"], "invalid")
            self.assertEqual(result["raw_submission"], raw)
            self.assertEqual(result["parsed"]["receipt_status"], "invalid")
            self.assertEqual(len(result["turns"]), 1)

    def test_refusals_partial_streams_and_inconsistent_usage_stop(self):
        for body, state, reason in [
            (
                response(message(content=[{"type": "refusal", "refusal": "no"}])),
                "invalid",
                "refusal",
            ),
            (response(message(), message()), "invalid", "ambiguous_output"),
            (
                response(
                    message(),
                    status="incomplete",
                    incomplete_details={"reason": "max_output_tokens"},
                ),
                "invalid",
                "output_limit",
            ),
            (response(status="incomplete"), "invalid", "incomplete"),
            (response(status="failed"), "error", "response_failed"),
            (response(call(), model="other"), "error", "model_mismatch"),
            (response(call(), service_tier="priority"), "error", "tier_mismatch"),
            (
                response(usage={"input_tokens": 5, "output_tokens": 3, "total_tokens": 7}),
                "error",
                "invalid_usage",
            ),
            (response(usage=None), "error", "invalid_usage"),
            (None, "error", "invalid_response"),
        ]:
            with self.subTest(reason=reason):
                result = self.session(body, response(message()))
                self.assertEqual((result["outcome"], result["error"]), (state, reason))
                self.assertIsNone(result["parsed"])
                self.assertEqual(len(result["turns"]), 1)
                if reason in ("invalid_usage", "invalid_response"):
                    self.assertIsNone(result["output_tokens"])
                    self.assertIsNone(result["input_tokens"])
        self.worker.assert_not_called()

    def test_unexpected_cache_reads_or_writes_stop_before_execution(self):
        for key in ("cached_tokens", "cache_write_tokens"):
            body = response(call())
            body["usage"]["input_tokens_details"] = {key: 10}
            result = self.session(body, response(message()))
            self.assertEqual((result["outcome"], result["error"]), ("error", "cache_mismatch"))
            self.assertEqual((result["input_tokens"], result["output_tokens"]), (100, 50))
        self.worker.assert_not_called()
        final = response(message())
        final["usage"]["input_tokens_details"] = {"cached_tokens": 0, "cache_write_tokens": 0}
        self.assertEqual(self.session(final)["outcome"], "submitted")

    def test_context_and_cache_controls_match_the_billing_guard(self):
        for extra, expected in (
            ({"cached_tokens": 1}, "cache_mismatch"),
            (
                {"input_tokens_details": {"cache_write_tokens_details": {"ttl_30m_tokens": 1}}},
                "cache_mismatch",
            ),
            ({"input_tokens": 1050000, "total_tokens": 1050050}, "usage_overrun"),
        ):
            body = response(call())
            body["usage"].update(extra)
            result = self.session(body, response(message()))
            self.assertEqual(result["outcome"], "error")
            self.assertEqual(result["error"], expected)
            self.assertEqual(result["local_calls"], 0)
        self.worker.assert_not_called()

    def test_limits_apply_across_calls_and_across_turns(self):
        full_batch = [call(str(i)) for i in range(32)]
        too_many = self.session(response(*full_batch, call("extra")))
        self.assertEqual(too_many["error"], "tool_limit")
        self.worker.assert_not_called()
        result = self.session(response(*full_batch), response(message()))
        self.assertEqual(result["outcome"], "submitted")
        self.assertEqual(result["local_calls"], 32)
        self.assertEqual(self.payload(-1)["tool_choice"], "none")
        excess = self.session(response(*full_batch), response(call("extra")))
        self.assertEqual(excess["error"], "tool_limit")
        self.assertEqual(excess["local_calls"], 32)
        self.assertEqual(self.worker.call_count, 64)

    def test_output_limit_includes_reasoning_and_never_overdraws(self):
        result = self.session(response(call(), tokens=16368), response(message(), tokens=16))
        self.assertEqual(self.payload(1)["max_output_tokens"], 16)
        self.assertEqual(result["output_tokens"], 16384)
        self.assertEqual(result["outcome"], "submitted")
        short = self.session(response(call(), tokens=16369), response(message()))
        self.assertEqual((short["outcome"], short["error"]), ("invalid", "output_limit"))
        self.assertEqual(short["local_calls"], 0)
        self.assertEqual(len(short["turns"]), 1)
        over = self.session(response(call(), tokens=13000), response(message(), tokens=3385))
        self.assertEqual((over["outcome"], over["error"]), ("error", "usage_overrun"))
        self.assertEqual(over["output_tokens"], 16385)
        self.assertIsNone(over["parsed"])

    def test_no_late_result_or_post_deadline_request(self):
        now = 100

        def clock():
            return now

        def request(_):
            nonlocal now
            now += 1200
            return response(message())

        expired = self.session(clock=clock, deadline=now)
        self.assertEqual((expired["outcome"], expired["turns"]), ("timeout", []))
        self.request.assert_not_called()
        late = self.session(clock=clock, request=request, deadline=now + 3600)
        self.assertEqual((late["outcome"], late["elapsed_seconds"]), ("timeout", 1200))
        self.assertEqual(late["output_tokens"], 50)
        self.assertIsNone(late["parsed"])
        self.assertEqual(len(self.turns), 1)

        def slow_worker(_):
            nonlocal now
            now += 2
            return WORKER

        worker = self.session(
            response(call(), call("2")), clock=clock, python=slow_worker, deadline=now + 1
        )
        self.assertEqual((worker["outcome"], worker["local_calls"]), ("timeout", 1))
        self.assertEqual(len(worker["turns"]), 1)

        def archive(_):
            nonlocal now
            now += 2

        delayed = self.session(
            response(call()), response(message()), clock=clock, deadline=now + 1, on_turn=archive
        )
        self.assertEqual(delayed["outcome"], "timeout")
        self.assertEqual([t["outcome"] for t in delayed["turns"]], ["tool"])

    def test_clock_does_not_accept_late_or_reversed_completion(self):
        for timestamp, reason in [(100.0, "deadline"), (1.0, "invalid_clock")]:
            clock = Mock(side_effect=[10, 11, 12, timestamp, timestamp])
            result = self.session(response(message()), deadline=100, clock=clock)
            self.assertEqual(result["error"], reason)
            self.assertEqual(result["raw_submission"], encoded())
            self.assertIsNone(result["parsed"])

    def test_callback_errors_are_sanitized_and_do_not_retry(self):
        for problem, state, reason in [
            (TimeoutError("sensitive"), "timeout", "request_timeout"),
            (OSError("sensitive"), "error", "request_failed"),
        ]:
            result = self.session(response(call()), problem, response(message()))
            self.assertEqual((result["outcome"], result["error"]), (state, reason))
            self.assertEqual(len(result["turns"]), 2)
            self.assertIsNone(result["input_tokens"])
            self.assertIsNone(result["output_tokens"])
            self.assertNotIn("sensitive", json.dumps(result))
        self.worker.side_effect = RuntimeError("sensitive")
        failed = self.session(response(call()), response(message()))
        self.assertEqual((failed["error"], failed["local_calls"]), ("worker_failed", 1))
        self.assertNotIn("sensitive", json.dumps(failed))
        mismatch = self.session(response(call()), python=Mock(return_value={**WORKER, "arm": "C"}))
        self.assertEqual(mismatch["error"], "invalid_worker_response")
        bad_proof = self.session(
            response(call("one", "lean", request_json=json.dumps(SPEC))),
            arm="C",
            lean=Mock(return_value={"status": "unknown"}),
        )
        self.assertEqual(bad_proof["error"], "invalid_proof_response")

    def test_budget_or_archive_failure_is_not_absorbed(self):
        with self.assertRaises(trial_budget.LimitExceeded):
            self.session(trial_budget.LimitExceeded("reservation denied"))
        self.assertEqual(self.turns, [])
        archive = Mock(side_effect=OSError("cannot settle"))
        with self.assertRaisesRegex(OSError, "cannot settle"):
            self.session(response(call()), response(message()), on_turn=archive)
        self.assertEqual(self.request.call_count, 2)
        archive.assert_called_once()
