"""Reproduce the two sealed solutions per item. Never import participant programs."""

import argparse
import runpy
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import fresh_design as design
from tools import fresh_results as scores
from tools.trial_transport import digest

ROOT = design.ROOT
need = design.need


def verify_sources(folder=ROOT, *, check_tools=False):
    reg = design.read("registration", folder)
    need(design.digest(reg) == scores.PIN, "Registration changed")
    files = {
        "plan_sha256": folder / "plan.md",
        "technical_guide_sha256": folder / "technical-guide.md",
        "review_sha256": folder.parents[1] / "trial-ballots.md",
    }
    for key, path in files.items():
        need(digest(path.read_bytes()) == reg[key], "Changed protocol document")
    if check_tools:
        for name, stamp in reg["software"].items():
            need(
                digest((folder.parents[2] / "tools" / name).read_bytes()) == stamp,
                "Research tool differs from the registered version: " + name,
            )
    code = (folder / "launcher.md").read_text(encoding="utf-8").split("```python\n")
    need(len(code) == 2 and code[1].endswith("```\n"), "Missing launcher listing")
    need(digest(code[1][:-4].encode()) == reg["launcher_sha256"], "Changed archived listing")
    sources = {}
    for category in ("authors", "replication"):
        for topic in design.TOPICS:
            name = f"{category}/{topic}.py"
            path = folder / name
            need(
                not path.is_symlink() and digest(path.read_bytes()) == reg["sources"][name],
                "Changed solution " + name,
            )
            sources[category, topic] = path
    return sources


def check(folder=ROOT, *, check_tools=False):
    frozen = design.build(folder)
    sources = verify_sources(folder, check_tools=check_tools)
    programs = {
        group: {t: runpy.run_path(str(sources[group, t]))["build"]() for t in design.TOPICS}
        for group in ("authors", "replication")
    }
    plan = design.make_plan(
        programs["authors"], programs["replication"], design.read("seed", folder)
    )
    for k in ("questions", "schedule"):
        need(plan[k] == frozen[k], "Wrong " + k)
    for uid, answer in plan["key"].items():
        other = frozen["key"][uid]
        # A platform's math library can round a logarithm differently.
        design.compare(
            plan["questions"][uid]["fields"],
            {"values": answer["values"], "truth": answer["claims"]},
            {"values": other["values"], "truth": other["claims"]},
        )
        need({**answer, "values": other["values"]} == other, "Changed criteria or derivation")
    return len(plan["key"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--check-tools",
        action="store_true",
        help="Also require the study-time tools, as shipped in v3.3.3.",
    )
    n = check(check_tools=cli.parse_args().check_tools)
    print(n, "questions,", n * 8, "numbers and", n * 2, "judgments matched independently")
