"""Pre-delivery certificate callback for arm C of the offline trial.

The public boundary accepts only model data. The trusted coordinator chooses
the frozen installation and timeout. No submitted source enters a subprocess
argument, the import path, a file name or the Lean process.
"""

from __future__ import annotations

import json
import math
import os
import re
import selectors
import shutil
import signal
import subprocess
import sys
import time
from contextlib import suppress
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile

if __package__:
    from . import trial_reproduction as reproduction
else:
    # Isolated Python omits the directory containing this trusted script.
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_reproduction as reproduction

sandbox = reproduction.sandbox
MAX_INPUT = 32 * 1024
MAX_OUTPUT = 64 * 1024
MAX_SECONDS = 60
_MAX_DEPTH = 16
_MAX_NODES = 4096
_NAME = re.compile(r"[\w-]{1,48}")
_SCALAR = re.compile(
    r"[+-]?(?:[0-9]+/[1-9][0-9]*|(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?)"
)
# These templates need only numbers, economic identifiers and fixed tags.
# Free-text provenance belongs in the trial archive, outside the callback.
_MODEL_FIELDS = {
    "exchange.cobb_douglas": {"goods", "agents", "numeraire"},
    "static.competitive": {
        "goods",
        "households",
        "firms",
        "parameters",
        "markets",
        "numeraire",
        "resources",
    },
    "data_compute.xie_wei_li_2026": {"parameters"},
    "policy.instrument_mix": {
        "base",
        "subsidies",
        "data_income_tax",
        "household_data_share",
        "innovation_capacity",
        "public_rent_share",
    },
    "growth.knowledge_compute": {"periods", "policy", "parameters"},
    "olg.diamond": {"periods", "parameters"},
}
_FORBIDDEN = {
    "source",
    "library_source",
    "market_sources",
    "proof",
    "command",
    "cmd",
    "path",
    "script",
    "python",
    "program",
    "lean",
    "lean_path",
    "executable",
    "toolchain",
    "argv",
}


class _OutputLimit(Exception):
    pass


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _encode(data):
    return json.dumps(
        data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


def _validate_tree(request):
    """Bound work before serialization, even for direct non-JSON Python inputs."""
    remaining = _MAX_NODES

    def visit(value, depth=0):
        nonlocal remaining
        remaining -= 1
        _require(remaining >= 0 and depth <= _MAX_DEPTH, "request_complexity")
        if type(value) is dict:
            _require(len(value) <= remaining, "request_complexity")
            for key, item in value.items():
                _require(
                    type(key) is str and _NAME.fullmatch(key) and key.lower() not in _FORBIDDEN,
                    "forbidden_field",
                )
                visit(item, depth + 1)
        elif type(value) is list:
            _require(len(value) <= remaining, "request_complexity")
            for item in value:
                visit(item, depth + 1)
        elif type(value) is str:
            _require(
                len(value) <= 512
                and (
                    value in _MODEL_FIELDS
                    or _NAME.fullmatch(value)
                    or _SCALAR.fullmatch(value)
                    or (value.startswith("$") and _NAME.fullmatch(value[1:]))
                ),
                "expected_scalar_or_identifier",
            )
        else:
            _require(
                value is None
                or (type(value) is int and value.bit_length() <= 1024)
                or (type(value) is float and math.isfinite(value)),
                "invalid_scalar",
            )

    visit(request)


def _request_bytes(request):
    _validate_tree(request)
    _require(
        type(request) is dict
        and set(request) in ({"model"}, {"model", "transfer"})
        and type(request["model"]) is dict
        and request["model"],
        "expected_model_request",
    )
    model = request["model"]
    kind = model.get("kind", reproduction._EXCHANGE)
    _require(
        type(kind) is str and kind in _MODEL_FIELDS and kind in reproduction._TEMPLATES,
        "unsupported_certificate_template",
    )
    _require(model.keys() <= _MODEL_FIELDS[kind] | {"kind"}, "unexpected_model_fields")
    if kind == reproduction._EXCHANGE:
        transfer = request.get("transfer")
        _require(
            type(transfer) is dict and set(transfer) == {"good", "from", "to", "amount"},
            "required_transfer",
        )
    else:
        _require("transfer" not in request, "unexpected_transfer")
    payload = _encode(request)
    _require(len(payload) <= MAX_INPUT, "request_too_large")
    return payload


def parse_request(raw):
    """Strictly decode one wire request, rejecting duplicate keys and decimal loss."""
    _require(
        type(raw) is str and len(raw) <= MAX_INPUT and len(raw.encode("utf-8")) <= MAX_INPUT,
        "request_too_large",
    )
    data = reproduction.submission._decode(raw)
    _request_bytes(data)
    _require(
        reproduction._same_inputs(json.loads(raw, parse_float=Decimal), data),
        "input_precision_loss",
    )
    return data


def _check_instance(request, root, digest):
    """Only the independently pinned engine generates any source code."""
    model = request["model"]
    kind = model.get("kind", reproduction._EXCHANGE)
    template = reproduction._TEMPLATES[kind]
    with reproduction._frozen_engine(root, digest, formal=True) as engine:
        _require(reproduction._declared_kind(engine, model), "unsupported_frozen_model")
        # Never fall back to a checkout's formal/ tree or a caller-selected library.
        library = root / "econspec" / "formal" / (template[0] + ".lean")
        _require(library.is_file(), "missing_frozen_library")
        engine.call_tool("validate_model", {"model": model})
        started = time.monotonic()
        proof = engine.call_tool("check_certificate", request)
        elapsed = time.monotonic() - started
        certificate = reproduction._certificate(proof, template)
        _require(
            certificate["library_source_sha256"] == sandbox._file_digest(library),
            "wrong_proof_library",
        )
        return {
            "status": "checked",
            "engine_version": engine.__version__,
            "kernel_seconds": elapsed,
            "certificate": certificate,
        }


def _limits(seconds):
    import resource

    for name, limit in (
        (resource.RLIMIT_CPU, seconds),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_FSIZE, 128 * 1024 * 1024),
    ):
        resource.setrlimit(name, (limit, limit))
        _require(resource.getrlimit(name) == (limit, limit), "missing_resource_limit")


def _worker():
    """Private fixed entry point, run only in an isolated offline child."""
    _require(
        sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode,
        "unsafe_interpreter",
    )
    _, _, root, digest, cpu = sys.argv
    root = sandbox._safe_root(root)
    _require(reproduction._digest(digest) and 1 <= int(cpu) <= MAX_SECONDS, "worker_config")
    _limits(int(cpu))
    payload = sys.stdin.buffer.read(MAX_INPUT + 1)
    request = parse_request(payload.decode("utf-8"))
    sys.path.append(str(root))
    try:
        result = _check_instance(request, root, digest)
    except ValueError as exc:
        # No raw user fields, filesystem paths or compiler diagnostics in errors.
        code = getattr(exc, "code", "invalid_certificate")
        status = "error" if code.startswith(("lean_", "missing_lean")) else "rejected"
        result = {"status": status, "error": code}
    result["request_sha256"] = sandbox._sha(payload)
    result["engine_sha256"] = digest
    sys.stdout.buffer.write(_encode(result))


def _read_output(proc, deadline):
    """Bound memory and time while draining a pipe. Never use partial results."""
    data = bytearray()
    with selectors.DefaultSelector() as sel:
        sel.register(proc.stdout, selectors.EVENT_READ)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not sel.select(remaining):
                raise TimeoutError
            chunk = os.read(proc.stdout.fileno(), min(8192, MAX_OUTPUT + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
            if len(data) > MAX_OUTPUT:
                raise _OutputLimit
    try:
        code = proc.wait(timeout=max(0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError from exc
    if code == -signal.SIGXCPU or time.monotonic() > deadline:
        raise TimeoutError
    _require(code == 0, "worker_failed")
    return bytes(data)


def _launch(payload, root, digest, deadline, cpu, lean):
    args = [
        sandbox.PYTHON,
        "-I",
        "-S",
        "-B",
        "-u",
        "-X",
        "utf8",
        str(Path(__file__).resolve()),
        "--worker",
        str(root),
        digest,
        str(cpu),
    ]
    # Keep the data off the command line and the working directory empty.
    with TemporaryDirectory(prefix="trial-proof-") as work, TemporaryFile("w+b") as source:
        source.write(payload)
        source.seek(0)
        if time.monotonic() >= deadline:
            raise TimeoutError
        with subprocess.Popen(
            args,
            stdin=source,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=work,
            env={"PATH": str(lean.parent), "LANG": "C", "TMPDIR": work},
            close_fds=True,
            start_new_session=True,
        ) as proc:
            try:
                return _read_output(proc, deadline)
            except BaseException:
                # The checker may have an active compiler child of its own.
                with suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                raise


def _response(raw, report, kind):
    if len(raw) > MAX_OUTPUT:
        raise _OutputLimit
    result = reproduction.submission._decode(raw.decode("utf-8"))
    _require(
        result["request_sha256"] == report["request_sha256"]
        and result["engine_sha256"] == report["engine_sha256"]
        and result["status"] in ("checked", "rejected", "error"),
        "worker_binding_mismatch",
    )
    if result["status"] != "checked":
        _require(re.fullmatch("[a-z0-9_]{1,80}", result["error"]), "unexpected_error_code")
        return {"status": result["status"], "error": result["error"]}
    proof = result["certificate"]
    _require(
        set(proof)
        == {
            "library",
            "status",
            "theorem",
            "assumptions",
            "claim",
            "evidence",
            "binding",
            "lean",
            "toolchain",
            "axioms",
            "source_sha256",
            "library_source_sha256",
        }
        and (proof["library"], proof["theorem"], proof["evidence"]["theorem"])
        == reproduction._TEMPLATES[kind]
        and proof["status"] == "checked"
        and proof["evidence"]["calculation"] == "verified"
        and proof["theorem"] in proof["axioms"]
        and "checked" in proof["axioms"]
        and all(
            type(used) is list and set(used) <= reproduction._AXIOMS
            for used in proof["axioms"].values()
        )
        and reproduction._digest(proof["source_sha256"])
        and reproduction._digest(proof["library_source_sha256"])
        and type(result["kernel_seconds"]) in (int, float)
        and 0 <= result["kernel_seconds"] <= report["timeout"],
        "certificate_scope_mismatch",
    )
    return {
        "status": "checked",
        "verified": True,
        "theorem": proof["theorem"],
        "claim": proof["claim"],
        "certificate": proof,
        "kernel_seconds": result["kernel_seconds"],
        "engine_version": result["engine_version"],
    }


def check_certificate(request, *, engine_root, engine_sha256, timeout=60.0):
    """Run a bounded preflight. Installation and deadline are coordinator settings."""
    started = time.monotonic()
    root = sandbox._safe_root(engine_root)
    _require(
        reproduction._digest(engine_sha256)
        and type(timeout) in (int, float)
        and 0 < timeout <= MAX_SECONDS,
        "invalid_registration_or_deadline",
    )
    deadline = started + timeout
    report = {
        "engine_sha256": engine_sha256,
        "request_sha256": None,
        "verified": False,
        "timeout": timeout,
        "cpu_limit_seconds": math.ceil(timeout),
    }
    try:
        payload = _request_bytes(request)
    except (ValueError, TypeError, RecursionError):
        return report | {
            "status": "rejected",
            "error": "invalid_request",
            "reason": "invalid_request",
            "seconds": time.monotonic() - started,
        }
    report["request_sha256"] = sandbox._sha(payload)
    try:
        sandbox._check_host()
        _require(sandbox.engine_digest(root) == engine_sha256, "engine_digest_mismatch")
        binary = shutil.which("lean")
        _require(binary is not None and Path(binary).is_absolute(), "no_trusted_lean")
        lean = Path(binary)
        report["lean_binary_sha256"] = sandbox._file_digest(lean)
        try:
            raw = _launch(payload, root, engine_sha256, deadline, math.ceil(timeout), lean)
        finally:
            _require(
                sandbox.engine_digest(root) == engine_sha256
                and sandbox._file_digest(lean) == report["lean_binary_sha256"],
                "runtime_changed",
            )
        if time.monotonic() > deadline:
            raise TimeoutError
        result = _response(raw, report, request["model"].get("kind", reproduction._EXCHANGE))
        if len(_encode(report | result)) + 128 > MAX_OUTPUT:
            raise _OutputLimit
        report.update(result)
    except TimeoutError:
        report.update(status="timeout", error="deadline_exceeded")
    except _OutputLimit:
        report.update(status="output_limit", error="oversize_worker_output")
    except (sandbox.SandboxUnavailable, OSError, subprocess.SubprocessError):
        report.update(status="error", error="worker_unavailable")
    except (LookupError, TypeError, ValueError, RecursionError, AttributeError):
        report.update(status="error", error="unverified_worker_or_result")
    if "error" in report:
        report["reason"] = report["error"]
    report["seconds"] = time.monotonic() - started
    return report


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "--worker":
        raise SystemExit("Use the trusted coordinator's check_certificate callback")
    _worker()
