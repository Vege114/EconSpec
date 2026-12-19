"""Score the fixed, paired study without ever executing text sent by a client."""

import json
import math
from decimal import Decimal
from pathlib import Path
from statistics import median

from .controls.holdout import answers, paper_comparison
from .model import SpecError

ABSOLUTE = 1e-9
RELATIVE = 1e-8
ARMS = ("A", "B", "C")
TASKS = ("E", "P", "Q", "S", "V", "G")
SOURCE = Path(__file__).with_name("trial_data.json")


def _data():
    return json.loads(SOURCE.read_bytes())


def brief():
    record = _data()
    return {
        "questions": record["questions"],
        "brief_sha256": record["freeze"]["sha256"]["public/questions.md"],
    }


def _equal(number, expected):
    if type(number) not in (float, Decimal, int):
        return False
    try:
        return math.isclose(number, expected, abs_tol=ABSOLUTE, rel_tol=RELATIVE)
    except (OverflowError, ValueError):
        return False


def _task(key, candidate, gold, reviewed, repeated):
    values = candidate.get("values")
    if not isinstance(values, dict):
        values = {}
    target = gold["values"]
    wrong = [k for k, v in target.items() if not _equal(values.get(k), v)]
    claims = candidate.get("claims")
    if not isinstance(claims, list):
        claims = []
    selected = [v if isinstance(v, bool) else None for v in (claims + [None, None])[:2]]
    votes = gold["claims"]
    complete = candidate.get("status") == "solved" and not wrong
    omitted = sum(not item["present"] for item in reviewed) if reviewed is not None else None
    return {
        "task": key,
        "certificate_eligible": key in ("E", "P"),
        "status": "solved" if candidate.get("status") == "solved" else "unresolved",
        "matched": len(target) - len(wrong),
        "required": len(target),
        "mismatches": wrong,
        "assumptions_omitted": omitted,
        "reproduced": repeated,
        "numeric_pass": complete,
        "first_submission_pass": (complete and omitted == 0 and repeated)
        if reviewed is not None
        else None,
        "selected": selected,
        "expected": votes,
        "false_accepted": selected[votes.index(False)] is True,
        "true_accepted": selected[votes.index(True)] is True,
        "abstentions": selected.count(None),
        "pair_correct": selected == votes,
    }


def _counts(rows):
    """Return counts with denominators. A missing submission is not a correct rejection."""
    n = len(rows)
    audited = all(row["assumptions_omitted"] is not None for row in rows)

    def count(key):
        return sum(row[key] for row in rows)

    return {
        "tasks": n,
        "first_pass": count("first_submission_pass") if audited else None,
        "numeric_pass": count("numeric_pass"),
        "matched_values": count("matched"),
        "required_values": count("required"),
        "omitted": count("assumptions_omitted") if audited else None,
        "assumptions": 3 * n,
        "false_accepted": count("false_accepted"),
        "false_claims": n,
        "true_accepted": count("true_accepted"),
        "true_claims": n,
        "abstentions": count("abstentions"),
        "claim_pairs_correct": count("pair_correct"),
    }


def score(submission, *, reviews=None, reproduced=None):
    if not isinstance(submission, dict):
        raise SpecError("expected_object", "submission", "Supply answers indexed by problem id.")
    rows = []
    for key, gold in answers().items():
        case = submission.get(key)
        rows.append(
            _task(
                key,
                case if isinstance(case, dict) else {},
                gold,
                reviews[key] if reviews is not None else None,
                reproduced,
            )
        )
    return {
        "scope": "numeric_and_claims_only" if reviews is None else "paired_study",
        "totals": _counts(rows),
        "cases": rows,
    }


def _controls(keys):
    """A synthetic sensitivity check. Deliberate mutations are never study observations."""
    from copy import deepcopy

    valid = {
        key: {"status": "solved", "values": d["values"], "claims": d["claims"]}
        for key, d in keys.items()
    }
    changed, bad_claim = deepcopy(valid), deepcopy(valid)
    for key, case in changed.items():
        field = next(iter(case["values"]))
        case["values"][field] += 1
        bad_claim[key]["claims"] = [True, True]
    missing = score({})["totals"]
    return {
        "source": "synthetic",
        "all_correct": score(valid)["totals"]["numeric_pass"],
        "numeric_mutations_detected": len(keys) - score(changed)["totals"]["numeric_pass"],
        "false_acceptances_detected": score(bad_claim)["totals"]["false_accepted"],
        "omitted_answers_as_abstentions": missing["abstentions"],
        "omitted_answers_as_pass": missing["numeric_pass"],
    }


def run():
    """Recalculate all judgments from reviewed submissions and an independent key."""
    data = _data()
    cases = []
    arms = {}
    runs = {}
    for arm in ARMS:
        materials = []
        for repeat in (1, 2):
            code = arm + str(repeat)
            entry = data["runs"][code]
            report = score(
                entry["submission"], reviews=entry["reviews"], reproduced=entry["reproduced"]
            )
            group = [{"run": code, **r} for r in report["cases"]]
            cases.extend(group)
            materials.append(entry["cost"])
            runs[code] = {
                "totals": report["totals"],
                "reviewer_edits": entry["reviewer_edits"],
                "cost": entry["cost"],
                "files": entry["sha256"],
            }
        rows = [row for row in cases if row["run"].startswith(arm)]
        arms[arm] = {
            **_counts(rows),
            "reviewer_edits": sum(runs[arm + i]["reviewer_edits"] for i in ("1", "2")),
            "median_replay_seconds": median(t for run in materials for t in run["seconds"]),
            "program_bytes": sum(run["program_bytes"] for run in materials),
            "input_bytes": sum(run["input_bytes"] for run in materials),
            "certificate_bytes": sum(run["certificate_bytes"] for run in materials),
            "by_task": {k: _counts([r for r in rows if r["task"] == k]) for k in TASKS},
            "eligible": _counts([r for r in rows if r["certificate_eligible"]]),
            "other": _counts([r for r in rows if not r["certificate_eligible"]]),
        }
    published = paper_comparison()
    key = answers()
    return {
        "study": "paired_economic_modeling_1",
        "title": "Can Formal Economic Specifications Improve the Reliability of AI-Assisted Economic Modeling?",
        "freeze": data["freeze"],
        "environment": data["environment"],
        "tolerance": {"absolute": ABSOLUTE, "relative": RELATIVE},
        "scope": "Rescores six archived first submissions. Timings and semantic reviews are historical observations. This is a descriptive pilot with six shared problems.",
        "totals": _counts(cases),
        "arms": arms,
        "runs": runs,
        "cases": cases,
        "reference": key,
        "published": {
            "paper": "Miller and Pazgal (2002), Table 1, Cournot and collusive columns",
            "cells": published,
            "matched": sum(row["within_rounding"] for row in published),
        },
        "controls": _controls(key),
    }
