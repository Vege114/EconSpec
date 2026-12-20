"""Shared first-delivery format. Treat all supplied strings and records as inert data.

The caller archives the unmodified application response before parsing. No
credentials, question bank, provider, submitted code or proof checker are used.
"""

import hashlib
import json
import math
import re
from copy import deepcopy
from datetime import datetime

if __package__:
    from . import protocol_v2 as study
    from . import trial_review as review
else:
    import protocol_v2 as study
    import trial_review as review

STATUSES = (*study.EXPECTED.values(), "abstain")
NOTES = ("assumptions", "questions", "limitations")
MATERIALS = ("program", "replay_instructions", "independent_method", "lean_scope")
ANSWER = ("id", "status", "values", "claims", *NOTES)


def _object(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def response_format():
    """Return a fresh Responses text.format object, identical for every arm."""
    fields = {
        "id": {"type": "string"},
        "status": {"type": "string", "enum": list(STATUSES)},
        "values": {
            "type": "array",
            "items": _object({"name": {"type": "string"}, "value": {"type": "number"}}),
        },
        "claims": {"type": "array", "items": {"type": ["boolean", "null"]}},
        **{k: {"type": "array", "items": {"type": "string"}} for k in NOTES},
        "summary": _object({k: {"type": "string"} for k in review.SUMMARY}),
        **{k: {"type": "string"} for k in MATERIALS},
    }
    return {
        "type": "json_schema",
        "name": "econspec_first_submission",
        "strict": True,
        "schema": _object(fields),
    }


def submission_instructions(arm):
    """Append the wire-format instructions to the frozen brief for this arm."""
    if arm not in study.ARMS:
        raise ValueError("Unknown study arm")
    common = """提交一个完整 JSON。传输时将 values 对象写成 name 与 value 组成的数组，
每个字段名只写一次，数值须有限。空对象在传输时写成 []。solved 的 claims 按顺序
填写两项 true、false 或 null。其他状态的 values 和 claims 均写 []。缺条件时提出具体
追问，超出范围时给出明确理由。summary 六栏分别交代主体、约束、产权、方程、信息、
结论与追问，保留关键设定和数字。无相关项时如实写明。summary 禁止出现软件、供应方、
组别、文件名、计时、程序语法或身份线索。
solved 时 program 填写完整的离线 Python 程序，replay_instructions 填写复算步骤。
程序标准输出只能有一个 JSON 对象，包含原始 values 字典和 claims。
无需复算时 program 与 replay_instructions 用空字符串。其他不适用的附加说明用空字符串。"""
    exact = {
        "A": "程序只用标准库，输出仅含 values、claims。",
        "B": "程序还须输出 record，保留冻结引擎的完整可重放记录，含 tool、arguments 和 result。",
        "C": """程序还须输出 record、independent 和 lean_request。record 保留冻结引擎的完整
可重放记录，含 tool、arguments 和 result。independent 是非空的独立核验结果对象。
适用时 lean_request 只提交 {"model":{...}} 形式的证书请求，转移模型可另附 transfer 对象，
不提交证明源码。不适用时写 null。独立核验方法写在
independent_method，定理适用范围或不适用理由写在 lean_scope。实际内核检查由协调员复验。""",
    }
    return common + "\n" + exact[arm]


def _require(condition, code):
    if not condition:
        raise ValueError(code)


def _pairs(pairs):
    data = {}
    for key, value in pairs:
        _require(key not in data, "duplicate_key")
        data[key] = value
    return data


def _reject_constant(_):
    raise ValueError("nonfinite_number")


def _finite_float(token):
    number = float(token)
    _require(math.isfinite(number), "nonfinite_number")
    if number == 0:
        mantissa = token.lower().partition("e")[0]
        _require(not any(c in "123456789" for c in mantissa), "number_underflow")
    return number


def _decode(raw):
    """Reject trailing content, duplicate keys and nonportable JSON values."""
    try:
        data = json.loads(
            raw,
            object_pairs_hook=_pairs,
            parse_constant=_reject_constant,
            parse_float=_finite_float,
        )
        # Escaped lone surrogates also have to survive a UTF-8 ledger round trip.
        json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (json.JSONDecodeError, RecursionError, UnicodeError) as exc:
        raise ValueError("invalid_json") from exc
    _require(isinstance(data, dict), "expected_object")
    return data


def _check_summary(summary):
    _require(
        isinstance(summary, dict)
        and set(summary) == set(review.SUMMARY)
        and all(review.text(summary[k]) for k in review.SUMMARY),
        "invalid_summary",
    )
    return [key for key in review.SUMMARY if review.LEAKS.search(summary[key])]


def _claims(values):
    return isinstance(values, list) and all(x is None or type(x) is bool for x in values)


def _normalize(data, expected_id):
    _require(set(data) == {*ANSWER, "summary", *MATERIALS}, "wrong_fields")
    _require(data["id"] == expected_id, "id_mismatch")
    status = data["status"]
    _require(status in STATUSES, "unknown_status")
    _require(all(study._strings(data[k]) for k in NOTES), "invalid_notes")
    _require(all(isinstance(data[k], str) for k in MATERIALS), "invalid_materials")
    _require(isinstance(data["values"], list), "values_must_be_pairs")
    numbers = {}
    for pair in data["values"]:
        _require(isinstance(pair, dict) and set(pair) == {"name", "value"}, "invalid_value_pair")
        name = pair["name"]
        _require(review.text(name) and name.strip() == name, "invalid_value_name")
        _require(name not in numbers, "duplicate_value_name")
        _require(study._number(pair["value"]), "invalid_number")
        numbers[name] = pair["value"]
    _require(_claims(data["claims"]), "invalid_claim")
    if status == "solved":
        _require(numbers and len(data["claims"]) == 2, "incomplete_solved_answer")
        _require(
            review.text(data["program"]) and review.text(data["replay_instructions"]),
            "missing_program_or_steps",
        )
    else:
        _require(not numbers and not data["claims"], "unsolved_with_results")
        if status == "clarify":
            _require(data["questions"], "missing_question")
        if status == "unsupported":
            _require(data["limitations"], "missing_limitation")
    leaks = _check_summary(data["summary"])
    return {
        "answer": {**{k: data[k] for k in ANSWER}, "values": numbers},
        "summary": data["summary"],
        "needs_redaction": bool(leaks),
        "redaction_fields": leaks,
        **{k: data[k] for k in MATERIALS},
    }


def parse_submission(raw_json_string, expected_id):
    """Parse the first text once. Invalid content is a retained failure, never a retry."""
    _require(isinstance(raw_json_string, str), "expected_raw_text")
    _require(review.text(expected_id), "missing_expected_id")
    fingerprint = hashlib.sha256(raw_json_string.encode("utf-8", "surrogatepass")).hexdigest()
    try:
        parsed = _normalize(_decode(raw_json_string), expected_id)
    except ValueError as exc:
        return {
            "receipt_status": "invalid",
            "submission_sha256": fingerprint,
            "error": str(exc),
            "answer": None,
            "summary": None,
            "needs_redaction": False,
            "redaction_fields": [],
            **{k: None for k in MATERIALS},
        }
    return {
        "receipt_status": "submitted",
        "submission_sha256": fingerprint,
        "error": None,
        **parsed,
    }


def make_receipt(parsed, *, run, received_at, source_sha256, redacted_summary=None):
    """Bind the receipt to the archived application bytes and original response text.

    A submitted row flagged for masking must not be distributed. trial_review.prepare
    also blocks disclosure until the coordinator supplies a manually checked summary.
    Only the summary can be replaced. Never write changes back into the raw response.
    """
    _require(isinstance(run, str) and re.fullmatch("[0-9a-f]{64}", run), "invalid_run")
    _require(
        isinstance(source_sha256, str) and re.fullmatch("[0-9a-f]{64}", source_sha256),
        "invalid_source_digest",
    )
    _require(
        isinstance(received_at, str)
        and datetime.fromisoformat(received_at).utcoffset() is not None,
        "missing_time_zone",
    )
    summary = parsed["summary"]
    if redacted_summary is not None:
        _require(parsed["receipt_status"] == "submitted", "cannot_repair_invalid_answer")
        _require(not _check_summary(redacted_summary), "manual_redaction_incomplete")
        summary = redacted_summary
    leaks = _check_summary(summary) if summary is not None else []
    return {
        "run": run,
        "receipt_status": parsed["receipt_status"],
        "received_at": received_at,
        "source_sha256": source_sha256,
        "submission_sha256": parsed["submission_sha256"],
        "answer": deepcopy(parsed["answer"]),
        "summary": deepcopy(summary),
        "needs_redaction": bool(leaks),
        "redaction_fields": leaks,
        "summary_redacted": summary != parsed["summary"],
        "error": parsed["error"],
    }


def parse_replay_output(raw_json_string, parsed, arm, *, eligible=None):
    """Check an archived stdout envelope. This never executes or certifies its contents."""
    _require(arm in study.ARMS, "unknown_arm")
    _require(eligible is None or type(eligible) is bool, "bad_eligibility")
    answer = parsed["answer"]
    _require(answer is not None and answer["status"] == "solved", "nothing_to_replay")
    data = _decode(raw_json_string)
    fields = {"values", "claims"}
    if arm in ("B", "C"):
        fields.add("record")
        record = data.get("record")
        _require(
            isinstance(record, dict)
            and review.text(record.get("tool"))
            and isinstance(record.get("arguments"), dict)
            and isinstance(record.get("result"), dict),
            "missing_engine_record",
        )
    if arm == "C":
        fields.update(("independent", "lean_request"))
        independent = data.get("independent")
        _require(isinstance(independent, dict) and bool(independent), "missing_independent")
        _require(
            review.text(parsed["independent_method"]) and review.text(parsed["lean_scope"]),
            "missing_check_scope",
        )
        request = data.get("lean_request")
        _require(eligible is None or eligible == (request is not None), "eligibility_mismatch")
        if request is not None:
            _require(
                isinstance(request, dict)
                and set(request) in ({"model"}, {"model", "transfer"})
                and isinstance(request["model"], dict)
                and request["model"]
                and ("transfer" not in request or isinstance(request["transfer"], dict)),
                "invalid_certificate_request",
            )
    _require(set(data) == fields, "wrong_output_fields")
    values = data["values"]
    _require(isinstance(values, dict) and values.keys() == answer["values"].keys(), "replay_fields")
    for key, x in values.items():
        _require(
            study._number(x)
            and math.isclose(
                x, answer["values"][key], abs_tol=study.ABSOLUTE, rel_tol=study.RELATIVE
            ),
            "replay_value_mismatch",
        )
    _require(
        _claims(data["claims"]) and data["claims"] == answer["claims"], "replay_claim_mismatch"
    )
    return data
