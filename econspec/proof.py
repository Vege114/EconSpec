"""Check transfer certificates and the bundled data-and-compute consistency theorems."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from .experiments import counterfactual
from .model import Economy, SpecError, parse_model
from .resources import bundled_dir
from .solver import compile_model

_CHECKING = Lock()
_ALLOWED_AXIOMS = {"Classical.choice", "propext", "Quot.sound"}


def _literal(q: str | Fraction) -> str:
    # Normalize every literal, including negative off-diagonal coefficients.
    # No identifier or raw string from the model enters Lean source.
    r = Fraction(q)
    return f"({r})" if r.denominator != 1 or r < 0 else str(r)


def _system(model: Economy) -> str:
    # Lean orders the non-numeraire good first. Reorder both rows and columns.
    data = compile_model(model)
    y = model.goods.index(model.numeraire)
    order = (1 - y, y)
    entries = [data["matrix"][i][j] for i in order for j in order]
    entries.extend(data["rhs"][i] for i in order)
    return "⟨" + ", ".join(map(_literal, entries)) + "⟩"


def export_lean(model: Economy, transfer: dict) -> dict:
    if len(model.agents) != 2 or len(model.goods) != 2:
        raise SpecError(
            "unsupported_proof", "model", "The Lean proof covers two households and two goods."
        )
    result = counterfactual(model, transfer)
    if transfer["good"] != model.numeraire:
        raise SpecError("unsupported_proof", "transfer.good", "Transfer the numeraire good.")
    x, y = result["two_good_identity"]["target"], model.numeraire
    a, b = transfer["to"], transfer["from"]
    by_id = {i["id"]: i for i in result["model"]["agents"]}

    def consumer(who: str) -> str:
        i = by_id[who]
        quantities = (i["shares"][x], i["endowment"][x], i["endowment"][y])
        return "⟨" + ", ".join(map(_literal, quantities)) + "⟩"

    tau = _literal(result["transfer"]["amount"])
    p = _literal(result["baseline"]["prices"][x])
    q = _literal(result["after"]["prices"][x])
    # Also bind the SDK's reported income and allocation to the Lean demand functions.
    equalities = []
    for economy, price, state in (("model", p, "baseline"), ("updated", q, "after")):
        solution = result[state]
        for field, who in (("a", a), ("b", b)):
            bundle = solution["allocations"][who]
            for fn, value in (
                ("income", solution["incomes"][who]),
                ("demandX", bundle[x]),
                ("demandY", bundle[y]),
            ):
                equalities.append(f"{economy}.{field}.{fn} {price} = {_literal(value)}")
    conjunction = " ∧\n    ".join(equalities)
    source = f"""import EconSpec
open EconSpec

def model : Economy := ⟨{consumer(a)}, {consumer(b)}⟩
def updated := model.transfer {tau}

theorem checked : model.Certificate {tau} {p} {q} := by
  exact certify model {tau} {p} {q} (by decide +kernel) (by decide +kernel)
    (by decide +kernel) (by decide +kernel)

theorem coefficients :
    model.compile = {_system(model)} ∧
    updated.compile = {_system(parse_model(result["model_after"]))} := by
  decide +kernel

theorem quantities :
    {conjunction} := by
  decide +kernel

#print axioms checked
#print axioms coefficients
#print axioms quantities
"""
    return {
        "status": "unchecked",
        "binding": {"a": a, "b": b, "x": x, "y": y},
        "toolchain": (bundled_dir("formal") / "lean-toolchain").read_text().strip(),
        "source": source,
    }


def _audit(output: str, theorem: str) -> list[str]:
    match = re.search(rf"'{re.escape(theorem)}' depends on axioms: \[([^\]]*)\]", output)
    if match:
        axioms = sorted(x.strip() for x in match[1].split(",") if x.strip())
    elif f"'{theorem}' does not depend on any axioms" in output:
        axioms = []
    else:
        raise SpecError("lean_audit", theorem, "Missing axiom report.")
    if not set(axioms) <= _ALLOWED_AXIOMS:
        raise SpecError("lean_audit", theorem, f"Unexpected axioms: {axioms}")
    return axioms


def lean_executable() -> str | None:
    """Use a sibling executable when the package runs in an isolated environment."""
    if sys.prefix != sys.base_prefix:
        sibling = shutil.which(str(Path(sys.executable).with_name("lean")))
        if sibling:
            return sibling
    return shutil.which("lean")


def check_lean(model: Economy, transfer: dict, *, executable: str | None = None) -> dict:
    """Run only trusted library code and a freshly generated numerical certificate."""
    proof = export_lean(model, transfer)
    return _check(proof, executable)


def check_paper_lean(*, executable: str | None = None) -> dict:
    """Check only fixed, bundled theorems, never user-supplied Lean code."""
    formal = bundled_dir("formal")
    proof = {
        "source": (formal / "DataCompute.lean").read_text(encoding="utf-8"),
        "toolchain": (formal / "lean-toolchain").read_text().strip(),
        "binding": {
            "tables": ["2", "3"],
            "equations": [14, 15, 16, 17, 18, 20],
            "scope": "Gamma, interior allocation order at phi=0, and two rounding checks",
        },
    }
    return _check(proof, executable, paper=True)


_FISCAL_THEOREMS = (
    "settlement",
    "ownership",
    "budget_identity",
    "balanced_budget",
    "zero_accounts",
    "zero_focs",
    "aggregate_to_focs",
    "sharing_direction",
    "downward_crossing",
    "welfare_identity",
    "welfare_direction",
    "table_sharing",
    "table_welfare",
)


def fiscal_proof(*, check: bool) -> dict:
    formal = bundled_dir("formal")
    data = {
        "status": "unchecked",
        "source": (formal / "Fiscal.lean").read_text(encoding="utf-8"),
        "toolchain": (formal / "lean-toolchain").read_text().strip(),
        "binding": {
            "theorems": ["EconSpec.Fiscal." + name for name in _FISCAL_THEOREMS],
            "tau": "rate",
            "q": "1-rate",
            "s": "L_s",
            "j": "chi_c*K_c2",
            "u": "chi_c*K_c1",
            "r": "delta_N/(N+delta_N)",
            "v": "w/c",
            "assumptions": [
                "Account.Flows",
                "Interior",
                "Response",
                "WelfareSlope",
                "TableEntry for table results only",
            ],
            "scope": "Fiscal identities and conditional local algebra. Table results require Table 1 and rate zero. Does not certify finite changes or numerical roots.",
        },
    }
    if check:
        data.update(_check(data, None, paper=True))
    return data


def _check(proof: dict, executable: str | None, *, paper: bool = False) -> dict:
    lean = shutil.which(executable) if executable is not None else lean_executable()
    if not lean:
        hint = "put lean on PATH" if paper else "set --lean-bin"
        raise SpecError("missing_lean", "lean", f"Install {proof['toolchain']} or {hint}.")
    if not _CHECKING.acquire(blocking=False):
        raise SpecError("lean_busy", "lean", "Another verification is running. Retry shortly.")
    try:
        return _compile_and_audit(lean, proof, paper=paper)
    finally:
        _CHECKING.release()


def _compile_and_audit(lean: str, proof: dict, *, paper: bool = False) -> dict:
    # Elan uses the name of the launcher, so do not resolve its symlink.
    lean = str(Path(lean).absolute())
    formal = bundled_dir("formal")
    with TemporaryDirectory(prefix="econspec-proof-") as tmp:
        instance = Path(tmp, "Instance.lean")
        instance.write_text(proof["source"], encoding="utf-8")

        def run(*args: str) -> str:
            try:
                proc = subprocess.run(
                    [lean, *args],
                    cwd=formal,
                    env={**os.environ, "LEAN_PATH": tmp},
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    check=False,
                    text=True,
                    timeout=90,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise SpecError("lean_failed", "lean", str(exc)) from exc
            output = (proc.stdout + proc.stderr).strip()
            if proc.returncode or "declaration uses 'sorry'" in output:
                raise SpecError("lean_failed", "lean", output[-3000:] or "Lean did not finish.")
            return output

        version = run("--version")
        if "library" in proof:
            # These identifiers and library filenames are fixed by the package.
            library = proof["library"]
            audits = {
                "Production": [
                    "EconSpec.Production." + suffix
                    for suffix in (
                        "firm_optimal_iff",
                        "household_optimal_iff",
                        "firm_equations_iff",
                        "active_iff_equilibrium",
                        "compiled_iff_equilibrium",
                        "equilibrium_exists_iff",
                        "certify",
                    )
                ],
                "EconSpec": ["EconSpec.certify"],
                "DataCompute": ["EconSpec.DataCompute.zero_privacy"],
            }[library]
            expected = proof["toolchain"].split(":v")[-1]
            if not re.search(r"version " + re.escape(expected) + r"[, )]", version):
                raise SpecError(
                    "lean_version", "lean", f"Expected Lean {expected}, found {version}."
                )
            base = run("-o", str(Path(tmp, library + ".olean")), library + ".lean")
            check = run(str(instance))
            axioms = {name: _audit(base, name) for name in audits}
            for name in (
                ["checked"]
                if library == "DataCompute"
                else ["checked", "coefficients", "quantities"]
            ):
                axioms[name] = _audit(check, name)
        elif paper and "theorems" in proof["binding"]:
            expected = proof["toolchain"].split(":v")[-1]
            if not re.search(r"version " + re.escape(expected) + r"[, )]", version):
                raise SpecError(
                    "lean_version", "lean", f"Expected Lean {expected}, found {version}."
                )
            check = run(str(instance))
            axioms = {name: _audit(check, name) for name in proof["binding"]["theorems"]}
        elif paper:
            check = run(str(instance))
            axioms = {
                name: _audit(check, name)
                for name in (
                    "EconSpec.DataCompute.gamma_gap",
                    "EconSpec.DataCompute.zero_privacy",
                    "EconSpec.DataCompute.planner_incompatible",
                    "EconSpec.DataCompute.mixed_incompatible",
                )
            }
        else:
            base = run("-o", str(Path(tmp, "EconSpec.olean")), "EconSpec.lean")
            check = run(str(instance))
            axioms = {
                "EconSpec.certify": _audit(base, "EconSpec.certify"),
                "checked": _audit(check, "checked"),
                "coefficients": _audit(check, "coefficients"),
                "quantities": _audit(check, "quantities"),
            }
    return {
        "status": "checked",
        "binding": proof["binding"],
        "lean": version,
        "axioms": axioms,
        "source": proof["source"],
    }
