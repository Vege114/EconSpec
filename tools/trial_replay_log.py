"""Publish and check inert, post-unblinding replay evidence.

Inputs to export must already have passed trial_audits.export. Neither function
executes an answer, replays an engine record or calls a checker or provider.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from functools import wraps
from pathlib import Path
from statistics import median

if __package__:
    from . import trial_audits as audit
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_audits as audit

repro, rerun, review = audit.repro, audit.rerun, audit.review
require, same, digest = audit.require, audit.same, review.digest
SCHEMA = "econspec.trial.replay_log.v2"
_ARCHIVE = ("archive_sha256", "session_sha256", "events_sha256")
_IDENTITY = (
    *_ARCHIVE,
    "run",
    "arm",
    "eligible",
    "receipt_sha256",
    "source_sha256",
    "submission_sha256",
    "receipt_status",
    "answer_status",
)
_SEAL = ("started_sha256", "report_sha256")
_METERED = ("input_tokens", "output_tokens", "usd")
_MANUAL = (*audit.JUDGMENTS, "edits", "review_seconds")
_FLAGS = ("outputs_replayed", "proved")
_BASE = ("index", "stage", "program_sha256", *_FLAGS, *repro._TIMINGS)
_WORKER = ("worker_status", "returncode", "stdout_sha256", "stderr_sha256")
_RECORD = ("record_sha256", "engine_inputs_sha256")
_OPTIONAL = (*_WORKER[2:], *_RECORD, "independent_sha256", "request_sha256", "certificate_seconds")
_CERT = ("library", "theorem", "toolchain", "source_sha256", "library_source_sha256")
_SCOPE = ("binding", "assumptions", "claim")
_TOOLCHAIN = "leanprover/lean4:v4.24.0"


def _checked(fn):
    """Keep malformed JSON shapes from leaking field contents through exceptions."""

    @wraps(fn)
    def checked(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (LookupError, TypeError, AttributeError, ArithmeticError, RecursionError):
            raise ValueError("Malformed replay evidence") from None

    return checked


def _names(library, general, instance):
    return {"EconSpec." + library + "." + n for n in general.split()} | set(instance.split())


# Only registered identifiers may reach the public file, including dictionary keys.
# The conditional templates expose their exact lists in *_proof.py in v2.6.0.
_THEOREMS = {
    "EconSpec": {"EconSpec.certify", "checked", "coefficients", "quantities"},
    "Production": {
        "EconSpec.Production.certify",
        "checked",
        "coefficients",
        "quantities",
        *repro._PRODUCTION,
    },
    "DataCompute": {"EconSpec.DataCompute.zero_privacy", "checked"},
    "InstrumentMix": _names(
        "InstrumentMix",
        "data_rights data_gap household_budget switch slack_zero full_support feasible "
        "raise_subsidy remove_data equal_rates_fail matched_rate match_data Example.exact_case",
        "parameters coefficients checked threshold support removal compensated",
    ),
    "KnowledgeGrowth": _names(
        "KnowledgeGrowth",
        "returns threshold correction reduce_tail recover_price classify growth_boundary "
        "exists_tail unique_tail necessary viable_iff positive_growth_iff planner higher_rate "
        "ratios Embed.valid Embed.policy certify Plan.steady",
        "parameters calibration coefficients stationary baseline permanent corrective checked "
        "growth_cutoff shadow_price",
    ),
    "Pension": _names(
        "Pension",
        "payg old_change old_sign old_equivalent lifetime_budget consumption product_optimum "
        "price_index equivalent_sign cohort_sign Inputs.wage_mono Inputs.gross_anti "
        "Inputs.required_mono Inputs.clearing impact_bounds Embed.valid Embed.brackets "
        "Embed.product_bound certify",
        "parameters calibration coefficients funding checked",
    ),
}
_IMPACT = {"baseline_box", "reform_box", "products", "separation", "impact_ce"}


def _hashes(row, keys):
    require(all(repro._digest(row[k]) for k in keys), "Bad digest")


def _certificate(cert):
    """Strip all free text, even version suffixes, model names and binding labels."""
    result = {k: cert[k] for k in _CERT}
    result.update({k + "_sha256": digest(cert[k]) for k in _SCOPE})
    result["verdict"] = cert["evidence"]["theorem"]
    if cert["library"] == "Pension":
        result["birth_zero"] = cert["evidence"]["birth_zero"]
    result["axioms"] = cert["axioms"]
    _check_certificate(result)
    return result


def _check_certificate(cert):
    library = cert["library"]
    require(
        (library, cert["theorem"], cert["verdict"]) in repro._TEMPLATES.values()
        and cert["toolchain"] == _TOOLCHAIN,
        "Unknown certificate template",
    )
    names = _THEOREMS[library]
    fields = {*_CERT, "verdict", "axioms", *(k + "_sha256" for k in _SCOPE)}
    if library == "Pension":
        fields.add("birth_zero")
        require(cert["birth_zero"] in ("undetermined", "proved_conditional"), "Bad impact scope")
        if cert["birth_zero"] == "proved_conditional":
            names = names | _IMPACT
    require(set(cert) == fields, "Changed certificate fields")
    _hashes(cert, [k for k in fields if k.endswith("_sha256")])
    axioms = cert["axioms"]
    require(
        isinstance(axioms, dict)
        and set(axioms) == names
        and all(
            isinstance(a, list) and len(a) == len(set(a)) and set(a) <= repro._AXIOMS
            for a in axioms.values()
        ),
        "Unregistered theorem or axiom",
    )


def _attempt(row, certificates):
    public = {k: row[k] for k in _BASE}
    if row["error"] is not None:
        public["error_sha256"] = digest(row["error"])
    if "worker" in row:
        worker = row["worker"]
        public.update(worker_status=worker["status"], returncode=worker["returncode"])
    for k in _OPTIONAL:
        if k in row:
            public[k] = row[k]
    if "record_replay" in row:
        public["record_tool"] = row["record_replay"]["tool"]
    if "kernel_status" in row:
        status = row["kernel_status"]
        public["kernel_status"] = status if status in rerun.session.PROOF_STATES else "other"
    if "certificate" in row:
        cert = _certificate(row["certificate"])
        key = digest(cert)
        certificates[key] = cert
        public["certificate_sha256"] = key
    return public


def _check_attempt(row, n, program, arm, eligible, certificates, used):
    stage = row["stage"]
    proof = arm == "C" and eligible
    isolated = stage == "isolation"
    complete = stage == "complete"
    replayed = complete or stage in ("certificate_binding", "kernel")
    seconds, lean = (row[k] for k in repro._TIMINGS)
    require(
        type(row["index"]) is int
        and row["index"] == n
        and row["program_sha256"] == program
        and stage in audit.STAGES
        and (stage != "record" or arm != "A")
        and (stage not in ("kernel", "certificate_binding") or proof)
        and row["outputs_replayed"] is replayed
        and row["proved"] is (proof and complete)
        and rerun._seconds(seconds),
        "Attempt order, scope, verdict or time mismatch",
    )
    fields = set(_BASE)
    if not complete:
        fields.add("error_sha256")
    worker = "worker_status" in row
    if worker:
        fields.update(_WORKER)
        success = row["worker_status"] == "ok" and row["returncode"] == 0
        require(
            row["worker_status"] in rerun.session.WORKER_STATES
            and type(row["returncode"]) is int
            and (isolated or success == (stage != "sandbox")),
            "Worker status mismatch",
        )
    else:
        require(isolated or stage == "sandbox", "Missing worker evidence")
    # Isolation can fail on context exit, after record or certificate checks.
    record = "record_sha256" in row
    if record:
        fields.update(_RECORD)
        require(
            worker and arm != "A" and (replayed or stage == "record" or isolated),
            "Unexpected record",
        )
    if arm != "A" and replayed:
        require(record and "record_tool" in row, "Missing record replay")
    if "record_tool" in row:
        fields.add("record_tool")
        require(
            record and (isolated or replayed) and row["record_tool"] in repro._ARGUMENTS,
            "Invalid replay tool",
        )
    if arm == "C" and (replayed or stage == "record" or record):
        fields.add("independent_sha256")
    if proof and (stage in ("complete", "kernel") or (isolated and "request_sha256" in row)):
        fields.add("request_sha256")
        require("record_tool" in row, "Missing certificate input")
        if "certificate_seconds" in row:
            fields.add("certificate_seconds")
            elapsed = row["certificate_seconds"]
            require(rerun._seconds(elapsed) and elapsed <= seconds, "Bad checker time")
        if lean is not None:
            fields.add("kernel_status")
            require(
                rerun._seconds(lean)
                and lean == row.get("certificate_seconds")
                and row["kernel_status"] in (*rerun.session.PROOF_STATES, "other"),
                "Bad proof measurement",
            )
        if complete or (isolated and "certificate_sha256" in row):
            fields.add("certificate_sha256")
            key = row["certificate_sha256"]
            require(
                lean is not None and row["kernel_status"] == "checked" and key in certificates,
                "Missing checked certificate",
            )
            used.add(key)
    else:
        require(lean is None, "Unexpected proof time")
    require(set(row) == fields, "Extra or missing attempt evidence")
    _hashes(row, [k for k in fields if k.endswith("_sha256")])


def _consistent(rows, certificates):
    """Identical known inputs cannot yield two different *parsed* inputs."""
    for key, field in (
        ("stdout_sha256", "independent_sha256"),
        ("stdout_sha256", "record_sha256"),
        ("record_sha256", "engine_inputs_sha256"),
        ("engine_inputs_sha256", "record_tool"),
        ("engine_inputs_sha256", "request_sha256"),
    ):
        seen = {}
        for row in rows:
            if field in row:
                require(
                    seen.setdefault(row[key], row[field]) == row[field],
                    "Conflicting parsed evidence",
                )
    templates = {}
    for row in rows:
        if "certificate_sha256" in row:
            library = certificates[row["certificate_sha256"]]["library"]
            require(
                templates.setdefault(row["request_sha256"], library) == library,
                "Conflicting certificate templates",
            )


def _measure(log, parsed, certificates, used):
    """Rebuild the observed part of the machine report without any execution."""
    rows, status = log["attempts"], log["status"]
    answer = parsed and parsed["answer"]
    solved = answer and answer["status"] == "solved"
    automatic = dict.fromkeys(_FLAGS, False)
    timings, cost = (dict.fromkeys(repro._TIMINGS) for _ in range(2))
    reason = log["failure_reason_sha256"]
    if reason is not None:
        require(repro._digest(reason), "Invalid failure digest")
    if parsed is None:
        require(status == "no_submission" and rows == [], "Expected a non-delivery")
    elif status == "worker_failure":
        require(rows is None and reason is not None, "Unknown attempts must stay unknown")
    elif not solved:
        expected = "invalid" if answer is None else "not_applicable"
        why = parsed["error"] if answer is None else answer["status"]
        require(status == expected and rows == [] and reason == digest(why), "Unexpected execution")
    else:
        require(
            isinstance(rows, list)
            and 1 <= len(rows) <= 3
            and (len(rows) == 3 or rows[-1]["stage"] == "isolation")
            and not any(r["stage"] == "isolation" for r in rows[:-1]),
            "Incomplete or repeated attempts",
        )
        for n, row in enumerate(rows, 1):
            _check_attempt(
                row, n, log["program_sha256"], log["arm"], log["eligible"], certificates, used
            )
            if "independent_sha256" in row:
                require(
                    review.text(parsed["independent_method"]) and review.text(parsed["lean_scope"]),
                    "Missing independent method or scope",
                )
        _consistent(rows, certificates)
        for k in repro._TIMINGS:
            samples = [r[k] for r in rows]
            if len(samples) == 3 and None not in samples:
                timings[k], cost[k] = samples, median(samples)
        inputs = {r["engine_inputs_sha256"] for r in rows if "engine_inputs_sha256" in r}
        if len(inputs) > 1:
            why = digest("different_engine_inputs")
        else:
            why = next((r["error_sha256"] for r in rows if "error_sha256" in r), None)
            if len(rows) == 3:
                automatic = {k: all(r[k] for r in rows) for k in _FLAGS}
        passed = automatic["outputs_replayed"] and all(r["stage"] == "complete" for r in rows)
        require(
            status == ("automatic_pass" if passed else "failed") and why == reason,
            "Failure reason or machine status mismatch",
        )
    same(log["automatic"], automatic, "Changed automatic judgment")
    if status in ("worker_failure", "no_submission"):
        require(log["reproduction_sha256"] is None, "Unexpected reproduction")
        return None
    require(repro._digest(log["reproduction_sha256"]), "Missing reproduction digest")
    return {
        "schema": repro.SCHEMA,
        "submission_sha256": parsed["submission_sha256"],
        "answer_sha256": digest(answer),
        "receipt_status": parsed["receipt_status"],
        "eligible": log["eligible"],
        "automatic": automatic,
        "timings": timings,
        "cost": cost,
    }


def _inputs(plan, receipts, audits, submissions):
    require(isinstance(plan, list) and plan, "Expected the registered schedule")
    ids = {a["run"] for a in plan}
    require(
        len(ids) == len(plan)
        and all(repro._digest(run) for run in ids)
        and isinstance(submissions, dict)
        and submissions.keys() == ids,
        "Missing, duplicated or unscheduled run",
    )
    inbox = review.index(receipts, ids, "receipt")
    decisions = review.index(audits, ids, "audit")
    cells, eligible = set(), {}
    for a in plan:
        cell = a["id"], a["system"], a["arm"]
        flag = decisions[a["run"]]["eligible"]
        require(
            set(a) == {"run", "arm", "id", "system"}
            and cell not in cells
            and review.text(a["id"])
            and a["system"] in review.study.SYSTEMS
            and a["arm"] in review.study.ARMS
            and type(flag) is bool
            and eligible.setdefault(a["id"], flag) is flag,
            "Invalid allocation or inconsistent eligibility",
        )
        cells.add(cell)
    return inbox, decisions


def _delivery(a, receipt, raw, eligible):
    """Recreate the *unmasked* receipt for hashing, keeping late text out of scoring."""
    review._receipt(receipt, a["id"])
    status = receipt["receipt_status"]
    require(raw is None or isinstance(raw, str), "Invalid submission text")
    parsed = None
    if raw is not None and status in ("submitted", "invalid"):
        parsed = rerun.submission.parse_submission(raw, a["id"])
        args = {k: receipt[k] for k in ("run", "source_sha256", "received_at")}
        original = rerun.submission.make_receipt(parsed, **args)
        if status == "submitted":
            # Some coordinators carry the old masking flags verbatim. Others
            # regenerate all three flags when applying the six-field mask.
            masked = original | {"summary": receipt["summary"]}
            if digest(receipt) != digest(masked):
                masked = rerun.submission.make_receipt(
                    parsed, **args, redacted_summary=receipt["summary"]
                )
            same(receipt, masked, "Modified delivery beyond the summary")
        else:
            same(receipt, original, "Invalid receipt mismatch")
    else:
        require(
            status != "submitted"
            and set(receipt)
            == {
                "run",
                "source_sha256",
                "received_at",
                "receipt_status",
                "answer",
                "summary",
                "error",
            },
            "Missing submitted text or inconsistent non-delivery",
        )
        original = receipt
    answer = original["answer"]
    solved = answer and answer["status"] == "solved"
    public = {
        "run": a["run"],
        "arm": a["arm"],
        "eligible": eligible,
        "receipt_status": status,
        "receipt_sha256": digest(original),
        "source_sha256": original["source_sha256"],
        "submission_sha256": original.get("submission_sha256"),
        "answer_status": answer and answer["status"],
        "answer_sha256": digest(answer),
        "program_sha256": repro._sha(parsed["program"]) if solved else None,
    }
    if raw is not None and parsed is None:
        public["late_submission_sha256"] = repro._sha(raw)
    if solved and a["arm"] == "C":
        for k in ("independent_method", "lean_scope"):
            public[k + "_sha256"] = repro._sha(parsed[k])
    return parsed, public


def _identity(row, receipt, registration):
    return {
        **{k: row[k] for k in _IDENTITY},
        "registration_sha256": registration,
        "delivery_error": receipt["error"],
    }


def _original(a, receipt, decision, row, registration, machine):
    """Rebuild the exact trial_audits index row, including the hidden ledger bit."""
    seal = {k: row[k] for k in _SEAL}
    return {
        **a,
        **_identity(row, receipt, registration),
        **{
            k: row[k]
            for k in (
                "answer_sha256",
                "program_sha256",
                "failure_reason_sha256",
                "reproduction_sha256",
                "automatic",
                "breach",
            )
        },
        **seal,
        "seal_sha256": digest(seal),
        "report_status": row["status"],
        "attempts": None if row["attempts"] is None else len(row["attempts"]),
        "measured_seconds": machine["cost"] if machine else dict.fromkeys(repro._TIMINGS),
        "metered": {k: decision["cost"][k] for k in _METERED},
    }


def _finding(finding):
    require(
        set(finding) == {"run", "original_sha256", *audit.EDITABLE}
        and review.text(finding["evidence"]),
        "Changed finding fields",
    )
    return {**{k: finding[k] for k in _MANUAL}, "evidence_sha256": digest(finding["evidence"])}


def _audit_row(row, original, receipt, decision, machine):
    # Recover the seventh finding from the original audit. Its free text and the
    # reviewer alias never enter the public projection.
    prefix, sep, evidence = decision["evidence"].partition(" | ")
    if machine:
        expected = "reproduction_sha256=" + row["reproduction_sha256"]
        require(prefix == expected and sep, "Reproduction digest mismatch")
        prefix, sep, evidence = evidence.partition(" | ")
    match = re.match(r"auditor=([A-Za-z0-9_-]{1,48}) ", prefix)
    require(match and sep and review.text(evidence), "Invalid audit attribution")
    reviewer = match[1]
    finding = {
        "run": row["run"],
        "original_sha256": row["original_sha256"],
        "evidence": evidence,
        **{k: row["finding"][k] for k in _MANUAL},
    }
    same(row["finding"], _finding(finding), "Changed manual evidence")
    report = {"status": row["status"], "reproduction": machine}
    expected = audit._audit(original, receipt, report, finding, reviewer)
    if machine:
        # _audit saw only the measured summary. Bind to the real archived
        # reproduction digest after checking the prefix independently above.
        suffix = expected["evidence"].partition(" | ")[2]
        expected["evidence"] = "reproduction_sha256=" + row["reproduction_sha256"] + " | " + suffix
    same(decision, expected, "Changed audit, veto, costs or timing")
    for k, value in decision["cost"].items():
        if value is not None:
            require(
                rerun._seconds(value) and (not k.endswith("_tokens") or type(value) is int),
                "Invalid cost",
            )
    generated = decision["cost"]["output_tokens"]
    require(
        not decision["compliant"]
        or generated is None
        or generated <= review.study.BUDGET["generated_tokens"],
        "Exceeded output budget",
    )
    return reviewer


def _header(registration, timeout):
    require(
        repro._digest(registration) and type(timeout) is float and 0 < timeout <= 60,
        "Invalid reproduction batch",
    )
    return {
        "schema": rerun.SCHEMA,
        "registration_sha256": registration,
        "engine_tree_sha256": audit.dispatch.TREE,
        "sandbox_timeout": timeout,
        "review_software_sha256": audit.dispatch.hash_file(Path(rerun.__file__)),
    }


def _batch(header, originals, tip):
    return digest(
        {
            "schema": audit.SCHEMA,
            "registration_sha256": header["registration_sha256"],
            "ledger_tip": tip,
            "reproduction_batch_sha256": digest(header),
            "audit_software_sha256": audit.dispatch.hash_file(Path(audit.__file__)),
            "rows": originals,
        }
    )


@_checked
def export(
    reports: Path, findings: dict, *, plan: list, receipts: list, audits: list, submissions: dict
) -> dict:
    """Read a sealed, already audited archive. Return data only, never write or run anything."""
    inbox, decisions = _inputs(plan, receipts, audits, submissions)
    reports = rerun._folder(Path(reports))
    require({p.name for p in reports.iterdir()} == {"batch.json", *inbox}, "Wrong report set")
    header = rerun._object(reports / "batch.json")
    registration, timeout = header["registration_sha256"], header["sandbox_timeout"]
    same(header, _header(registration, timeout), "Changed reproduction settings")
    require(
        set(findings) == {"schema", "batch_sha256", "reviewer", "rows"}
        and findings["schema"] == audit.SCHEMA
        and repro._digest(findings["batch_sha256"])
        and re.fullmatch(r"[A-Za-z0-9_-]{1,48}", findings["reviewer"]),
        "Invalid completed findings",
    )
    forms = review.index(findings["rows"], inbox.keys(), "finding")
    rows, certificates, originals, tips = [], {}, [], Counter()
    for a in plan:
        run = a["run"]
        receipt, decision, form = inbox[run], decisions[run], forms[run]
        parsed, row = _delivery(a, receipt, submissions[run], decision["eligible"])
        folder = rerun._folder(reports / run)
        start = rerun._object(folder / "started.json")
        tip, identity = start["ledger_tip"], start["identity"]
        require(repro._digest(tip), "Invalid archived ledger tip")
        tips[tip] += 1
        row.update({k: identity[k] for k in _ARCHIVE})
        same(identity, _identity(row, receipt, registration), "Wrong start identity")
        # Chain membership was checked by trial_audits.export with the real ledger.
        report, seal = audit._report(folder, identity, {tip}, parsed, timeout)
        result = report["reproduction"]
        status = report["status"]
        row.update(
            **seal,
            status=status,
            original_sha256=form["original_sha256"],
            reproduction_sha256=digest(result) if result else None,
            failure_reason_sha256=digest(report["reason"]) if report["reason"] else None,
            automatic=result["automatic"] if result else dict.fromkeys(_FLAGS, False),
            attempts=[_attempt(r, certificates) for r in result["runs"]]
            if result
            else None
            if status == "worker_failure"
            else [],
            finding=_finding(form),
            breach=False,
        )
        original = _original(a, receipt, decision, row, registration, result)
        if digest(original) != row["original_sha256"]:
            row["breach"] = original["breach"] = True
        # _audit checks the reconstructed original digest, rejects manual upgrades
        # and binds the entire submitted finding to the exported audit.
        same(
            audit._audit(original, receipt, report, form, findings["reviewer"]),
            decision,
            "Findings do not match the audit",
        )
        rows.append(row)
        originals.append(original)
    # At least one start follows the final settlement. Older reports can have
    # older tips. Only the exact locked batch digest selects the final one.
    final = next(
        (
            t
            for t, _ in tips.most_common()
            if _batch(header, originals, t) == findings["batch_sha256"]
        ),
        None,
    )
    require(final is not None, "Changed original audit batch")
    data = {
        "schema": SCHEMA,
        "batch_sha256": findings["batch_sha256"],
        "registration_sha256": registration,
        "sandbox_timeout": timeout,
        "ledger_tip": final,
        "receipts_sha256": digest(inbox),
        "audits_sha256": digest(audits),
        "rows": rows,
        "certificates": certificates,
    }
    data["sha256"] = digest(data)
    verify(data, plan=plan, receipts=receipts, audits=audits, submissions=submissions)
    return data


@_checked
def verify(data: dict, *, plan: list, receipts: list, audits: list, submissions: dict) -> dict:
    """Check the public projection against the supplied schedule and frozen review tools."""
    inbox, decisions = _inputs(plan, receipts, audits, submissions)
    require(
        set(data)
        == {
            "schema",
            "batch_sha256",
            "registration_sha256",
            "sandbox_timeout",
            "ledger_tip",
            "receipts_sha256",
            "audits_sha256",
            "rows",
            "certificates",
            "sha256",
        }
        and data["schema"] == SCHEMA
        and repro._digest(data["ledger_tip"])
        and data["receipts_sha256"] == digest(inbox)
        and data["audits_sha256"] == digest(audits)
        and data["sha256"] == digest({k: v for k, v in data.items() if k != "sha256"}),
        "Changed log or review inputs",
    )
    registration = data["registration_sha256"]
    header = _header(registration, data["sandbox_timeout"])
    certificates, used = data["certificates"], set()
    require(isinstance(certificates, dict), "Invalid certificate table")
    for key, cert in certificates.items():
        require(digest(cert) == key, "Certificate digest mismatch")
        _check_certificate(cert)
    rows = data["rows"]
    require(isinstance(rows, list) and len(rows) == len(plan), "Missing replay rows")
    reviewers, originals, counts = set(), [], Counter()
    attempts = 0
    for a, row in zip(plan, rows, strict=True):
        run = a["run"]
        receipt, decision = inbox[run], decisions[run]
        parsed, expected = _delivery(a, receipt, submissions[run], decision["eligible"])
        require(
            set(row)
            == {
                *expected,
                *_ARCHIVE,
                *_SEAL,
                "status",
                "original_sha256",
                "reproduction_sha256",
                "failure_reason_sha256",
                "automatic",
                "attempts",
                "finding",
                "breach",
            }
            and type(row["breach"]) is bool,
            "Invalid replay fields",
        )
        same({k: row[k] for k in expected}, expected, "Changed receipt or assignment")
        _hashes(row, (*_ARCHIVE, *_SEAL, "original_sha256"))
        machine = _measure(row, parsed, certificates, used)
        if parsed is None:
            why = receipt["error"] or row["receipt_status"]
            require(row["failure_reason_sha256"] == digest(why), "Changed non-delivery reason")
        original = _original(a, receipt, decision, row, registration, machine)
        reviewers.add(_audit_row(row, original, receipt, decision, machine))
        originals.append(original)
        counts[row["status"]] += 1
        attempts += len(row["attempts"] or [])
    require(used == certificates.keys() and len(reviewers) == 1, "Mixed or unused evidence")
    require(
        _batch(header, originals, data["ledger_tip"]) == data["batch_sha256"],
        "Changed original audit batch",
    )
    return {"runs": len(plan), "attempts": attempts, "statuses": dict(counts)}
