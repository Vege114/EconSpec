"""Immutable, session-scoped Python attachments for the compact trial.

Only a successful format preview can issue a ticket. It selects the bytes of
one submitted program, never its answer, and never repairs the first receipt.
"""

import json
import re

from . import compact_session as session
from . import trial_session
from . import trial_transport as wire

_PATTERN = re.compile(r"@python:(0[1-9]|[12][0-9]|3[0-2])")


def offer(worker, question, arm, number):
    """Return the usual preview, optionally with an exact reference usable in program."""
    response = session.preview(worker, question, arm)
    if response is worker:
        return response
    note = json.loads(response["stdout"])
    if note.get("preflight") == "format_ok_only":
        if type(number) is not int or not 1 <= number <= 32:
            raise ValueError("invalid_attachment_number")
        note["program"] = f"@python:{number:02}"
        note["usage"] = "把 program 的短编号原样填入交卷表，按本次输出填写 values、claims。"
        outgoing = json.dumps(note, ensure_ascii=False, allow_nan=False)
        if len(outgoing) > trial_session.PAGE or len(worker.get("stderr", "")) > 600:
            return session._notice(
                worker,
                "preview_too_long",
                "预检回执将被截断。请精简输出、去掉额外日志或直接交完整程序。",
            )
        return {**response, "stdout": outgoing}
    return response


def resolve(folder, parsed, question, arm):
    """Resolve a selected attachment in the same journal, with no fallback or search by score."""
    program = parsed["program"]
    if not program.strip().startswith("@python:"):
        return program
    match = _PATTERN.fullmatch(program)
    if not match:
        raise ValueError("malformed_attachment")
    index = match[1]
    found = list(folder.glob(f"turn-*/python-{index}.json"))
    if len(found) != 1 or found[0].is_symlink() or found[0].parent.is_symlink():
        raise ValueError("unavailable_attachment")
    entry = json.loads(found[0].read_bytes())
    source, worker = entry["input"], entry["result"]
    if (
        worker["arm"] != arm
        or worker["status"] != "ok"
        or worker["returncode"] != 0
        or wire.digest(source.encode()) != worker["source_sha256"]
    ):
        raise ValueError("unverified_attachment")
    preview = offer(worker, question, arm, int(index))
    if preview is worker or json.loads(preview["stdout"]).get("program") != program:
        raise ValueError("attachment_not_offered")
    return source


def bound_source(folder, parsed, question, arm):
    """Validate issuance against the exact self-test call and final model-visible history."""
    program = parsed["program"]
    source = resolve(folder, parsed, question, arm)
    if source == program:
        return source
    index = _PATTERN.fullmatch(program)[1]
    (path,) = folder.glob(f"turn-*/python-{index}.json")
    sent = json.loads((path.parent / "response.bin").read_bytes())
    calls = {
        entry["call_id"]
        for entry in sent["output"]
        if entry.get("type") == "function_call"
        and entry.get("name") == "python"
        and json.loads(entry["arguments"]) == {"source": source}
    }
    final = max(folder.glob("turn-*/request.json"))
    history = json.loads(final.read_bytes())["input"]
    if json.loads(history[0]["content"]) != question:
        raise ValueError("attachment_question_mismatch")
    for message in history:
        if message.get("type") != "function_call_output" or message["call_id"] not in calls:
            continue
        output = json.loads(message["output"])
        if output.get("truncated") or output.get("status") != "ok":
            continue
        note = json.loads(output["stdout"])
        if (
            isinstance(note, dict)
            and note.get("program") == program
            and note.get("id") == question["id"]
        ):
            return source
    raise ValueError("attachment_not_in_history")
