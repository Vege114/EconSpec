"""Reproduce one parsed first delivery on a pre-registered offline worker.

The submitted program only enters trial_sandbox.run_python. The coordinator
replays allowlisted data with its own frozen engine. It never runs a submitted
proof, command, executable path, tool callback or code stored in a record.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import time
from contextlib import contextmanager
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from statistics import median

if __package__:
    from . import trial_review as review
    from . import trial_sandbox as sandbox
    from . import trial_submission as submission
else:
    import trial_review as review
    import trial_sandbox as sandbox
    import trial_submission as submission

SCHEMA = "econspec.trial.reproduction.v2"
_TIMINGS = ("replay_seconds", "lean_seconds")
_HEX = re.compile("[a-f0-9]{64}")
# Model records only. In particular no replay of check_*, export_*, research
# wrappers, examples, nested records, submitted proof text or arbitrary tools.
_ARGUMENTS = {
    "run_model": ({"model"},),
    "compile_model": ({"model"},),
    "solve_equilibrium": ({"model"},),
    "counterfactual": ({"model", "transfer"},),
    "comparative_statics": ({"model", "transfer", "amounts"},),
    "search_counterexample": ({"model", "transfer", "grid", "claim"},),
    "test_proposition": (
        {"model", "domain", "comparison"},
        {"model", "domain", "comparison", "transfer"},
    ),
}
_EXCHANGE = "exchange.cobb_douglas"
_TEMPLATES = {
    _EXCHANGE: ("EconSpec", "EconSpec.certify", "proved"),
    "static.competitive": ("Production", "EconSpec.Production.certify", "proved"),
    "data_compute.xie_wei_li_2026": (
        "DataCompute",
        "EconSpec.DataCompute.zero_privacy",
        "proved_conditional",
    ),
    "policy.instrument_mix": (
        "InstrumentMix",
        "EconSpec.InstrumentMix.raise_subsidy",
        "proved_conditional",
    ),
    "growth.knowledge_compute": (
        "KnowledgeGrowth",
        "EconSpec.KnowledgeGrowth.certify",
        "proved_conditional",
    ),
    "olg.diamond": ("Pension", "EconSpec.Pension.old_equivalent", "proved_conditional"),
}
_AXIOMS = {"Classical.choice", "propext", "Quot.sound"}
_PRODUCTION = {
    "EconSpec.Production." + name
    for name in (
        "firm_optimal_iff",
        "household_optimal_iff",
        "firm_equations_iff",
        "active_iff_equilibrium",
        "compiled_iff_equilibrium",
        "equilibrium_exists_iff",
    )
}


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _digest(value):
    return isinstance(value, str) and _HEX.fullmatch(value) is not None


def _require(condition, code):
    if not condition:
        raise ValueError(code)


@contextmanager
def _frozen_engine(root, digest, *, formal):
    """Refuse to import a checkout or any other package on the search path."""
    package = Path(root) / "econspec"
    if sandbox.engine_digest(root) != digest:
        raise sandbox.SandboxUnavailable("engine_digest_mismatch")
    spec = importlib.util.find_spec("econspec")
    if spec is None or spec.origin != str(package / "__init__.py"):
        raise sandbox.SandboxUnavailable("coordinator_engine_mismatch")
    if formal and not (package / "formal" / "lean-toolchain").is_file():
        raise sandbox.SandboxUnavailable("incomplete_frozen_installation")
    try:
        engine = importlib.import_module("econspec")
        if list(engine.__path__) != [str(package)] or any(
            not Path(getattr(module, "__file__", "") or "").resolve().is_relative_to(package)
            for name, module in sys.modules.copy().items()
            if name.startswith("econspec.")
        ):
            raise sandbox.SandboxUnavailable("mixed_engine_installations")
        yield engine
    finally:
        if sandbox.engine_digest(root) != digest:
            raise sandbox.SandboxUnavailable("coordinator_engine_changed")


def _record(data):
    record = data["record"]
    tool, args = record["tool"], record["arguments"]
    _require(tool in _ARGUMENTS, "disallowed_record_tool")
    allowed = {"tool", "arguments", "result", "format_version"}
    if tool == "counterfactual":
        allowed.add("comparative_statics")
    _require(record.keys() <= allowed and set(args) in _ARGUMENTS[tool], "record_fields")
    _require(isinstance(args["model"], dict) and args["model"], "missing_model")
    return record


def _declared_kind(engine, model):
    """Accept only models declared by the frozen numeric solver's public schema."""
    kind = model.get("kind", _EXCHANGE)
    for tool in engine.tool_definitions():
        if tool["name"] == "solve_equilibrium":
            choices = tool["inputSchema"]["properties"]["model"]["oneOf"]
            return isinstance(kind, str) and any(
                choice["properties"]["kind"].get("const") == kind for choice in choices
            )
    return False


def _same_inputs(original, decoded):
    """Don't let float rounding or Python's True == 1 change the instance."""
    if isinstance(original, Decimal):
        return type(decoded) is float and Decimal(str(decoded)) == original
    if type(original) is not type(decoded):
        return False
    if isinstance(original, dict):
        return original.keys() == decoded.keys() and all(
            _same_inputs(value, decoded[key]) for key, value in original.items()
        )
    if isinstance(original, list):
        return len(original) == len(decoded) and all(
            _same_inputs(a, b) for a, b in zip(original, decoded, strict=True)
        )
    return original == decoded


def _bound_request(record, request):
    args = record["arguments"]
    inputs = {k: args[k] for k in ("model", "transfer") if k in args}
    _require(review.digest(request) == review.digest(inputs), "certificate_binding_mismatch")
    kind = inputs["model"].get("kind", _EXCHANGE)
    _require(isinstance(kind, str) and kind in _TEMPLATES, "unsupported_certificate_template")
    _require(("transfer" in inputs) == (kind == _EXCHANGE), "certificate_transfer_mismatch")
    if kind == _EXCHANGE:
        _require(
            set(inputs["transfer"]) == {"from", "to", "amount", "good"},
            "certificate_transfer_mismatch",
        )
    # Pass only the actual replayed model and transfer, never the attachment.
    return inputs, _TEMPLATES[kind]


def _certificate(proof, template):
    library, theorem, verdict = template
    _require(
        proof["status"] == "checked"
        and proof["toolchain"] == "leanprover/lean4:v4.24.0"
        and re.match(r"^Lean \(version 4\.24\.0[, )]", proof["lean"]),
        "unchecked_or_wrong_kernel",
    )
    _require(
        proof["theorem"] == theorem
        and proof["library"] == library
        and proof["evidence"]["calculation"] == "verified"
        and proof["evidence"]["theorem"] == verdict
        and isinstance(proof["binding"], dict)
        and proof["binding"]
        and review.text(proof["claim"])
        and isinstance(proof["assumptions"], list)
        and proof["assumptions"]
        and all(review.text(v) for v in proof["assumptions"]),
        "certificate_scope_mismatch",
    )
    audits = proof["axioms"]
    expected = {theorem, "checked"}
    if library in ("Production", "EconSpec"):
        expected.update(("quantities", "coefficients"))
        if library == "Production":
            expected.update(_PRODUCTION)
    elif library != "DataCompute":
        bound = proof["binding"]["theorems"]
        _require(
            isinstance(bound, list)
            and all(review.text(name) for name in bound)
            and expected <= set(bound),
            "missing_theorem_binding",
        )
        expected = set(bound)
    _require(
        isinstance(audits, dict)
        and set(audits) == expected
        and all(
            isinstance(used, list) and all(isinstance(a, str) and a in _AXIOMS for a in used)
            for used in audits.values()
        ),
        "missing_or_disallowed_axioms",
    )
    result = {
        k: proof[k]
        for k in (
            "status",
            "library",
            "toolchain",
            "lean",
            "theorem",
            "claim",
            "assumptions",
            "binding",
            "evidence",
            "axioms",
        )
    }
    for key in ("source", "library_source"):
        _require(review.text(proof[key]), "missing_generated_source")
        result[key + "_sha256"] = _sha(proof[key])
    return result


def _recheck(row, data, engine_root, engine_sha256, check_proof):
    row["stage"] = "record"
    record = _record(data)
    # The submission parser already rejected duplicate keys, nonfinite numbers
    # and trailing input. Preserve decimal distinctions for the binding check.
    raw = json.loads(row["worker"]["stdout"], parse_float=Decimal)
    _require(
        _same_inputs(raw["record"]["arguments"], record["arguments"]),
        "record_input_precision_loss",
    )
    row["record_sha256"] = review.digest(record)
    row["engine_inputs_sha256"] = review.digest([record["tool"], record["arguments"]])
    with _frozen_engine(engine_root, engine_sha256, formal=check_proof) as engine:
        row["engine_version"] = engine.__version__
        _require(_declared_kind(engine, record["arguments"]["model"]), "unknown_model_kind")
        replay = engine.replay(record)
        _require(
            replay["status"] == "reproduced" and replay["tool"] == record["tool"],
            "record_not_reproduced",
        )
        row["record_replay"] = replay
        row["outputs_replayed"] = True
        if check_proof:
            row["stage"] = "certificate_binding"
            _require(
                _same_inputs(raw["lean_request"], data["lean_request"]),
                "certificate_input_precision_loss",
            )
            inputs, template = _bound_request(record, data["lean_request"])
            row["request_sha256"] = review.digest(inputs)
            row["stage"] = "kernel"
            started = time.monotonic()
            try:
                proof = engine.call_tool("check_certificate", inputs)
            finally:
                row["certificate_seconds"] = time.monotonic() - started
            # A rejected input can fail before reaching Lean. Measure the
            # complete trusted checker call only when it returned a report.
            row["lean_seconds"] = row["certificate_seconds"]
            row["kernel_status"] = proof.get("status")
            row["kernel_version"] = proof.get("lean")
            row["certificate"] = _certificate(proof, template)
            row["proved"] = True


def _attempt(index, parsed, arm, eligible, options):
    row = {
        "index": index,
        "program_sha256": _sha(parsed["program"]),
        "stage": "sandbox",
        "error": None,
        "outputs_replayed": False,
        "proved": False,
        "lean_seconds": None,
        "replay_seconds": None,
    }
    started = time.monotonic()
    try:
        worker = sandbox.run_python(parsed["program"], arm=arm, **options)
        row["worker"] = worker
        row["stdout_sha256"] = _sha(worker["stdout"])
        row["stderr_sha256"] = _sha(worker["stderr"])
        if not (
            worker["arm"] == arm
            and worker["engine_sha256"] == options["engine_sha256"]
            and worker["source_sha256"] == row["program_sha256"]
        ):
            raise sandbox.SandboxUnavailable("worker_binding_mismatch")
        _require(
            worker["status"] == "ok" and worker["returncode"] == 0,
            "worker_" + (worker["status"] if worker["status"] != "ok" else "nonzero_exit"),
        )
        row["stage"] = "output"
        data = submission.parse_replay_output(worker["stdout"], parsed, arm, eligible=eligible)
        if arm == "C":
            row["independent_sha256"] = review.digest(data["independent"])
        if arm == "A":
            row["outputs_replayed"] = True
        else:
            _recheck(
                row, data, options["engine_root"], options["engine_sha256"], arm == "C" and eligible
            )
        row["stage"] = "complete"
    except sandbox.SandboxUnavailable as exc:
        row.update(stage="isolation", error=str(exc), outputs_replayed=False, proved=False)
    except (
        ArithmeticError,
        LookupError,
        ValueError,
        TypeError,
        RuntimeError,
        AttributeError,
        OSError,
        ImportError,
    ) as exc:
        row["error"] = getattr(exc, "code", str(exc)) or type(exc).__name__
        if hasattr(exc, "code"):
            row["error_detail"] = str(exc)
    finally:
        row["replay_seconds"] = time.monotonic() - started
    return row


def reproduce(parsed, *, arm, eligible, engine_root=None, engine_sha256=None, timeout=10.0):
    """Return a private machine report. Never infer compliance or independence."""
    _require(arm in ("A", "B", "C") and type(eligible) is bool, "invalid_assignment")
    _require(type(timeout) in (int, float) and 0 < timeout <= 60, "invalid_timeout")
    _require(_digest(parsed["submission_sha256"]), "missing_receipt_digest")
    if arm == "A":
        _require(engine_root is None and engine_sha256 is None, "engine_forbidden")
    elif parsed["receipt_status"] == "submitted" and parsed["answer"]["status"] == "solved":
        _require(
            isinstance(engine_root, (str, Path))
            and sandbox.ENGINE_ROOT.fullmatch(str(engine_root))
            and _digest(engine_sha256),
            "registered_engine_required",
        )
    answer = parsed["answer"]
    report = {
        "schema": SCHEMA,
        "arm": arm,
        "eligible": eligible,
        "receipt_status": parsed["receipt_status"],
        "submission_sha256": parsed["submission_sha256"],
        "answer_sha256": review.digest(answer),
        "engine_sha256": engine_sha256,
        "answer_status": answer["status"] if answer else None,
        "runs": [],
        "timings": dict.fromkeys(_TIMINGS),
        "cost": dict.fromkeys(_TIMINGS),
        "manual_review": ["receipt_and_program", "arm_and_budget", "independence"],
        "automatic": {"outputs_replayed": False, "proved": False},
    }
    if parsed["receipt_status"] != "submitted" or answer is None:
        report.update(status="invalid", reason=parsed["error"])
        return report
    if answer["status"] != "solved":
        report.update(status="not_applicable", reason=answer["status"])
        return report
    report["program_sha256"] = _sha(parsed["program"])
    report["manual_review"].append("reported_values_and_claims")
    if arm != "A":
        report["manual_review"].append("record_to_output")
    if arm == "C":
        report["manual_review"].append("theorem_scope" if eligible else "ineligibility_reason")
    options = {"engine_root": engine_root, "engine_sha256": engine_sha256, "timeout": timeout}
    rows = report["runs"]
    for number in (1, 2, 3):
        row = _attempt(number, parsed, arm, eligible, options)
        rows.append(row)
        if row["stage"] == "isolation":
            # Never continue or fall back to host Python after a trust failure.
            break
    for key in _TIMINGS:
        samples = [r[key] for r in rows]
        if len(samples) == 3 and None not in samples:
            report["timings"][key] = samples
            report["cost"][key] = median(samples)
    report["automatic"] = {
        key: len(rows) == 3 and all(r[key] for r in rows) for key in ("outputs_replayed", "proved")
    }
    if len({r["engine_inputs_sha256"] for r in rows if "engine_inputs_sha256" in r}) > 1:
        report["manual_review"].append("different_engine_inputs")
        report["automatic"] = {"outputs_replayed": False, "proved": False}
        report["reason"] = "different_engine_inputs"
    report["status"] = (
        "automatic_pass"
        if report["automatic"]["outputs_replayed"] and all(r["stage"] == "complete" for r in rows)
        else "failed"
    )
    return report


def make_audit(
    report,
    *,
    receipt,
    compliant,
    independent,
    outputs_supported,
    theorem_in_scope,
    edits,
    evidence,
    costs=None,
):
    """Merge explicit human findings without upgrading failed automatic checks."""
    _require(
        report["schema"] == SCHEMA
        and _digest(receipt["run"])
        and _digest(receipt["source_sha256"])
        and receipt["submission_sha256"] == report["submission_sha256"]
        and receipt["receipt_status"] == report["receipt_status"]
        and review.digest(receipt["answer"]) == report["answer_sha256"],
        "receipt_mismatch",
    )
    _require(
        all(type(v) is bool for v in (compliant, independent, outputs_supported, theorem_in_scope))
        and type(edits) is int
        and edits >= 0
        and review.text(evidence),
        "missing_manual_review",
    )
    cost = dict.fromkeys(review.study.COSTS)
    if costs is not None:
        _require(
            isinstance(costs, dict) and costs.keys() <= cost.keys() - set(_TIMINGS), "invalid_costs"
        )
        for key, value in costs.items():
            _require(
                value is None
                or (
                    review.study._number(value)
                    and value >= 0
                    and (not key.endswith("_tokens") or type(value) is int)
                ),
                "invalid_costs",
            )
        cost.update(costs)
    cost.update(report["cost"])
    result = {
        "run": receipt["run"],
        "reproduced": report["automatic"]["outputs_replayed"] and outputs_supported,
        "compliant": compliant,
        "independent": independent,
        "eligible": report["eligible"],
        "proved": report["automatic"]["proved"] and theorem_in_scope,
        "edits": edits,
        "evidence": f"reproduction_sha256={review.digest(report)} | {evidence}",
        "timings": deepcopy(report["timings"]),
        "cost": cost,
    }
    review._audit(result, report["receipt_status"] != "submitted")
    return result
