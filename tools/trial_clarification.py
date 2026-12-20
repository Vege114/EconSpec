"""Reproduce the post-unblinding check of two interpretation notes.

Only the affected criterion can change in the sensitivity calculation. The
locked reviews, archive, technical findings and paper tables stay read-only.
"""

import argparse
import sys
import zipfile
from pathlib import Path

if __package__:
    from . import trial_release as pub
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_release as pub

ROOT = pub.ROOT
TARGET = {"c06": 1, "c14": 0}  # zero-based
ARCHIVE = "c190da2316e8b04228dcfa58004b33f9fa129d5dd151d7ef48d976e2440a2959"
PINS = {
    "blind-lock.json": "3e7737ec6a5215c5050b484e9efd06e947fbb1b693bce6786b82f7994e91d22c",
    "clarification-plan.md": "73f46712159b51ad928d8503a8262715d731f8226291eaf62216b410ddc14093",
    "prechecks/arbitration/rules.md": "50d7a8af430315514c1e48e2adcc8cbef0c9383eb43c45ea24eae1324ed37090",
    "clarification/first.json": "a2c2a76e38599a78312b983ade1402e9eb425f6a2c6d42b5a715fd2856a540fb",
    "clarification/second.json": "cd1febb0e6bf11f0a16d3796cc93e539a33357d68df117ffeaf3537d6492b847",
    "clarification/third.json": "f522e2ae293a7868c7aedbc272481c0f919d0b85c1236aa4f5712da290cb1dde",
}
GUIDE = "a657e67756bdb0b4772e3cbbcddcb1d91c2cd270f04064f9f56e077c5ced9969"
BLANK = "11ef9bef10b094877c95930fd85979fbf00bd103ea5b357b7b97094018752bcb"
ADJUDICATION = "634e1d2e0c5076aedc9f909b1cd5837c5a99ae02e9616aef8bd2f97e2550f5a1"


def checked(name):
    data = pub.binary(ROOT / name)
    pub.need(pub.digest(data) == PINS[name], f"Changed source: {name}")
    return data


def instructions():
    """Recreate the exact guide without the rest of the custodian's report."""
    notes = checked("prechecks/arbitration/rules.md").decode()
    section = notes.split("## 统一解释\n\n")[1].split("\n## 执行边界")[0].strip()
    standard = pub.binary(ROOT.parent.parent / "trial-ballots.md").decode()
    raw = standard.rstrip() + "\n\n## 适用于相应题组的统一解释\n\n" + section + "\n"
    pub.need(pub.digest(raw.encode()) == GUIDE, "Different instructions")
    return raw


def projection(first, scores):
    chosen = {r["run"] for r in scores if r["family"] in TARGET}
    blank = {
        **first,
        "reviewer": "",
        "rows": [
            dict(row, checks=[None] * 3, wrong_model=None, unfounded=None, guess=None, evidence="")
            for row in sorted(first["rows"], key=lambda row: row["run"])
            if row["run"] in chosen and row["status"] != "missing"
        ],
    }
    pub.need(pub.review.digest(blank) == BLANK, "Incorrect scope or anonymous text")
    return blank


def reconcile(blank, first, second, third):
    """A third vote decides only fields where the two new readers differ."""
    report, subset = pub.review.compare(blank, first, second)
    pub.need(pub.review.digest(subset) == ADJUDICATION, "Changed third ballot")
    deciding = pub.review._review(subset, third)
    left, right = ({r["run"]: r for r in form["rows"]} for form in (first, second))
    checks = {}
    for run, row in left.items():
        checks[run] = [
            x if x == y else deciding[run]["checks"][index]
            for index, (x, y) in enumerate(zip(row["checks"], right[run]["checks"]))
        ]
    return checks, report


def effect(row, review, reference, replacement):
    """Score a copy using just one additional judgment."""
    index = TARGET[row["family"]]
    original = review["checks"][index]
    checks = list(review["checks"])
    checks[index] = replacement[index]
    assignment = {k: row[k] for k in ("run", "id", "arm", "system")}
    alternative = pub.design.score(assignment, reference, {**review, "checks": checks})
    return {
        **assignment,
        "family": row["family"],
        "criterion": index + 1,
        "old": original,
        "new": checks[index],
        "passed_original": row["passed"],
        "passed_sensitivity": alternative["passed"],
    }


def totals(complete, changes):
    """All families retain ten items and both systems, including missing submissions."""
    arms = pub.design.ARMS
    expected = {
        (item, system, arm)
        for item in {r["id"] for r in complete}
        for system in ("S1", "S2")
        for arm in arms
    }
    seen = {(r["id"], r["system"], r["arm"]) for r in complete}
    pub.need(seen == expected and len(seen) == len(complete) == 1440, "Broken pairs")
    passed = {
        arm: sum(changes.get(r["run"], r["passed"]) for r in complete if r["arm"] == arm)
        for arm in arms
    }
    net = passed["B"] - passed["A"]
    return {"passed": passed, "per_arm": 480, "net_B_A": net, "B_minus_A_pp": net * 100 / 480}


def analyze(files, details, forms):
    initial = [pub.decode(files[f"reviews/{k}.json"]) for k in ("first", "second", "third")]
    pub.check_roles(
        pub.decode(files["changes.json"])["archivist"],
        initial + list(forms),
        pub.decode(files["audits.json"]),
    )
    rows = details["results.json"]["rows"]
    blank = projection(initial[0], rows)
    checks, agreement = reconcile(blank, *forms)
    reviews = {r["run"]: r for r in details["reviewed.json"]}
    complete = [r for r in rows if r["stratum"] == "complete"]
    evidence = [
        effect(
            r,
            reviews[r["run"]],
            pub.decode(files["opening/references/" + r["id"] + ".json"]),
            checks[r["run"]],
        )
        for r in sorted(complete, key=lambda r: r["run"])
        if r["run"] in checks
    ]
    pub.need(len(evidence) == len(checks), "Wrong stratum")
    summary = {}
    for family, index in TARGET.items():
        scope = [r for r in complete if r["family"] == family]
        observed = [r for r in evidence if r["family"] == family]
        summary[family] = {
            "criterion": index + 1,
            "sessions": len(scope),
            "missing": len(scope) - len(observed),
            "reviewed": len(observed),
            "criterion_changed": sum(r["old"] != r["new"] for r in observed),
            "pass_changed": sum(r["passed_original"] != r["passed_sensitivity"] for r in observed),
        }
    baseline = totals(complete, {})
    after = totals(complete, {r["run"]: r["passed_sensitivity"] for r in evidence})
    return {
        "archive_sha256": ARCHIVE,
        "sources": PINS,
        "guide_sha256": GUIDE,
        "blank_sha256": BLANK,
        "adjudication_sha256": ADJUDICATION,
        "agreement": agreement,
        "families": summary,
        "original": baseline,
        "sensitivity": after,
        "difference_pp": (after["net_B_A"] - baseline["net_B_A"]) * 100 / 480,
        "rows": evidence,
    }


def reproduce():
    checked("clarification-plan.md")
    instructions()
    ids = pub.design.item_ids(pub.design.read(pub.design.PUBLIC))
    files = pub.unpack(ROOT / "replication.zip", ARCHIVE, pub.members(ids))
    _, details = pub.rebuild(files, pub.decode(checked("blind-lock.json")))
    forms = [
        pub.decode(checked(f"clarification/{name}.json")) for name in ("first", "second", "third")
    ]
    return analyze(files, details, forms)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--check", action="store_true", help="Compare with the published result")
    options.add_argument("--guide", action="store_true", help="Print the exact reader instructions")
    args = parser.parse_args()
    try:
        if args.guide:
            sys.stdout.buffer.write(instructions().encode())
            return
        result = reproduce()
        rendered = pub.pretty(result).encode()
        if args.check:
            pub.need(rendered == pub.binary(ROOT / "clarification/result.json"), "Result mismatch")
            print(
                pub.pretty({k: result[k] for k in ("families", "original", "sensitivity")}).strip()
            )
        else:
            sys.stdout.buffer.write(rendered)
    except (OSError, ValueError, KeyError, IndexError, TypeError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
