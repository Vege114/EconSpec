"""Run source acceptance tests and check a wheel built from a fresh sdist."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import unittest
import venv
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def source_tests(full):
    sys.path.insert(0, str(ROOT))
    files = sorted((ROOT / "tests").rglob("*.py"))
    browsers = [p for p in files if p.name.endswith("browser.py")]
    core = [p for p in files if p.name.startswith("test_") and p not in browsers]
    if not core or (full and not browsers):
        raise SystemExit("Missing source test suite.")
    suite = unittest.TestSuite()
    for path in core + (browsers if full else []):
        name = ".".join(path.relative_to(ROOT).with_suffix("").parts)
        tests = unittest.defaultTestLoader.loadTestsFromName(name)
        if not tests.countTestCases():
            raise SystemExit(f"No tests found in {path.name}.")
        suite.addTests(tests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit("Source tests failed.")
    for test, reason in result.skipped:
        if full or not reason.startswith(("Install Lean ", "Install .[mcp] ")):
            raise SystemExit(f"Unexpected skip in {test}: {reason}")


def build(source, out, kind):
    # Invoke the configured setuptools backend with the local build dependencies.
    # Run in a copy so stale egg-info and builds cannot affect the release.
    subprocess.run(
        [
            sys.executable,
            "-c",
            f"import sys, setuptools.build_meta as backend\nbackend.build_{kind}(sys.argv[1])",
            out,
        ],
        cwd=source,
        stdout=subprocess.DEVNULL,
        check=True,
    )


def distributions(work, version):
    source, out = work / "src", work / "dist"
    source.mkdir()
    out.mkdir()
    for name in ("econspec", "examples", "formal", "docs", "tests", "tools"):
        shutil.copytree(
            ROOT / name,
            source / name,
            ignore=shutil.ignore_patterns(
                "__pycache__", "*.olean*", "*.ilean", ".lake", ".DS_Store"
            ),
        )
    for pattern in ("*.md", "pyproject.toml", "MANIFEST.in", "LICENSE*", "CITATION.cff"):
        for path in ROOT.glob(pattern):
            shutil.copy2(path, source)
    build(source, out, "sdist")
    base = f"econspec-{version}"
    sdist = out / f"{base}.tar.gz"
    unpacked = work / base
    with tarfile.open(sdist) as archive:
        archive.extractall(work, filter="data")
    for rel in (
        "tools/check_distribution.py",
        "tools/trial_reader.py",
        "tools/trial_reader.html",
        "tools/trial_clarification.py",
        "tools/trial_delivery.py",
        "tools/fresh_design.py",
        "tools/fresh_references.py",
        "tools/fresh_results.py",
        "tools/fresh_reader.py",
        "tools/fresh_reader.html",
        "tests/test_fresh_results.py",
        *(
            p.relative_to(source).as_posix()
            for p in sorted((source / "docs/evidence/fresh25").rglob("*"))
            if p.is_file() and p.suffix in {".md", ".html", ".csv", ".json", ".py"}
        ),
        "tools/methods_tex.py",
        "tests/test_trial_publication.py",
        "tests/test_release.py",
        "README.md",
        "README.en.md",
        "docs/guide.md",
        "docs/paths-preview.png",
        "docs/testing.md",
        "docs/evidence/protocol-v2/replication.zip",
        "docs/evidence/protocol-v2/blind-lock.json",
        "docs/evidence/protocol-v2/working-paper.pdf",
        "docs/evidence/protocol-v2/typeset/head.tex",
        "docs/evidence/protocol-v2/reader.html",
        "docs/evidence/protocol-v2/exhibits/sessions.csv",
        "docs/evidence/protocol-v2/prechecks/referee/custodian-replay.txt",
        "docs/evidence/protocol-v2/clarification/third.json",
        "docs/evidence/protocol-v2/diagnostics/delivery.svg",
        "docs/evidence/protocol-v2/replication/review.md",
        "docs/evidence/protocol-v2/replication/initial/initial.sha256",
        "docs/evidence/v3.0/portable.zip",
        "docs/evidence/v3.0/exploration/evidence.zip",
        "docs/evidence/v3.0/replication/SHA256SUMS",
        "docs/evidence/v3.0/attempts/all-03/events.ndjson",
    ):
        if (
            not (unpacked / rel).is_file()
            or (unpacked / rel).read_bytes() != (source / rel).read_bytes()
        ):
            raise SystemExit(f"Missing or changed in sdist: {rel}")
    build(unpacked, out, "wheel")
    (wheel,) = out.glob(f"{base}-*.whl")
    with ZipFile(wheel) as package:
        for pattern in (
            "econspec/*.json",
            "econspec/static/*",
            "examples/*.json",
            "formal/*.lean",
            "formal/lean-toolchain",
        ):
            for path in source.glob(pattern):
                rel = path.relative_to(source).as_posix()
                key = rel if rel.startswith("econspec/") else "econspec/" + rel
                if path.is_file() and package.read(key) != path.read_bytes():
                    raise SystemExit(f"Wheel resource mismatch: {key}")
    print(f"Built {sdist.name} → {wheel.name}", flush=True)
    return wheel, unpacked / "docs/evidence"


# Run with the isolated interpreter to exercise the same ZIP exporter as the web app.
EXPORT_STUDY = """
import json, sys
from econspec.research_report import study_zip
from econspec.resources import bundled_dir
plan = json.loads((bundled_dir("examples") / "innovation_study.json").read_bytes())
sys.stdout.buffer.write(study_zip({"plan": plan, "check": sys.argv[1] == "checked"}))
"""


def check_install(work, version, wheel, evidence, check_lean):
    env = work / "env"
    venv.create(env, with_pip=True)
    bindir = env / ("Scripts" if os.name == "nt" else "bin")
    python = bindir / "python"
    cli = bindir / "econspec"
    clean = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}

    def run(*args):
        return subprocess.check_output(args, cwd=work, env=clean)

    run(python, "-I", "-m", "pip", "install", "--no-cache-dir", "--no-index", "--no-deps", wheel)
    if run(cli, "--version").decode().strip() != version:
        raise SystemExit("Installed CLI version does not match pyproject.toml.")
    if "29/25" not in run(cli, "demo").decode("utf-8"):
        raise SystemExit("Installed demo did not reproduce the two-household trade.")
    model = evidence.parent.parent / "examples/knowledge_growth.json"
    if "1.7055%" not in run(cli, "paths", model).decode("utf-8"):
        raise SystemExit("Installed CLI did not reproduce the announced subsidy example.")
    example = work / "knowledge"
    run(cli, "paths", model, "--output", example)
    if json.loads(run(cli, "verify-report", example))["verified_files"] != 4:
        raise SystemExit("The quickstart report was not reproducible after installation.")
    print("Verified the quickstart demo and four-file research report")
    # Recompute the editable shuttle study with the newly installed release.
    # The separately frozen ZIP remains pinned to its original v2.6.0 engine.
    source = evidence / "v3.0/study.json"
    bundle, archive = work / "shuttle", work / "handoff.zip"
    built = json.loads(run(cli, "study", "build", source, "--output", bundle))
    pin = ("--manifest-sha256", built["manifest_sha256"])
    verified = json.loads(run(cli, "study", "verify", bundle, *pin))
    if (
        built["records"] != 20
        or built["claims"] != 10
        or built["undetermined"]
        or verified["records_replayed"] != 20
        or verified["econspec_version"] != version
    ):
        raise SystemExit("The installed CLI could not reproduce the shuttle scenarios.")
    packed = json.loads(
        run(
            cli,
            "study",
            "pack",
            bundle,
            *pin,
            "--wheel",
            wheel,
            "--wheel-sha256",
            hashlib.sha256(wheel.read_bytes()).hexdigest(),
            "--output",
            archive,
        )
    )
    if packed["archive_sha256"] != hashlib.sha256(archive.read_bytes()).hexdigest():
        raise SystemExit("Portable study checksum mismatch.")
    with ZipFile(archive) as delivery:
        if delivery.read(wheel.name) != wheel.read_bytes():
            raise SystemExit("Portable study contains a different wheel.")
    print("Built, replayed and packaged 20 shuttle scenarios with the installed CLI")
    library = json.loads(run(cli, "library"))
    for item in library["items"]:
        result = json.loads(run(cli, "library", "--id", item["id"], "--arguments"))
        if not isinstance(result, dict):
            raise SystemExit(f"Missing installed example {item['id']}")
    print(f"Loaded {library['total']} bundled examples")
    for rel in (
        "v0.3/heldout.json",
        "v0.3/heldout_change.json",
        "v0.7/benchmark.json",
        "v1.0/study.json",
        "v1.2/instrument_mix.json",
        "v1.2/households.json",
        "v1.3/economic_system.json",
        "v1.3/cournot.json",
        "v1.3/production_network.json",
        "v1.3/factor_trade.json",
        "v1.3/compute_trade.json",
        "v1.3/varieties.json",
        "v1.4/trials.json",
        "v2.1/automation.json",
        "v2.2/new_keynesian.json",
        "v2.2/pension.json",
        "v2.3/cournot.json",
        "v2.3/deviation.json",
        "v2.3/multiple.json",
        "v2.3/melitz.json",
        "v2.4/dynamic_ramsey.json",
        "v2.4/ramsey_base.json",
        "v2.4/rbc.json",
        "v2.4/rbc_high.json",
        "v2.4/fiscal_growth.json",
        "v2.4/fiscal_research.json",
        "v2.4/fiscal_issuance.json",
        "v2.4/aiyagari.json",
        "v2.4/orchard/baseline-record.json",
        "v2.4/orchard/policy-record.json",
        "v2.5/solow.json",
        "v2.5/romer.json",
        "v2.6/climate.json",
    ):
        replay = json.loads(run(cli, "replay", evidence / rel))
        if replay["status"] != "reproduced":
            raise SystemExit(f"Replay failed: {rel}")
        print(f"Replayed {rel}")

    impulse = json.loads(
        run(
            python,
            "-I",
            "-m",
            "econspec.controls.rbc",
            evidence / "v2.4/rbc.json",
            evidence / "v2.4/rbc_high.json",
        )
    )
    if not impulse["valid"] or impulse != json.loads(
        (evidence / "v2.4/rbc_impulse.json").read_text()
    ):
        raise SystemExit("Independent RBC control failed.")
    print("Rebuilt two-state impulse responses from the archived decisions")
    for rel, count in (
        ("v1.1/regions", 5),
        ("v1.1/choice", 3),
        ("v1.2/portfolio", 4),
        ("v1.2/funding", 3),
        ("v1.5/boxes", 3),
        ("v2.0/ramsey", 4),
        ("v2.0/generations", 4),
        ("v2.0/knowledge_growth", 4),
        ("v2.1/pension", 7),
        ("v2.6/estimation", 7),
    ):
        result = json.loads(run(cli, "verify-report", evidence / rel))
        if result["status"] != "reproduced" or result["verified_files"] != count:
            raise SystemExit(f"Unexpected report result for {rel}: {result}")
        if not rel.startswith("v1.1/"):
            print(f"Verified {rel}: {count} files")
            continue
        audit = json.loads(
            run(
                python, "-I", "-m", "econspec.controls.policy_audit", evidence / rel / "record.json"
            )
        )
        if audit["status"] != "matched" or audit["unsolved"]:
            raise SystemExit(f"Independent audit failed for {rel}: {audit}")
        print(f"Verified {rel}: {count} files, {audit['checked']} independent checks")

    audit = json.loads(run(cli, "verify-box", evidence / "v1.5/boxes/record.json", "--independent"))
    if not audit["valid"] or audit["checked"] != 66 or audit["skipped"] or audit["failures"]:
        raise SystemExit(f"Interval audit failed: {audit}")
    print("Checked 66 policy leaves independently")
    short = json.loads(
        run(
            python,
            "-I",
            "-m",
            "econspec.controls.growth_audit",
            model,
        )
    )
    if (
        short["calendars"] != 128
        or short["demand_error"] > 1e-10
        or short["present_value_gap"] > 1e-10
    ):
        raise SystemExit("Knowledge-market present-value control failed")
    print("Checked 128 issuance calendars against lifetime budgets")
    if check_lean:
        for rel in (
            "v1.5/mix.json",
            "v1.5/cover.json",
            "v2.0/tail.json",
            "v2.2/proof/certificate.json",
        ):
            replay = json.loads(run(cli, "replay", evidence / rel))
            if replay["status"] != "reproduced" or "current_lean" not in replay:
                raise SystemExit(f"Lean replay failed: {rel}")
            print(f"Replayed {rel} with Lean")
    expected = "checked" if check_lean else "unchecked"
    bundle = wheel.parent / f"econspec-{version}-study.zip"
    bundle.write_bytes(run(python, "-I", "-c", EXPORT_STUDY, expected))
    studies = [evidence / "v1.0", bundle] if check_lean else [bundle]
    for study in studies:
        result = json.loads(run(cli, "verify-study", study))
        summary = result["summary"]
        if (
            result["status"] != "reproduced"
            or result["proof"] != expected
            or result["verified_files"] != 15
            or summary["verified"] != 60
            or summary["joint_improvements"] != 14
        ):
            raise SystemExit(f"Unexpected study result for {study.name}: {result}")
        print(
            f"{study.name}: 15 files, 60 verified samples, 14 joint improvements, Lean {expected}"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--stdlib", action="store_true", help="Run core source tests only.")
    mode.add_argument(
        "--check-lean", action="store_true", help="Check archived and new Lean proofs."
    )
    mode.add_argument("--full", action="store_true", help="Add all source tests and require Lean.")
    parser.add_argument("--output", type=Path, help="Keep verified artifacts in a new directory.")
    args = parser.parse_args()
    if args.stdlib:
        if args.output:
            parser.error("--stdlib does not build artifacts.")
        source_tests(full=False)
        return
    if args.output and args.output.exists():
        parser.error("Choose a new output directory.")
    check_lean = args.check_lean or args.full
    if check_lean:
        # Keep a venv-local Lean visible when running the isolated, installed CLI.
        os.environ["PATH"] = str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]
        if not shutil.which("lean"):
            parser.error("Install the Lean toolchain in formal/lean-toolchain.")
    if args.full:
        source_tests(full=True)
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    with tempfile.TemporaryDirectory(prefix="econspec-check-") as tmp:
        work = Path(tmp).resolve()
        if work.is_relative_to(ROOT):
            parser.error("Choose a temporary directory outside the repository with TMPDIR.")
        wheel, evidence = distributions(work, version)
        check_install(work, version, wheel, evidence, check_lean)
        if args.output:
            args.output.mkdir(parents=True)
            for artifact in wheel.parent.iterdir():
                if check_lean or artifact.suffix != ".zip":
                    shutil.copy2(artifact, args.output)
            print(f"Saved verified artifacts in {args.output}")


if __name__ == "__main__":
    main()
