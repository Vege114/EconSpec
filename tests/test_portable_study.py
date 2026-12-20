"""Self-contained synthetic study and wheel fixtures. No private study inputs."""

import base64
import hashlib
import io
import json
import os
import stat
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile, ZipInfo

import econspec
from econspec import portable_study, research_package


def toy_study():
    return {
        "title": "合成交换实验",
        "question": "计价商品的价格是否满足指定归一式？",
        "roles": {"author": "合成示例"},
        "sources": [{"id": "toy", "citation": "自造数据", "text": "两种商品"}],
        "assumptions": [{"id": "unit", "statement": "茶为计价商品", "sources": ["toy"]}],
        "confirmations": [
            {"by": "author", "status": "confirmed", "assumptions": ["unit"], "note": "合成数据"}
        ],
        "interventions": [],
        "extra_programming": [],
        "limitations": [],
        "scenarios": [
            {
                "id": "base",
                "label": "玩具经济",
                "assumptions": ["unit"],
                "model": {
                    "kind": "exchange.cobb_douglas",
                    "goods": ["tea", "rice"],
                    "numeraire": "tea",
                    "agents": [
                        {
                            "id": "home",
                            "shares": {"tea": "3/8", "rice": "5/8"},
                            "endowment": {"tea": 7, "rice": 12},
                        }
                    ],
                },
            }
        ],
        "claims": [
            {
                "id": "price",
                "statement": "计价商品价格为一",
                "left": {"scenario": "base", "path": ["prices", "tea"]},
                "op": "eq",
                "right": {"value": 1},
                "tolerance": 0,
                "assumptions": ["unit"],
                "equations": {"base": ["matrix"]},
            }
        ],
    }


def sha(data):
    return hashlib.sha256(data).hexdigest()


def toy_wheel(path, *, version=econspec.__version__, extra=None, altered=False):
    """Minimal wheel metadata for archive validation. The packer must never import it."""
    folder = f"econspec-{econspec.__version__}.dist-info"
    payload = {
        "econspec/__init__.py": b'raise RuntimeError("Do not import this fixture")\n',
        f"{folder}/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        f"{folder}/METADATA": f"Metadata-Version: 2.1\nName: econspec\nVersion: {version}\n".encode(),
    }
    with ZipFile(path, "w") as z:
        records = []
        for name, body in payload.items():
            checksum = base64.urlsafe_b64encode(hashlib.sha256(body).digest()).decode().rstrip("=")
            records.append(f"{name},sha256={checksum},{len(body)}\n")
            z.writestr(name, body)
        records.append(f"{folder}/RECORD,,\n")
        if altered:
            records[0] = records[0].replace("sha256=", "sha256=x")
        z.writestr(f"{folder}/RECORD", "".join(records))
        if extra is not None:
            z.writestr(extra, b"extra")


class PortableStudyTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.runner = self.root / "external.py"
        self.runner.write_bytes(Path(research_package.__file__).read_bytes())
        self.wheel = self.root / f"econspec-{econspec.__version__}-py3-none-any.whl"
        toy_wheel(self.wheel)
        self.study = self.root / "bundle"
        self.input = self.root / "input.json"
        self.input.write_text(json.dumps(toy_study(), ensure_ascii=False), encoding="utf-8")
        report = research_package.build(self.input, self.study)
        self.pins = {
            "wheel_sha256": sha(self.wheel.read_bytes()),
            "runner_sha256": sha(self.runner.read_bytes()),
            "manifest_sha256": report["manifest_sha256"],
        }
        self.output = self.root / "portable.zip"

    def pack(self, **changes):
        args = dict(
            self.pins, study=self.study, wheel=self.wheel, runner=self.runner, output=self.output
        )
        return portable_study.build(**(args | changes))

    def test_repeatable_archive_and_full_study_replay(self):
        summary = self.pack()
        for path in (self.runner, self.wheel, self.study / "index.html"):
            os.utime(path, (945000000, 945000000))
        other = self.root / "repeat.zip"
        self.assertEqual(summary, self.pack(output=other))
        self.assertEqual(self.output.read_bytes(), other.read_bytes())
        self.assertEqual(sha(self.output.read_bytes()), summary["archive_sha256"])
        self.assertEqual(self.output.stat().st_size, summary["archive_bytes"])
        with ZipFile(self.output) as z:
            self.assertEqual(z.namelist(), sorted(set(z.namelist())))
            for entry in z.infolist():
                self.assertEqual(entry.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(entry.compress_type, ZIP_STORED)
                self.assertEqual(
                    entry.external_attr >> 16 & 0o777, 0o755 if entry.is_dir() else 0o644
                )
            self.assertEqual(sha(z.read("SHA256SUMS")), summary["checksums_sha256"])
            checks = {
                name: digest
                for digest, name in (
                    line.split("  ", 1)
                    for line in z.read("SHA256SUMS").decode("ascii").splitlines()
                )
            }
            expected = {e.filename for e in z.infolist() if not e.is_dir()} - {"SHA256SUMS"}
            self.assertEqual(set(checks), expected)
            for name, expected_sha in checks.items():
                self.assertEqual(expected_sha, sha(z.read(name)))
            self.assertEqual(z.read("research_package.py"), self.runner.read_bytes())
            self.assertEqual(z.read(self.wheel.name), self.wheel.read_bytes())
            readme = z.read("README.md").decode("utf-8")
            self.assertIn("--no-index --no-deps", readme)
            self.assertIn(f"./{self.wheel.name}", readme)
            self.assertIn(self.pins["manifest_sha256"], readme)
            self.assertNotIn(str(self.root), readme)
            z.extractall(self.root / "copy")
        checked = research_package.verify(
            self.root / "copy" / "study", manifest_sha256=self.pins["manifest_sha256"]
        )
        self.assertEqual(checked["records_replayed"], 1)

    def test_failed_scenarios_keep_empty_records_directory(self):
        toy = toy_study()
        toy["scenarios"][0]["model"] = {"kind": "synthetic.invalid"}
        self.input.write_text(json.dumps(toy), encoding="utf-8")
        other = self.root / "failed"
        report = research_package.build(self.input, other)
        self.assertEqual(report["records"], 0)
        self.pack(study=other, manifest_sha256=report["manifest_sha256"])
        with ZipFile(self.output) as z:
            self.assertIn("study/records/", z.namelist())
            z.extractall(self.root / "copy")
        self.assertEqual(
            research_package.verify(self.root / "copy" / "study")["records_replayed"], 0
        )

    def test_pins_runner_binding_and_mutation(self):
        for key in self.pins:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "SHA-256"):
                self.pack(**{key: "0" * 64})
        self.runner.write_bytes(b"raise RuntimeError('do not run')")
        with self.assertRaisesRegex(ValueError, "different runner"):
            self.pack(runner_sha256=sha(self.runner.read_bytes()))
        self.runner.write_bytes(Path(research_package.__file__).read_bytes())
        (self.study / "models" / "base.json").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "size or digest"):
            self.pack()
        self.assertFalse(self.output.exists())

    def test_duplicate_or_escaping_manifest_and_extra_files(self):
        path = self.study / "manifest.json"
        original = path.read_bytes()
        header = json.loads(original)
        header["files"]["../external.py"] = {"bytes": 0, "sha256": "0" * 64}
        for bad in (b'{"files":{},' + original[1:], json.dumps(header).encode()):
            path.write_bytes(bad)
            with self.assertRaises(ValueError):
                self.pack(manifest_sha256=sha(bad))
        path.write_bytes(original)
        (self.study / "index.py").write_bytes(b"unexpected")
        with self.assertRaisesRegex(ValueError, "layout"):
            self.pack()
        self.assertFalse(self.output.exists())

    def test_reformatted_manifest_would_fail_runner_even_if_repinned(self):
        path = self.study / "manifest.json"
        changed = json.dumps(json.loads(path.read_bytes()), sort_keys=True).encode()
        path.write_bytes(changed)
        with self.assertRaisesRegex(ValueError, "builder format"):
            self.pack(manifest_sha256=sha(changed))
        self.assertFalse(self.output.exists())

    def test_host_path_and_link_rejection(self):
        proxy = self.root / "proxy"
        proxy.symlink_to(self.study, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.pack(study=proxy)
        with self.assertRaises(ValueError):
            self.pack(output=proxy / "archive.zip")
        with self.assertRaises(ValueError):
            self.pack(study=self.study / ".." / "bundle")
        with self.assertRaises(ValueError):
            self.pack(output=self.study / "models" / "archive.zip")
        proxy = self.root / "linked.py"
        proxy.symlink_to(self.runner)
        with self.assertRaises(ValueError):
            self.pack(runner=proxy)
        case = self.study / "models" / "base.json"
        case.rename(self.root / "outside.json")
        case.symlink_to(self.root / "outside.json")
        with self.assertRaises(ValueError):
            self.pack()
        self.assertFalse(self.output.exists())

    def test_hardlinks_and_existing_output(self):
        self.output.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            self.pack()
        self.assertEqual(self.output.read_bytes(), b"keep")
        os.link(self.wheel, self.root / "alias")
        with self.assertRaises(ValueError):
            self.pack(output=self.root / "different.zip")

    def test_reject_unsafe_inner_wheel_even_with_new_pin(self):
        symlink = ZipInfo("econspec/linked")
        symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
        for name in (
            "../escape",
            "/absolute",
            "econspec/../escape",
            "econspec/sub\\file",
            "econspec/CON.py",
            "econspec/__INIT__.py",
            "econspec/__init__.py/sub",
            symlink,
        ):
            toy_wheel(self.wheel, extra=name)
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.pack(wheel_sha256=sha(self.wheel.read_bytes()))
        with self.assertWarnsRegex(UserWarning, "Duplicate name"):
            toy_wheel(self.wheel, extra="econspec/__init__.py")
        with self.assertRaisesRegex(ValueError, "Duplicate wheel"):
            self.pack(wheel_sha256=sha(self.wheel.read_bytes()))
        self.assertFalse(self.output.exists())

    def test_reject_wrong_wheel_metadata_or_record(self):
        for kwargs in ({"version": "0.0.0"}, {"altered": True}):
            toy_wheel(self.wheel, **kwargs)
            with self.subTest(case=kwargs), self.assertRaises(ValueError):
                self.pack(wheel_sha256=sha(self.wheel.read_bytes()))
        self.assertFalse(self.output.exists())

    def test_cli_flags_and_failure_exit(self):
        args = [
            "--study",
            str(self.study),
            "--runner",
            str(self.runner),
            "--wheel",
            str(self.wheel),
            "--output",
            str(self.output),
        ]
        for key, value in self.pins.items():
            args.extend(["--" + key.replace("_", "-"), value])
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(portable_study.main(args), 0)
            self.assertEqual(portable_study.main(args), 2)
        self.assertEqual(json.loads(stdout.getvalue())["status"], "packed")
        self.assertEqual(json.loads(stderr.getvalue())["status"], "failed")
