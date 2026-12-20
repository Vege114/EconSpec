"""Protocol tests never execute supplied programs. Run this module directly for a
separate, opt-in macOS check using only the synthetic samples in live_worker_check.
"""

import hashlib
import json
import os
import re
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from tools import trial_sandbox as worker

ROOT = Path("/private/tmp/econspec-trial-abcdefgh")
PROGRAM = "print('四分之三')"


@contextmanager
def artificial_package():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        with patch.object(worker, "ENGINE_ROOT", re.compile(re.escape(str(root)))):
            pkg = root / "econspec"
            pkg.mkdir(mode=0o700)
            (pkg / "__init__.py").write_text("VALUE = 3\n")
            (pkg / "__init__.py").chmod(0o600)
            yield root


class TrialSetup(unittest.TestCase):
    def test_no_unsupported_platform_fallback(self):
        with (
            patch.object(worker.sys, "platform", "unknown"),
            patch.object(worker.subprocess, "Popen") as spawn,
            self.assertRaises(worker.SandboxUnavailable),
        ):
            worker.run_python(PROGRAM, arm="A")
        spawn.assert_not_called()

    def test_arm_paths_deadline_and_input_limits_are_trusted_configuration(self):
        with patch.object(worker, "_check_host") as check:
            for args in [
                {"arm": "D"},
                {"arm": "A", "engine_root": ROOT},
                {"arm": "A", "engine_sha256": "a" * 64},
                {"arm": "B"},
                {"arm": "C", "engine_root": ROOT},
                {"arm": "C", "engine_root": ROOT, "engine_sha256": "not-digest"},
                {"arm": "B", "engine_root": ".", "engine_sha256": "a" * 64},
                {"arm": "A", "timeout": True},
                {"arm": "A", "timeout": float("nan")},
                {"arm": "A", "timeout": 0},
                {"arm": "A", "timeout": 61},
            ]:
                with self.subTest(args=args), self.assertRaises(ValueError):
                    worker.run_python(PROGRAM, **args)
            for source in (b"bytes", "", " \n", "a\0b", "文" * (worker.MAX_SOURCE // 3 + 1)):
                with self.assertRaises(ValueError):
                    worker.run_python(source, arm="A")
        check.assert_not_called()

    def test_default_deny_profile_exposes_only_package_for_bc(self):
        a, bc = worker._profile(None), worker._profile(ROOT)
        for profile in (a, bc):
            self.assertIn("(deny default)", profile)
            self.assertIn("(deny network* process-fork file-write*)", profile)
            self.assertIn('(import "dyld-support.sb")', profile)
            self.assertIn(f'(allow process-exec (literal "{worker.PYTHON}"))', profile)
            self.assertIn(
                f'(deny file-read* file-map-executable (subpath "{worker.STDLIB}/site-packages"))',
                profile,
            )
            self.assertNotIn("/Users/", profile)
            self.assertNotIn("(allow file-write", profile)
            self.assertNotIn("(allow network", profile)
            self.assertNotIn("(allow process-fork", profile)
            self.assertNotIn('(import "system.sb")', profile)
        self.assertNotIn("econspec", a)
        self.assertIn(f'(allow file-read* (subpath "{ROOT}/econspec"))', bc)
        for hidden in ("examples", "static", "formal"):
            self.assertIn(f'(deny file-read* (subpath "{ROOT}/econspec/{hidden}"))', bc)
        self.assertIn(f'(deny file-read* (literal "{ROOT}/econspec/trial_data.json"))', bc)
        self.assertNotIn(f'(subpath "{ROOT}")', bc)
        for invalid in ("/", "./econspec", str(ROOT / "child"), str(ROOT) + " "):
            with self.assertRaises(ValueError):
                worker._profile(invalid)

    def test_dedicated_tree_is_bound_by_name_and_content(self):
        with artificial_package() as root:
            digest = worker.engine_digest(root)
            pkg = root / "econspec"
            self.assertEqual(worker.engine_digest(root), digest)
            (root / "ignore.txt").write_text("outside package")
            self.assertEqual(worker.engine_digest(root), digest)
            (pkg / "__init__.py").write_text("VALUE = 4\n")
            self.assertNotEqual(worker.engine_digest(root), digest)
            with (
                patch.object(worker, "_check_host"),
                patch.object(worker.subprocess, "Popen") as spawn,
                self.assertRaises(worker.SandboxUnavailable),
            ):
                worker.run_python(PROGRAM, arm="B", engine_root=root, engine_sha256=digest)
            spawn.assert_not_called()

    def test_reject_links_caches_and_mutable_package(self):
        for kind in ("link", "hardlink", "cache", "mode"):
            with self.subTest(kind=kind), artificial_package() as root:
                pkg = root / "econspec"
                if kind == "link":
                    (pkg / "other.py").symlink_to("__init__.py")
                elif kind == "hardlink":
                    os.link(pkg / "__init__.py", pkg / "copy.py")
                elif kind == "cache":
                    (pkg / "__pycache__").mkdir()
                else:
                    (pkg / "__init__.py").chmod(0o666)
                with self.assertRaises(worker.SandboxUnavailable):
                    worker.engine_digest(root)


@contextmanager
def synthetic_pipes(events, *, code=0, memory=lambda _: 100):
    """A deterministic stream transcript. No Python worker or OS command runs."""
    proc, sel = MagicMock(), MagicMock()
    proc.__enter__.return_value = proc
    proc.wait.return_value = proc.returncode = code
    proc.poll.return_value = code
    streams = {name: MagicMock() for name in ("stdout", "stderr", "input")}
    proc.stdin, proc.stdout, proc.stderr = (streams[k] for k in ("input", "stdout", "stderr"))
    sel.__enter__.return_value = sel
    sel.get_map.side_effect = lambda: bool(events)
    received = bytearray()
    current = None

    def select(_timeout):
        nonlocal current
        stream, current = events.pop(0)
        return [(SimpleNamespace(data=stream, fd=1, fileobj=streams[stream]), 0)]

    def write(_fd, data):
        received.extend(data)
        return len(data)

    sel.select.side_effect = select
    with (
        patch.object(worker, "_check_host"),
        patch.object(worker, "_memory_reader", return_value=memory),
        patch.object(worker.subprocess, "Popen", return_value=proc) as spawn,
        patch.object(worker.selectors, "DefaultSelector", return_value=sel),
        patch.object(worker.os, "set_blocking"),
        patch.object(worker.os, "write", side_effect=write),
        patch.object(worker.os, "read", side_effect=lambda *_: current),
    ):
        yield received, spawn


class TrialTransport(unittest.TestCase):
    def test_timeout_or_failed_bootstrap_never_releases_source(self):
        for events in (
            [("stdout", b"")],
            [("stderr", b"sandbox unavailable")],
            [("stdout", worker.READY[:3]), ("stdout", b"other")],
        ):
            with synthetic_pipes(events) as (sent, spawn):
                with self.assertRaises(worker.SandboxUnavailable):
                    worker.run_python(PROGRAM, arm="A")
                self.assertEqual(sent, b"")
                self.assertEqual(spawn.call_count, 1)
        with (
            synthetic_pipes([]) as (sent, _),
            patch.object(worker.time, "monotonic", side_effect=[0, 1, 11]),
            self.assertRaises(worker.SandboxUnavailable),
        ):
            worker.run_python(PROGRAM, arm="A")
        self.assertEqual(sent, b"")

    def test_only_handshake_then_pipe_input_and_clean_environment(self):
        events = [
            ("stdout", worker.READY[:4]),
            ("stdout", worker.READY[4:]),
            ("input", None),
            ("stdout", b"3/4\n"),
            ("stderr", b"note"),
        ]
        with synthetic_pipes(events) as (sent, spawn):
            result = worker.run_python(PROGRAM, arm="A")
        self.assertEqual(sent, PROGRAM.encode())
        self.assertEqual(result["source_sha256"], hashlib.sha256(sent).hexdigest())
        self.assertEqual(result["stdout"], "3/4\n")
        self.assertEqual(result["stderr"], "note")
        self.assertEqual(result["status"], "ok")
        command = spawn.call_args.args[0]
        self.assertEqual(command[:2], [worker.SANDBOX, "-p"])
        self.assertNotIn(PROGRAM, " ".join(command))
        self.assertIn("-I", command)
        self.assertIn("-S", command)
        self.assertIn("-B", command)
        options = spawn.call_args.kwargs
        self.assertEqual(options["env"], {"LANG": "C"})
        self.assertEqual(options["cwd"], "/")
        self.assertTrue(options["close_fds"])
        self.assertFalse(options.get("shell"))

    def test_failed_program_and_invalid_utf8(self):
        for code, data in ((1, b"bad arithmetic"), (0, b"\xff")):
            events = [("stdout", worker.READY), ("input", None), ("stderr", data)]
            with synthetic_pipes(events, code=code):
                self.assertEqual(worker.run_python(PROGRAM, arm="A")["status"], "error")

    def test_shared_output_memory_and_wall_limits(self):
        def events():
            return [("stdout", worker.READY), ("input", None), ("stdout", b"3"), ("stderr", b"abc")]

        with synthetic_pipes(events()), patch.object(worker, "MAX_OUTPUT", 3):
            result = worker.run_python(PROGRAM, arm="A")
            self.assertEqual(result["status"], "output_limit")
            self.assertEqual(result["stdout"] + result["stderr"], "3ab")
        sizes = iter([100, 100, worker.MAX_MEMORY + 1])
        with synthetic_pipes(events(), memory=lambda _: next(sizes)):
            self.assertEqual(worker.run_python(PROGRAM, arm="A")["status"], "memory_limit")
        with (
            synthetic_pipes(events()),
            patch.object(worker.time, "monotonic", side_effect=[0, 1, 2, 3, 11, 12]),
        ):
            self.assertEqual(worker.run_python(PROGRAM, arm="A")["status"], "timeout")

    def test_changed_engine_discards_result(self):
        events = [("stdout", worker.READY), ("input", None), ("stdout", b"3")]
        with (
            synthetic_pipes(events),
            patch.object(worker, "engine_digest", side_effect=["a" * 64, "b" * 64]),
            self.assertRaises(worker.SandboxUnavailable),
        ):
            worker.run_python(PROGRAM, arm="C", engine_root=ROOT, engine_sha256="a" * 64)


def live_worker_check():
    """Manually requested check, separate from platform-independent CI."""
    expected = unittest.TestCase()
    results = {}

    def check(name, source, *, status="ok", stdout=None, arm="A", **options):
        row = worker.run_python(source, arm=arm, **options)
        expected.assertEqual(row["status"], status)
        if stdout is not None:
            expected.assertEqual(row["stdout"], stdout)
        results[name] = row["status"]

    check("fraction", "from fractions import Fraction\nprint(Fraction(6, 8))", stdout="3/4\n")
    check("unicode", PROGRAM, stdout="四分之三\n")
    check("bounded-output", "print('a' * 1048576)", status="output_limit")
    check("deadline", "from time import sleep\nsleep(2)", status="timeout", timeout=0.75)
    check("arithmetic-error", "print(1 / 0)", status="error")
    with tempfile.TemporaryDirectory(dir="/private/tmp", prefix="econspec-trial-") as tmp:
        root = Path(tmp)
        pkg = root / "econspec"
        pkg.mkdir(mode=0o700)
        (pkg / "__init__.py").write_text("from .example import VALUE\n")
        (pkg / "example.py").write_text(
            "from pathlib import Path\nimport json, statistics, decimal\n"
            "VALUE = json.loads(Path(__file__).with_suffix('.json').read_text())['value']\n"
        )
        (pkg / "example.json").write_text('{"value":3}')
        digest = worker.engine_digest(root)
        for arm in ("B", "C"):
            check(
                f"fixture-{arm}",
                "import econspec\nprint(econspec.VALUE / 4)",
                arm=arm,
                engine_root=root,
                engine_sha256=digest,
                stdout="0.75\n",
            )
    return results


if __name__ == "__main__":
    print(json.dumps(live_worker_check()))
