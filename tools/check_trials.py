"""Offline repeat of the reviewed submissions shipped in the source distribution.

No paths or executable input come from a trial record. Only the archived,
digest-checked files in this trusted source tree are copied to the work area.
Use the project root as the default engine, or a trusted v1.3.0 checkout.
"""

import argparse
import hashlib
import json
import math
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "docs/evidence/v1.4"
ORDER = ("A1", "B1", "C1", "A2", "B2", "C2")
TASKS = "EPQSVG"


def check_equal(original, observed):
    for name in TASKS:
        reference = original[name]
        answer = observed[name]
        if reference["status"] != answer["status"] or reference["claims"] != answer["claims"]:
            raise ValueError(f"Changed status or conclusions at {name}.")
        before, after = reference["values"], answer["values"]
        if set(before) != set(after):
            raise ValueError(f"Changed output structure at {name}.")
        for field, number in before.items():
            value = after[field]
            if type(value) not in (float, int) or not math.isclose(
                number, value, abs_tol=1e-9, rel_tol=1e-8
            ):
                raise ValueError(f"Numerical mismatch at {name}.{field}.")


def _digest(content):
    return hashlib.sha256(content).hexdigest()


def _files(directory):
    return {
        path.name: path.read_bytes()
        for path in directory.iterdir()
        if path.is_file() and path.suffix in (".py", ".json")
    }


def prepare(trial, hashes):
    if trial not in ORDER:
        raise ValueError("Use one of the six bundled trials.")
    files = _files(STUDY / "submissions" / trial)
    if {name: _digest(body) for name, body in files.items()} != hashes:
        raise ValueError(f"Refusing to execute a modified submission in {trial}.")
    return files


def invoke(trial, files, engine):
    # Restrict the module search path. A uses only the standard library.
    env = {"PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]}
    for key in ("HOME", "LANG", "TMPDIR", "TEMP", "SystemRoot", "USERPROFILE", "LEAN_SYSROOT"):
        if key in os.environ:
            env[key] = os.environ[key]
    if trial[0] != "A":
        env["PYTHONPATH"] = str(engine.resolve())
    with tempfile.TemporaryDirectory(prefix="econspec-study-") as work:
        for name, content in files.items():
            if name == "submission.json":
                continue
            (Path(work) / name).write_bytes(content)
        start = perf_counter()
        output = subprocess.check_output(
            [sys.executable, "-P", "-B", "-S", "run.py"], cwd=work, env=env, timeout=180
        )
        elapsed = perf_counter() - start
        check_equal(json.loads(files["submission.json"]), json.loads(output))
        return round(elapsed, 6)


def repeat(engine, entries, count):
    batches = {k: prepare(k, entries[k]["sha256"]) for k in ORDER}
    elapsed = {k: [] for k in ORDER}
    for n in range(count):
        # Rotate the starting method on successive passes.
        offset = n % 3
        for code in (*ORDER[offset:], *ORDER[:offset]):
            elapsed[code].append(invoke(code, batches[code], engine))
            print(f"{code} passed ({n + 1}/{count})", file=sys.stderr, flush=True)
    return {
        "environment": {
            "python": platform.python_version(),
            "system": platform.system(),
            "machine": platform.machine(),
            "lean": subprocess.check_output(
                [
                    str(Path(sys.executable).parent / "lean")
                    if (Path(sys.executable).parent / "lean").exists()
                    else "lean",
                    "--version",
                ],
                text=True,
            ).strip(),
        },
        "observations": {
            k: {"seconds": times, "median": statistics.median(times)}
            for k, times in elapsed.items()
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--engine", type=Path, default=ROOT, help="Trusted local source tree to import."
    )
    parser.add_argument("--three", action="store_true", help="Time three rotated passes.")
    args = parser.parse_args()
    if not (args.engine / "econspec" / "__init__.py").is_file():
        parser.error("Select an EconSpec checkout.")
    if not (Path(sys.executable).parent / "lean").exists() and not shutil.which("lean"):
        parser.error("Install Lean 4.24.0 to reproduce arm C.")
    inputs = json.loads((ROOT / "econspec" / "trial_data.json").read_bytes())
    result = repeat(args.engine, inputs["runs"], 3 if args.three else 1)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
