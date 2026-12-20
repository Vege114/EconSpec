"""Synthetic certificate callback tests. No worker, external engine or Lean is executed."""

import io
import json
import signal
import sys
import unittest
from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call, patch

from tests.test_trial_reproduction import ENGINE, REQUEST, ROOT, certificate
from tools import trial_proof as proof

DIGEST = ENGINE["engine_sha256"]
LEAN = "/registered/bin/lean"


def response():
    template = proof.reproduction._TEMPLATES[REQUEST["model"]["kind"]]
    return {
        "status": "checked",
        "engine_version": "synthetic",
        "kernel_seconds": 0.01,
        "request_sha256": proof.reproduction.review.digest(REQUEST),
        "engine_sha256": DIGEST,
        "certificate": proof.reproduction._certificate(certificate(), template),
    }


class RequestTests(unittest.TestCase):
    def test_only_pure_data_for_six_frozen_template_families(self):
        for kind in proof.reproduction._TEMPLATES:
            with self.subTest(kind=kind):
                item = {"model": {"kind": kind}}
                if kind == "exchange.cobb_douglas":
                    item["transfer"] = {"good": "food", "from": "B", "to": "A", "amount": "1/2"}
                self.assertEqual(proof.parse_request(json.dumps(item)), item)
        item = {"model": {"kind": "static.competitive", "resources": {"劳动": "$T"}}}
        self.assertEqual(proof.parse_request(json.dumps(item)), item)

    def test_reject_duplicate_fields_precision_loss_and_nonfinite_numbers(self):
        for raw in (
            '{"model": {}, "model": {}}',
            '{"model": {"kind":"olg.diamond","parameters":{"a":0.10000000000000001}}}',
            '{"model": {"kind":"olg.diamond","parameters":{"a":1e-999}}}',
            '{"model": {"kind":"olg.diamond","parameters":{"a":NaN}}}',
            '{"model": {"kind":"olg.diamond","parameters":{"a":true}}}',
            json.dumps(REQUEST) + " extra",
            " " * proof.MAX_INPUT + json.dumps(REQUEST),
        ):
            with self.subTest(raw=raw[:60]), self.assertRaises(ValueError):
                proof.parse_request(raw)

    def test_free_text_scripts_paths_unknown_kinds_and_resource_bombs_never_launch(self):
        cyclic = {}
        cyclic["nest"] = cyclic
        cases = [
            b"abc",
            {"model": {"kind": "unknown"}},
            {"model": {"kind": "economy.system"}},
            {"model": {"kind": "exchange.cobb_douglas"}},
            REQUEST | {"transfer": {}},
            REQUEST | {"record": {}},
            {"model": {"kind": "olg.diamond", "parameters": {"a": "/untrusted/path"}}},
            {"model": {"kind": "olg.diamond", "parameters": {"a": "#eval x"}}},
            {"model": {"kind": "olg.diamond", "parameters": {"a": "import x"}}},
            {"model": {"kind": "olg.diamond", "parameters": {"a": float("inf")}}},
            {"model": {"kind": "olg.diamond", "parameters": {"a": object()}}},
            {"model": {"kind": "olg.diamond", "parameters": {"a": 1 << 2048}}},
            {"model": {"kind": "olg.diamond", "parameters": cyclic}},
            {"model": {"kind": "olg.diamond", "parameters": {"a": ["1"] * 5000}}},
            {"model": {"kind": "olg.diamond", "parameters": {"a": ["1" * 500] * 100}}},
        ]
        for key in (
            "source",
            "lean",
            "command",
            "path",
            "executable",
            "argv",
            "script",
            "library_source",
        ):
            cases.append(REQUEST | {key: "unused"})
            cases.append({"model": {"kind": "olg.diamond", "parameters": {key: "unused"}}})
        with (
            patch.object(proof.sandbox, "_check_host") as host,
            patch.object(proof, "_launch") as launch,
        ):
            for index, request in enumerate(cases):
                with self.subTest(index=index):
                    result = proof.check_certificate(request, **ENGINE)
                    self.assertEqual(result["status"], "rejected")
                    self.assertFalse(result["verified"])
            host.assert_not_called()
            launch.assert_not_called()

    def test_coordinator_settings_never_come_from_request(self):
        for change in (
            {"engine_root": "."},
            {"engine_sha256": "?"},
            {"timeout": False},
            {"timeout": 61},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                proof.check_certificate(REQUEST, **(ENGINE | change))


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.host = self.enterContext(patch.object(proof.sandbox, "_check_host"))
        self.digest = self.enterContext(
            patch.object(proof.sandbox, "engine_digest", return_value=DIGEST)
        )
        self.binary = self.enterContext(patch.object(proof.shutil, "which", return_value=LEAN))
        self.file = self.enterContext(
            patch.object(proof.sandbox, "_file_digest", return_value="f" * 64)
        )
        self.launch = self.enterContext(
            patch.object(proof, "_launch", return_value=proof._encode(response()))
        )

    def test_approved_result_records_timings_theorem_scope_and_axioms(self):
        before = deepcopy(REQUEST)
        r = proof.check_certificate(REQUEST, timeout=3.3, **ENGINE)
        self.assertEqual(REQUEST, before)
        self.assertEqual(r["status"], "checked")
        self.assertTrue(r["verified"])
        self.assertEqual(r["theorem"], "EconSpec.DataCompute.zero_privacy")
        self.assertEqual(r["certificate"]["evidence"]["theorem"], "proved_conditional")
        self.assertEqual(r["certificate"]["axioms"], certificate()["axioms"])
        self.assertEqual(r["certificate"]["assumptions"], certificate()["assumptions"])
        self.assertNotIn("source", r["certificate"])
        self.assertEqual(r["cpu_limit_seconds"], 4)
        self.assertEqual(r["kernel_seconds"], 0.01)
        self.assertGreaterEqual(r["seconds"], 0)
        self.assertEqual(self.digest.call_count, 2)
        self.assertEqual(self.file.call_count, 2)
        payload, root, digest, _, cpu, executable = self.launch.call_args.args
        self.assertEqual(json.loads(payload), before)
        self.assertEqual((root, digest, cpu, executable), (ROOT, DIGEST, 4, Path(LEAN)))
        self.assertLessEqual(len(proof._encode(r)), proof.MAX_OUTPUT)

    def test_preflight_and_drift_fail_closed(self):
        self.host.side_effect = proof.sandbox.SandboxUnavailable("unapproved runtime")
        self.assertEqual(proof.check_certificate(REQUEST, **ENGINE)["status"], "error")
        self.host.side_effect = None
        self.binary.return_value = "relative/lean"
        self.assertEqual(proof.check_certificate(REQUEST, **ENGINE)["status"], "error")
        self.binary.return_value = LEAN
        self.digest.return_value = "0" * 64
        self.assertEqual(proof.check_certificate(REQUEST, **ENGINE)["status"], "error")
        self.launch.assert_not_called()
        self.digest.side_effect = [DIGEST, "0" * 64, DIGEST, DIGEST]
        self.assertFalse(proof.check_certificate(REQUEST, **ENGINE)["verified"])
        self.file.side_effect = ["1" * 64, "2" * 64]
        self.assertFalse(proof.check_certificate(REQUEST, **ENGINE)["verified"])

    def test_worker_error_or_timeout_never_passes(self):
        for failure, status in (
            (TimeoutError(), "timeout"),
            (proof._OutputLimit(), "output_limit"),
            (OSError("private host details"), "error"),
        ):
            with self.subTest(status=status):
                self.launch.side_effect = failure
                result = proof.check_certificate(REQUEST, **ENGINE)
                self.assertEqual(result["status"], status)
                self.assertNotIn("private host details", json.dumps(result))
                self.assertNotIn("certificate", result)
        self.assertEqual(self.digest.call_count, 6)

    def test_wrong_payload_missing_theorem_and_bad_axioms_cannot_be_attested(self):
        data = response()
        for key, value in (
            ("request_sha256", "1" * 64),
            ("engine_sha256", "2" * 64),
            ("kernel_seconds", -1),
            ("certificate", data["certificate"] | {"theorem": "other"}),
            ("certificate", data["certificate"] | {"source": "unexpected"}),
            ("certificate", data["certificate"] | {"axioms": {"checked": []}}),
            (
                "certificate",
                data["certificate"]
                | {"axioms": data["certificate"]["axioms"] | {"checked": ["sorryAx"]}},
            ),
        ):
            with self.subTest(key=key):
                self.launch.return_value = proof._encode(data | {key: value})
                result = proof.check_certificate(REQUEST, **ENGINE)
                self.assertFalse(result["verified"])
                self.assertEqual(result["status"], "error")
        self.launch.return_value = b"a" * (proof.MAX_OUTPUT + 1)
        self.assertEqual(proof.check_certificate(REQUEST, **ENGINE)["status"], "output_limit")

    def test_failures_communicate_only_a_safe_code_to_the_model(self):
        self.launch.return_value = proof._encode(
            {
                "status": "rejected",
                "error": "unsupported_proof",
                "traceback": "private",
                "engine_sha256": DIGEST,
                "request_sha256": response()["request_sha256"],
            }
        )
        result = proof.check_certificate(REQUEST, **ENGINE)
        self.assertFalse(result["verified"])
        self.assertEqual(result["reason"], "unsupported_proof")
        self.assertNotIn("traceback", result)


class TrustedWorkerTests(unittest.TestCase):
    def setUp(self):
        self.engine = Mock(__version__="synthetic")
        self.engine.call_tool.side_effect = [{}, certificate()]
        self.context = self.enterContext(
            patch.object(
                proof.reproduction, "_frozen_engine", return_value=nullcontext(self.engine)
            )
        )
        self.declared = self.enterContext(
            patch.object(proof.reproduction, "_declared_kind", return_value=True)
        )
        self.library = self.enterContext(patch.object(Path, "is_file", return_value=True))
        self.hash = self.enterContext(
            patch.object(
                proof.sandbox,
                "_file_digest",
                return_value=response()["certificate"]["library_source_sha256"],
            )
        )

    def test_regenerates_only_from_the_numeric_model_and_package_library(self):
        r = proof._check_instance(REQUEST, ROOT, DIGEST)
        self.context.assert_called_once_with(ROOT, DIGEST, formal=True)
        self.assertEqual(
            self.engine.call_tool.call_args_list,
            [
                call("validate_model", {"model": REQUEST["model"]}),
                call("check_certificate", REQUEST),
            ],
        )
        self.hash.assert_called_once_with(ROOT / "econspec" / "formal" / "DataCompute.lean")
        self.assertEqual(r["certificate"], response()["certificate"])

    def test_no_fallback_to_an_unbundled_library_or_unregistered_model(self):
        self.declared.return_value = False
        with self.assertRaises(ValueError):
            proof._check_instance(REQUEST, ROOT, DIGEST)
        self.declared.return_value = True
        self.library.return_value = False
        with self.assertRaises(ValueError):
            proof._check_instance(REQUEST, ROOT, DIGEST)
        self.engine.call_tool.assert_not_called()
        self.library.return_value = True
        self.hash.return_value = "0" * 64
        with self.assertRaises(ValueError):
            proof._check_instance(REQUEST, ROOT, DIGEST)

    def test_cpu_and_core_limits_checked_not_just_requested(self):
        fake = SimpleNamespace(
            RLIMIT_CPU=1,
            RLIMIT_CORE=2,
            RLIMIT_FSIZE=3,
            setrlimit=Mock(),
            getrlimit=Mock(return_value=(0, 0)),
        )
        with patch.dict(sys.modules, {"resource": fake}), self.assertRaises(ValueError):
            proof._limits(2)
        fake.setrlimit.assert_called_once_with(1, (2, 2))

    def test_fresh_process_never_receives_request_in_argv_and_kills_group(self):
        fake = MagicMock(pid=9999)
        popen = self.enterContext(
            patch.object(proof.subprocess, "Popen", return_value=nullcontext(fake))
        )
        kill = self.enterContext(patch.object(proof.os, "killpg"))
        self.enterContext(
            patch.object(proof, "TemporaryDirectory", return_value=nullcontext("/empty"))
        )
        self.enterContext(patch.object(proof, "TemporaryFile", return_value=io.BytesIO()))
        self.enterContext(patch.object(proof, "_read_output", side_effect=TimeoutError))
        with self.assertRaises(TimeoutError):
            proof._launch(proof._encode(REQUEST), ROOT, DIGEST, float("inf"), 2, Path(LEAN))
        argv = popen.call_args.args[0]
        self.assertNotIn(REQUEST["model"]["kind"], " ".join(argv))
        self.assertTrue(all(flag in argv for flag in ("-I", "-S", "-B")))
        kw = popen.call_args.kwargs
        self.assertEqual(kw["cwd"], "/empty")
        self.assertEqual(kw["env"], {"LANG": "C", "PATH": "/registered/bin", "TMPDIR": "/empty"})
        self.assertTrue(kw["start_new_session"])
        self.assertTrue(kw["close_fds"])
        kill.assert_called_once_with(9999, signal.SIGKILL)
        fake.wait.assert_called_once()

    def test_oversized_pipe_output_is_never_partially_parsed(self):
        proc = MagicMock()
        selector = MagicMock()
        selector.select.return_value = [True]
        with (
            patch.object(proof.selectors, "DefaultSelector", return_value=nullcontext(selector)),
            patch.object(proof.os, "read", side_effect=lambda fd, n: b"a" * n),
            self.assertRaises(proof._OutputLimit),
        ):
            proof._read_output(proc, float("inf"))
        proc.wait.assert_not_called()
