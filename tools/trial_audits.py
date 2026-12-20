"""Bind human findings to the original deliveries, ledger and sealed replay reports.

Only reads archived data. No worker, submitted program, checker or API is invoked.
The coordinator must obtain the digests independently of the material being checked.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from statistics import median

if __package__:
    from . import trial_rerun as rerun
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_rerun as rerun

dispatch = rerun.dispatch
wire = rerun.wire
repro = rerun.reproduction
review = repro.review
require = rerun._require
same = rerun._same
SCHEMA = "econspec.trial.audits.v2"
JUDGMENTS = ("compliant", "independent", "outputs_supported", "theorem_in_scope")
EDITABLE = (*JUDGMENTS, "edits", "review_seconds", "evidence")
STAGES = {"sandbox", "isolation", "output", "record", "certificate_binding", "kernel", "complete"}


def _check_certificate(row, inputs, template):
    """Check the retained metadata. Only the original trusted worker ran Lean."""
    library, theorem, verdict = template
    cert = row["certificate"]
    require(
        row["request_sha256"] == review.digest(inputs)
        and row["kernel_status"] == cert["status"] == "checked"
        and row["kernel_version"] == cert["lean"]
        and re.match(r"^Lean \(version 4\.24\.0[, )]", cert["lean"])
        and cert["toolchain"] == "leanprover/lean4:v4.24.0"
        and cert["library"] == library
        and cert["theorem"] == theorem
        and cert["evidence"]["calculation"] == "verified"
        and cert["evidence"]["theorem"] == verdict
        and review.text(cert["claim"])
        and isinstance(cert["binding"], dict)
        and cert["binding"]
        and isinstance(cert["assumptions"], list)
        and cert["assumptions"]
        and all(review.text(v) for v in cert["assumptions"])
        and all(repro._digest(cert[k]) for k in ("source_sha256", "library_source_sha256")),
        "Unbound kernel result",
    )
    names = {theorem, "checked"}
    if library in ("Production", "EconSpec"):
        names.update(("coefficients", "quantities"))
        if library == "Production":
            names.update(repro._PRODUCTION)
    elif library != "DataCompute":
        bound = cert["binding"]["theorems"]
        require(
            isinstance(bound, list) and all(review.text(k) for k in bound) and names <= set(bound),
            "Missing theorem binding",
        )
        names = set(bound)
    axioms = cert["axioms"]
    require(
        isinstance(axioms, dict)
        and set(axioms) == names
        and all(isinstance(a, list) and set(a) <= repro._AXIOMS for a in axioms.values()),
        "Invalid axiom audit",
    )


def _output(row, parsed, arm, eligible):
    """Independently reparse stdout. The engine record is always inert data."""
    data = rerun.submission.parse_replay_output(
        row["worker"]["stdout"], parsed, arm, eligible=eligible
    )
    if arm == "C":
        require(
            row["independent_sha256"] == review.digest(data["independent"]),
            "Independent result digest mismatch",
        )
    if arm == "A" or not row["outputs_replayed"]:
        return
    raw = json.loads(row["worker"]["stdout"], parse_float=Decimal)
    record = repro._record(data)
    replay = row["record_replay"]
    require(
        repro._same_inputs(raw["record"]["arguments"], record["arguments"])
        and row["record_sha256"] == review.digest(record)
        and row["engine_inputs_sha256"] == review.digest([record["tool"], record["arguments"]])
        and row["engine_version"] == "2.6.0"
        and replay["status"] == "reproduced"
        and replay["tool"] == record["tool"],
        "Record binding mismatch",
    )
    if row["stage"] in ("kernel", "complete") and arm == "C" and eligible:
        require(repro._same_inputs(raw["lean_request"], data["lean_request"]), "Request precision")
        request, template = repro._bound_request(record, data["lean_request"])
        require(row["request_sha256"] == review.digest(request), "Certificate input mismatch")
        if row["proved"]:
            _check_certificate(row, request, template)


def _attempt(row, n, parsed, arm, eligible, timeout):
    stage = row["stage"]
    complete = stage == "complete"
    proof = arm == "C" and eligible
    # Isolation checks also run on context exit, after a possible kernel call.
    # Keep any earlier measurements but never count their verdict as a pass.
    kernel = proof and stage in ("kernel", "complete", "isolation")
    require(
        type(row["index"]) is int
        and row["index"] == n
        and row["program_sha256"] == repro._sha(parsed["program"])
        and stage in STAGES
        and (stage != "record" or arm != "A")
        and (stage not in ("kernel", "certificate_binding") or proof)
        and (row["error"] is None if complete else review.text(row["error"]))
        and row["outputs_replayed"] is (complete or stage in ("kernel", "certificate_binding"))
        and row["proved"] is (proof and complete)
        and (("certificate" in row) == row["proved"] or (proof and stage == "isolation")),
        "Attempt flags or program mismatch",
    )
    seconds, lean = row["replay_seconds"], row["lean_seconds"]
    require(rerun._seconds(seconds), "Missing replay measurement")
    if lean is not None:
        require(
            kernel
            and rerun._seconds(lean)
            and lean <= seconds
            and rerun._seconds(row["certificate_seconds"])
            and row["certificate_seconds"] == lean,
            "Unbound proof measurement",
        )
    require(not row["proved"] or lean is not None, "Missing proof measurement")
    if "worker" not in row:
        require(stage in ("isolation", "sandbox"), "Missing worker log")
        return
    worker = row["worker"]
    require(
        row["stdout_sha256"] == repro._sha(worker["stdout"])
        and row["stderr_sha256"] == repro._sha(worker["stderr"]),
        "Worker stream mismatch",
    )
    # A failed isolation check can itself have been caused by a binding mismatch.
    if stage == "isolation":
        return
    require(
        worker["arm"] == arm
        and worker["engine_sha256"] == (None if arm == "A" else dispatch.TREE)
        and worker["source_sha256"] == row["program_sha256"]
        and rerun._seconds(worker["timeout"])
        and worker["timeout"] == timeout,
        "Worker binding mismatch",
    )
    success = (
        worker["status"] == "ok" and type(worker["returncode"]) is int and worker["returncode"] == 0
    )
    require(success == (stage != "sandbox"), "Worker exit mismatch")
    if stage == "output":
        try:
            rerun.submission.parse_replay_output(worker["stdout"], parsed, arm, eligible=eligible)
        except (ValueError, TypeError, LookupError, ArithmeticError) as exc:
            require(row["error"] == (str(exc) or type(exc).__name__), "Output error mismatch")
        else:
            raise ValueError("Successful output marked as malformed")
    elif stage != "sandbox":
        _output(row, parsed, arm, eligible)


def _machine(result, parsed, arm, eligible, timeout):
    """Derive flags and both medians from all attempts, including failures."""
    answer = parsed["answer"]
    solved = answer is not None and answer["status"] == "solved"
    expected = {
        "schema": repro.SCHEMA,
        "arm": arm,
        "eligible": eligible,
        "receipt_status": parsed["receipt_status"],
        "submission_sha256": parsed["submission_sha256"],
        "answer_sha256": review.digest(answer),
        "answer_status": answer["status"] if answer else None,
        "engine_sha256": dispatch.TREE if solved and arm != "A" else None,
        "manual_review": ["receipt_and_program", "arm_and_budget", "independence"],
        "timings": dict.fromkeys(repro._TIMINGS),
        "cost": dict.fromkeys(repro._TIMINGS),
        "automatic": {"outputs_replayed": False, "proved": False},
    }
    rows = result["runs"]
    require(isinstance(rows, list), "Missing attempts")
    if not solved:
        require(not rows, "Unexpected program execution")
        if answer is None:
            expected.update(status="invalid", reason=parsed["error"])
        else:
            expected.update(status="not_applicable", reason=answer["status"])
    else:
        expected["program_sha256"] = repro._sha(parsed["program"])
        checks = expected["manual_review"]
        checks.append("reported_values_and_claims")
        if arm != "A":
            checks.append("record_to_output")
        if arm == "C":
            checks.append("theorem_scope" if eligible else "ineligibility_reason")
        require(
            1 <= len(rows) <= 3
            and (len(rows) == 3 or rows[-1]["stage"] == "isolation")
            and all(r["stage"] != "isolation" for r in rows[:-1]),
            "Incomplete or repeated attempts",
        )
        for i, row in enumerate(rows, 1):
            _attempt(row, i, parsed, arm, eligible, timeout)
        for key in repro._TIMINGS:
            values = [row[key] for row in rows]
            if len(rows) == 3 and None not in values:
                expected["timings"][key] = values
                expected["cost"][key] = median(values)
        if len({r["engine_inputs_sha256"] for r in rows if "engine_inputs_sha256" in r}) > 1:
            checks.append("different_engine_inputs")
            expected["reason"] = "different_engine_inputs"
        elif len(rows) == 3:
            for key in expected["automatic"]:
                expected["automatic"][key] = all(r[key] for r in rows)
        passed = expected["automatic"]["outputs_replayed"] and all(
            r["stage"] == "complete" for r in rows
        )
        expected["status"] = "automatic_pass" if passed else "failed"
    same(
        {k: v for k, v in result.items() if k != "runs"}, expected, "Reproduction summary mismatch"
    )


def _report(folder, identity, history, parsed, timeout):
    require(
        {p.name for p in rerun._folder(folder).iterdir()}
        == {"started.json", "report.json", "seal.json"}
        and rerun._previous(folder, identity, history) == "archived",
        "Incomplete reproduction archive",
    )
    start = rerun._object(folder / "started.json")
    seal = rerun._object(folder / "seal.json")
    report = rerun._object(folder / "report.json")
    require(
        seal == {"started_sha256": review.digest(start), "report_sha256": review.digest(report)}
        and rerun._bytes(folder / "seal.json") == wire.encode(seal)
        and set(start) == {"identity", "ledger_tip", "time"}
        and start["ledger_tip"] in history
        and rerun._stamp(start["time"])
        and rerun._stamp(report["finished_at"])
        and datetime.fromisoformat(start["time"]) <= datetime.fromisoformat(report["finished_at"])
        and report["manual_review_required"] is True
        and report["run"] == identity["run"],
        "Report or start marker mismatch",
    )
    same(start["identity"], identity, "Changed start identity")
    status, reason, result = report["status"], report["reason"], report["reproduction"]
    fields = {"run", "manual_review_required", "status", "reason", "reproduction", "finished_at"}
    if status == "worker_failure" and reason == "CalledProcessError":
        fields.add("worker_returncode")
        require(type(report.get("worker_returncode")) is int, "Missing worker exit code")
    if status == "worker_failure" and reason == "TimeoutExpired":
        fields.add("worker_timeout_seconds")
        require(report.get("worker_timeout_seconds") == 3 * (timeout + 120), "Wrong worker timeout")
    require(set(report) == fields, "Changed report fields")
    if parsed is None:
        require(
            status == "no_submission"
            and result is None
            and reason == (identity["delivery_error"] or identity["receipt_status"]),
            "Missing response was replaced",
        )
    elif status == "worker_failure":
        require(result is None and review.text(reason), "Unbound worker failure")
    else:
        require(isinstance(result, dict), "Missing reproduction")
        _machine(result, parsed, identity["arm"], identity["eligible"], timeout)
        errors = [r["error"] for r in result["runs"] if r["error"]]
        require(
            status == result["status"]
            and reason == (result.get("reason") or next(iter(errors), None)),
            "Wrong report status",
        )
    return report, seal


def _blank(row):
    return {
        "run": row["run"],
        "original_sha256": review.digest(row),
        **dict.fromkeys(EDITABLE),
        "evidence": "",
    }


def _audit(original, receipt, report, finding, reviewer):
    """Measurements and worker votes never come from the review form."""
    require(
        set(finding) == set(_blank(original))
        and finding["run"] == original["run"]
        and finding["original_sha256"] == review.digest(original),
        "Changed review fields or original",
    )
    judgment = {k: finding[k] for k in JUDGMENTS}
    seconds = finding["review_seconds"]
    require(
        all(type(v) is bool for v in judgment.values())
        and type(finding["edits"]) is int
        and finding["edits"] >= 0
        and review.text(finding["evidence"])
        and (seconds is None or rerun._seconds(seconds)),
        "Incomplete manual findings",
    )
    auto = original["automatic"]
    require(
        (not judgment["outputs_supported"] or auto["outputs_replayed"])
        and (not judgment["theorem_in_scope"] or auto["proved"])
        and (not judgment["independent"] or original["answer_status"] == "solved")
        and (not judgment["compliant"] or not original["breach"]),
        "Manual upgrade of failed or absent evidence",
    )
    evidence = (
        f"auditor={reviewer} original_sha256={finding['original_sha256']} "
        f"status={report['status']} | {finding['evidence']}"
    )
    costs = {**original["metered"], "review_seconds": seconds}
    if report["reproduction"] is not None:
        return repro.make_audit(
            report["reproduction"],
            receipt=receipt,
            **judgment,
            edits=finding["edits"],
            evidence=evidence,
            costs=costs,
        )
    # No parseable submission or no valid machine report. Never invent observations.
    result = {
        "run": original["run"],
        "eligible": original["eligible"],
        "compliant": judgment["compliant"],
        "independent": judgment["independent"],
        "edits": finding["edits"],
        "evidence": evidence,
        "reproduced": False,
        "proved": False,
        "timings": dict.fromkeys(repro._TIMINGS),
        "cost": {**costs, **dict.fromkeys(repro._TIMINGS)},
    }
    review._audit(result, receipt["receipt_status"] != "submitted")
    return result


def _read_findings(path, expected, batch, ids):
    raw = rerun._bytes(Path(path))
    require(repro._digest(expected) and wire.digest(raw) == expected, "Findings digest mismatch")
    data = rerun.submission._decode(raw.decode("utf-8"))
    require(
        set(data) == {"schema", "batch_sha256", "reviewer", "rows"}
        and data["schema"] == SCHEMA
        and data["batch_sha256"] == batch
        and isinstance(data["reviewer"], str)
        and re.fullmatch(r"[A-Za-z0-9_-]{1,48}", data["reviewer"]),
        "Different findings batch or reviewer missing",
    )
    return data["reviewer"], review.index(data["rows"], ids, "findings")


def _collect(study, reports, registration_sha256, eligibility, ledger_tip, sealed):
    require(repro._digest(ledger_tip), "Supply the independently recorded ledger endpoint")
    plan, flags, _, ledger, history = rerun._registered(
        study, registration_sha256, Path(eligibility), ledger_tip
    )
    ids = {r["run"] for r in plan}
    sessions = rerun._folder(study / "sessions")
    require(
        len(ids) == len(plan) == 2160
        and all(state["state"] in rerun.budget.TERMINAL for state in ledger["sessions"])
        and {p.name for p in sessions.iterdir()} == ids,
        "Incomplete or unscheduled collection",
    )
    require(
        {p.name for p in reports.iterdir()} == {"batch.json", *ids},
        "Missing or unscheduled reproduction",
    )
    header = rerun._object(reports / "batch.json")
    require(
        rerun._bytes(reports / "batch.json") == wire.encode(header), "Modified reproduction header"
    )
    timeout = header["sandbox_timeout"]
    require(type(timeout) is float and 0 < timeout <= 60, "Invalid reproduction settings")
    same(
        header,
        {
            "schema": rerun.SCHEMA,
            "registration_sha256": registration_sha256,
            "engine_tree_sha256": dispatch.TREE,
            "sandbox_timeout": timeout,
            "review_software_sha256": dispatch.hash_file(Path(rerun.__file__)),
        },
        "Mixed reproduction batches",
    )
    reviewer = decisions = None
    if sealed:
        reviewer, decisions = _read_findings(
            sealed["findings"], sealed["findings_sha256"], sealed["batch_sha256"], ids
        )
    originals, audits = [], []
    costs = rerun.budget.review_costs(ledger)
    for row, state, cost in zip(plan, ledger["sessions"], costs, strict=True):
        run = row["run"]
        require(state["run"] == cost["run"] == run, "Unbound accounting")
        folder = rerun._folder(sessions / run)
        source, parsed = rerun._delivery(folder, row, state)
        receipt = rerun._object(folder / "receipt.json")
        require(review.digest(receipt) == source["receipt_sha256"], "Receipt drift")
        identity = {
            "run": run,
            "arm": row["arm"],
            "eligible": flags[row["id"]],
            "registration_sha256": registration_sha256,
            **source,
        }
        report, seal = _report(reports / run, identity, history, parsed, timeout)
        result = report["reproduction"]
        original = {
            **row,
            **identity,
            **seal,
            "seal_sha256": review.digest(seal),
            "answer_sha256": review.digest(receipt["answer"]),
            "program_sha256": repro._sha(parsed["program"])
            if source["answer_status"] == "solved"
            else None,
            "report_status": report["status"],
            "failure_reason_sha256": review.digest(report["reason"]) if report["reason"] else None,
            "reproduction_sha256": review.digest(result) if result else None,
            "automatic": result["automatic"]
            if result
            else {"outputs_replayed": False, "proved": False},
            "attempts": len(result["runs"])
            if result
            else None
            if report["status"] == "worker_failure"
            else 0,
            "measured_seconds": result["cost"] if result else dict.fromkeys(repro._TIMINGS),
            "metered": {k: cost["cost"][k] for k in ("input_tokens", "output_tokens", "usd")},
            "breach": any(e.get("basis") == "breach" for e in state["events"]),
        }
        originals.append(original)
        if decisions is not None:
            audits.append(_audit(original, receipt, report, decisions[run], reviewer))
    index = {
        "schema": SCHEMA,
        "registration_sha256": registration_sha256,
        "ledger_tip": ledger_tip,
        "reproduction_batch_sha256": review.digest(header),
        "audit_software_sha256": dispatch.hash_file(Path(__file__)),
        "rows": originals,
    }
    return index, audits


def _build(study, reports, *, registration_sha256, ledger_tip, eligibility, output, sealed=None):
    study, reports = rerun._folder(Path(study)), rerun._folder(Path(reports))
    target = Path(output)
    require(
        not reports.resolve().is_relative_to(study.resolve())
        and not study.resolve().is_relative_to(reports.resolve())
        and not target.is_symlink()
        and not any(
            target.resolve().is_relative_to(folder.resolve()) for folder in (study, reports)
        ),
        "Keep the three archives separate",
    )
    if target.exists():
        raise FileExistsError("Use a new destination")
    index, audits = _collect(study, reports, registration_sha256, eligibility, ledger_tip, sealed)
    batch = review.digest(index)
    manifest = {
        "schema": SCHEMA,
        "batch_sha256": batch,
        "count": len(index["rows"]),
        "registration_sha256": registration_sha256,
        "ledger_tip": ledger_tip,
    }
    if sealed:
        require(batch == sealed["batch_sha256"] and len(audits) == 2160, "Original batch changed")
        manifest["findings_sha256"] = sealed["findings_sha256"]
        name, data = "audits", audits
    else:
        name = "findings"
        data = {
            "schema": SCHEMA,
            "batch_sha256": batch,
            "reviewer": "",
            "rows": [_blank(r) for r in index["rows"]],
        }
    # Validate the entire batch before the first exclusive write. An interrupted
    # export lacking manifest.json must never be passed to the blind review merge.
    target.mkdir(mode=0o700, parents=True)
    require(wire.write(target / "originals.json", index) == batch, "Index serialization changed")
    manifest[name + "_sha256"] = wire.write(target / (name + ".json"), data)
    return manifest | {"manifest_sha256": wire.write(target / "manifest.json", manifest)}


def prepare(study, reports, *, registration_sha256, ledger_tip, eligibility, output):
    """Export the immutable source index and an unfilled form for the auditor."""
    return _build(
        study,
        reports,
        registration_sha256=registration_sha256,
        ledger_tip=ledger_tip,
        eligibility=eligibility,
        output=output,
    )


def export(
    study,
    reports,
    *,
    registration_sha256,
    ledger_tip,
    eligibility,
    output,
    findings,
    batch_sha256,
    findings_sha256,
):
    """Recheck the complete source, then export exactly one audit per assigned run."""
    require(
        repro._digest(batch_sha256) and repro._digest(findings_sha256),
        "Supply the independently recorded source and decision digests",
    )
    return _build(
        study,
        reports,
        registration_sha256=registration_sha256,
        ledger_tip=ledger_tip,
        eligibility=eligibility,
        output=output,
        sealed={
            "findings": findings,
            "batch_sha256": batch_sha256,
            "findings_sha256": findings_sha256,
        },
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("prepare", "export"):
        command = commands.add_parser(name)
        command.add_argument("study", type=Path)
        command.add_argument("reports", type=Path)
        command.add_argument("--registration-sha256", required=True)
        command.add_argument("--ledger-tip", required=True)
        command.add_argument("--eligibility", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
        if name == "export":
            command.add_argument("--findings", type=Path, required=True)
            command.add_argument("--batch-sha256", required=True)
            command.add_argument("--findings-sha256", required=True)
    args = vars(parser.parse_args(argv))
    action = prepare if args.pop("action") == "prepare" else export
    try:
        result = action(**args)
    except (
        OSError,
        ValueError,
        RuntimeError,
        LookupError,
        TypeError,
        AttributeError,
        ArithmeticError,
        sqlite3.Error,
    ) as exc:
        # No response, reviewer remarks, archive paths or error payloads on stdout.
        parser.error(f"Audit validation failed ({type(exc).__name__})")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
