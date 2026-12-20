"""Descriptive checks on the locked study. Never regrade or drop a session."""

import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from . import trial_review as review
    from . import trial_tables as tables
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_review as review
    import trial_tables as tables

design = tables.study
RESPONSES = (*design.EXPECTED.values(), "abstain")
STAGES = (
    "unavailable",
    "unexpected_action",
    "semantics",
    "procedure",
    "values",
    "replay",
    "independent_check",
    "theorem",
    "passed",
)


def _first(row, receipt):
    """Assign one display category using an explicit ordering, not causal attribution."""
    if receipt["receipt_status"] != "submitted":
        return "unavailable"
    if row["status"] != design.EXPECTED[row["stratum"]]:
        return "unexpected_action"
    if row["omitted"] or row["wrong_model"] or row["unfounded"]:
        return "semantics"
    if not row["compliant"] or row["edits"]:
        return "procedure"
    if row["stratum"] == "complete":
        if row["mismatches"]:
            return "values"
        if not row["reproduced"]:
            return "replay"
        if row["arm"] == "C":
            if not row["independent"]:
                return "independent_check"
            if row["eligible"] and not row["proved"]:
                return "theorem"
    return "passed"


def _pairs(kind, system, rows, inbox, estimates):
    pairs = defaultdict(dict)
    for row in rows:
        pairs[row["id"], row["system"]][row["arm"]] = row

    def unavailable(r):
        return int(inbox[r["run"]]["receipt_status"] in ("timeout", "error"))

    for contrast in tables.CONTRASTS:
        left, right = contrast.split("-")
        matched = Counter((item[left]["passed"], item[right]["passed"]) for item in pairs.values())
        n = len(pairs)
        difference = matched[True, False] - matched[False, True]
        missing_left = sum(unavailable(p[left]) for p in pairs.values())
        missing_right = sum(unavailable(p[right]) for p in pairs.values())
        # Equal family sizes mean that the aggregate difference must also
        # equal the mean of the matched within-family differences.
        review.require(
            math.isclose(difference / n, estimates[contrast]["difference"], abs_tol=1e-14),
            "Discordant pair totals disagree with registered estimate",
        )
        yield {
            "stratum": kind,
            "system": system,
            "contrast": contrast,
            "pairs": n,
            "both": matched[True, True],
            "left_only": matched[True, False],
            "right_only": matched[False, True],
            "neither": matched[False, False],
            "difference": difference / n,
            "left_errors_or_timeouts": missing_left,
            "right_errors_or_timeouts": missing_right,
            "worst_case_low": (difference - missing_right) / n,
            "worst_case_high": (difference + missing_left) / n,
        }


def render(result, receipts, merged):
    """Return fixed-field data for every row, action and paired contrast."""
    tables._validate(result)
    scheduled = {r["run"] for r in result["rows"]}
    inbox = review.index(receipts, scheduled, "receipts")
    votes = review.index(merged, scheduled, "reviews")
    families = {
        kind: {
            name: i
            for i, name in enumerate(
                sorted({r["family"] for r in result["rows"] if r["stratum"] == kind}), start=1
            )
        }
        for kind in design.EXPECTED
    }
    sessions, actions, pairs = [], [], []
    for row in result["rows"]:
        run = row["run"]
        receipt = inbox[run]
        action = row["status"]
        status = receipt["receipt_status"]
        vote = votes[run]
        checks = vote["checks"]
        present = status == "submitted"
        review.require(
            re.fullmatch("H[0-9a-f]{16}", row["id"])
            and re.fullmatch("[a-f0-9]{64}", run)
            and status in review.STATUSES
            and action in (*RESPONSES, "missing")
            and (present == (action != "missing"))
            and (not present or receipt["answer"]["status"] == action)
            and len(checks) == 3
            and all(type(x) is bool for x in checks)
            and checks.count(False) == row["omitted"]
            and all(vote[k] == row[k] for k in (*design.FLAGS, "edits", "cost")),
            "Different scoring input",
        )
        stage = _first(row, receipt)
        review.require((stage == "passed") == row["passed"], "Pass criteria disagree")
        sessions.append(
            {
                "run": run,
                "id": row["id"],
                "stratum": row["stratum"],
                "family_no": families[row["stratum"]][row["family"]],
                "system": row["system"],
                "arm": row["arm"],
                "receipt": status,
                "action": action,
                "passed": int(row["passed"]),
                "first_failed_check": stage,
                **{f"check{i}": int(x) if present else None for i, x in enumerate(checks, 1)},
                "omitted": row["omitted"],
                "mismatched_values": len(row["mismatches"])
                if row["stratum"] == "complete"
                else None,
                "true_claim": row["claims"]["true"] if row["stratum"] == "complete" else None,
                "false_claim": row["claims"]["false"] if row["stratum"] == "complete" else None,
                **{key: int(row[key]) for key in (*design.FLAGS, "edits")},
                **{k: row["cost"][k] for k in design.COSTS},
            }
        )
    stages = {row["run"]: row["first_failed_check"] for row in sessions}
    for kind, system, rows, locked in tables._groups(result):
        pairs.extend(_pairs(kind, system, rows, inbox, locked["paired"]))
        for arm in design.ARMS:
            selected = [r for r in rows if r["arm"] == arm]
            outcomes = Counter(r["status"] for r in selected)
            failure = Counter(stages[r["run"]] for r in selected)
            received = Counter(inbox[r["run"]]["receipt_status"] for r in selected)
            actions.append(
                {
                    "stratum": kind,
                    "system": system,
                    "arm": arm,
                    "n": len(selected),
                    **{k: outcomes[k] for k in RESPONSES},
                    **{"receipt_" + k: received[k] for k in review.STATUSES},
                    **{"stage_" + k: failure[k] for k in STAGES},
                }
            )
    return {
        "sessions.csv": tables._csv(sessions),
        "actions.csv": tables._csv(actions),
        "discordance.csv": tables._csv(pairs),
    }
