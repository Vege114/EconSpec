"""Exercise the public CLI without any optional software or network."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import econspec
from econspec import research_package
from tests.test_portable_study import sha, toy_study, toy_wheel


class StudyCommands(unittest.TestCase):
    def execute(self, *args, code=0):
        run = subprocess.run(
            [sys.executable, "-B", "-m", "econspec", "study", *args],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(run.returncode, code, (run.stdout, run.stderr))
        if code:
            self.assertEqual(run.stdout, "")
            return json.loads(run.stderr)["error"]
        self.assertEqual(run.stderr, "")
        return json.loads(run.stdout)

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.spec = root / "研究输入.json"
        self.spec.write_text(json.dumps(toy_study(), ensure_ascii=False), encoding="utf-8")
        self.bundle = root / "research"
        self.archive = root / "交付归档.zip"
        self.wheel = root / f"econspec-{econspec.__version__}-py3-none-any.whl"
        toy_wheel(self.wheel)
        self.report = self.execute("build", self.spec, "--output", self.bundle)
        self.sha = self.report["manifest_sha256"]
        self.options = [
            "--manifest-sha256",
            self.sha,
            "--wheel",
            self.wheel,
            "--wheel-sha256",
            sha(self.wheel.read_bytes()),
            "--output",
            self.archive,
        ]

    def test_end_to_end(self):
        self.assertEqual(self.report["records"], 1)
        self.assertEqual(self.report["status"], "built")
        self.assertEqual(self.sha, sha((self.bundle / "manifest.json").read_bytes()))
        result = self.execute("verify", self.bundle, "--manifest-sha256", self.sha)
        self.assertEqual(result["records_replayed"], 1)
        self.assertEqual(result["status"], "reproduced")
        packed = self.execute("pack", self.bundle, *self.options)
        self.assertEqual(packed["archive_sha256"], sha(self.archive.read_bytes()))
        with ZipFile(self.archive) as contents:
            self.assertEqual(contents.read(self.wheel.name), self.wheel.read_bytes())
            self.assertEqual(
                contents.read("research_package.py"), Path(research_package.__file__).read_bytes()
            )
            self.assertEqual(contents.read("study/study.json"), self.spec.read_bytes())

    def test_mismatched_pins_never_create_archive(self):
        for i in (1, 5):
            opts = self.options.copy()
            opts[i] = "0" * 64
            failure = self.execute("pack", self.bundle, *opts, code=2)
            self.assertIn(failure["code"], ("invalid_study", "invalid_research_package"))
            self.assertFalse(self.archive.exists())

    def test_bundle_tampering_fails_before_packaging(self):
        (self.bundle / "index.html").write_text("altered", encoding="utf-8")
        self.execute("verify", self.bundle, code=2)
        self.execute("pack", self.bundle, *self.options, code=2)
        self.assertFalse(self.archive.exists())

    def test_existing_directory_preserved(self):
        self.execute("build", self.spec, "--output", self.bundle, code=2)
        self.assertEqual(self.sha, sha((self.bundle / "manifest.json").read_bytes()))
