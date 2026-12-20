#!/usr/bin/env python3
"""Cross-check an independent run against the registered release. Read-only."""
import argparse
import csv
import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

GROUP = ("stratum", "system", "arm")
PAIR = ("stratum", "system", "contrast")
ACTIONS = dict(complete="solved", incomplete="clarify", unsupported="unsupported")
STAGES = {"receipt": "unavailable", "status": "unexpected_action", "compliance": "procedure",
          "": "passed"}
SIGNS = ("B-A", "C-B", "C-A")
COHORTS = ("pooled", "S1", "S2")
NS = "{http://www.w3.org/2000/svg}"


def check(ok, why):
    if not ok:
        raise ValueError(why)


def digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()


def rows(folder, name):
    with (folder / (name + ".csv")).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def obj(folder, name):
    return json.loads((folder / (name + ".json")).read_bytes())


def index(data, fields):
    result = {tuple(r[k] for k in fields): r for r in data}
    check(len(result) == len(data), "duplicate key")
    return result


class Crosscheck:
    def __init__(self, own, official):
        self.own, self.official = own, official
        self.stats = {}

    def table(self, name, fields, data, expected_n):
        left = index(data, fields)
        right = index(rows(self.official, name), fields)
        check(left.keys() == right.keys() and len(left) == expected_n, name + " keys")
        inspected, diffs = 0, defaultdict(float)
        for key in right:
            for k, actual in right[key].items():
                inspected += 1
                value = left[key][k]
                expected = "" if value is None else str(value)
                if expected == actual:
                    continue
                check(k not in fields and expected and actual, (name, key, k))
                error = abs(float(expected) - float(actual))
                tol = (1e-12 if k in ("ci95_low", "ci95_high") else 5e-16
                       if k in ("difference", "original_difference", "loo_min", "loo_max") else 0.0)
                check(error <= tol, (name, key, k, error))
                if error:
                    diffs[k] = max(error, diffs[k])
        self.stats[name] = dict(rows=len(right), cells=inspected, max_absolute_difference=dict(diffs))

    def run(self):
        own, official = self.own, self.official
        info = obj(own, "summary")
        sessions = rows(own, "sessions")
        groups = defaultdict(list)
        for r in sessions:
            k, s, a = (r[f] for f in GROUP)
            groups[k, s, a].append(r)
            groups[k, "pooled", a].append(r)
            r["family_no"] = int(r["family"][1:])
            stage = r["first_failed_check"]
            r["first_failed_check"] = STAGES.get(stage, stage)
        self.table("sessions", ("run",), sessions, 2160)
        all_rows = obj(official, "results")["rows"]
        reviewed = obj(official, "reviewed")
        check(len(all_rows) == len(reviewed) == len(sessions), "JSON rows")
        check(digest({r["run"]: sorted(r["mismatches"]) for r in all_rows})
              == info["mismatch_sha256"], "individual field names")
        check(digest({r["run"]: r["answer"] for r in reviewed}) == info["answers_sha256"],
              "reviewed answers")
        replay = obj(official, "replay")
        check(replay == dict(attempts=info["attempts"], runs=len(sessions),
                            statuses=info["replay_statuses"]), "replay totals")
        meter = obj(official, "meter")["overall"]
        check(meter["requests"] == info["requests"] and
              meter["unknown_requests"] == info["missing_requests"] and
              float(meter["metered_usd"]) == info["metered_usd"], "meter totals")

        main = rows(own, "main")
        for r in main:
            k, s, a = (r[f] for f in GROUP)
            subset = groups[k, s, a]
            n = int(r["n"])
            r.update(compliant=n-int(r["noncompliant"]), failed=n-int(r["passed"]),
                     edited_runs=sum(bool(int(p["edits"])) for p in subset),
                     status_mismatch=n-int(r[ACTIONS[k]]),
                     not_reproduced=n-int(r["reproduced"]) if k == "complete" else "",
                     mismatch_runs=r["mismatched_runs"], mismatch_fields=r["mismatched_values"],
                     stage_passed=r["passed"])
            for field, value in list(r.items()):
                if field.endswith("_observed"):
                    r[field[:-9] + "_n"] = value
                if field.startswith("first_"):
                    suffix = field[6:]
                    r["stage_" + STAGES.get(suffix, suffix)] = value
            receipts = Counter(p["receipt"] for p in subset)
            for name in ("submitted", "invalid", "error", "missing", "timeout"):
                r["receipt_" + name] = receipts[name]
        for name in ("main", "actions", "failures"):
            self.table(name, GROUP, main, 27)

        paired = rows(own, "paired")
        sensitivity = rows(own, "sensitivity")
        for r in paired + sensitivity:
            r.update(ci95_low=r["lower"], ci95_high=r["upper"], pairs=r["n_per_arm"])
        for r in paired:
            r.update(left_errors_or_timeouts=r["left_faults"], right_errors_or_timeouts=r["right_faults"],
                     worst_case_low=r["fault_min"], worst_case_high=r["fault_max"])
        for r in sensitivity:
            r.update(retained_families=r["families"], original_difference=r["original"],
                     excluded_items=len(info["excluded"]) if r["stratum"] == "complete" else 0)
        self.table("paired", PAIR, paired, 27)
        self.table("discordance", PAIR, paired, 27)
        self.table("sensitivity", PAIR, sensitivity, 27)
        family = {}
        for r in rows(own, "families"):
            key = r["stratum"], r["system"], r["rank"]
            line = family.setdefault(key, dict(stratum=key[0], system=key[1], family_index=key[2]))
            check(r["contrast"] not in line, "duplicate family difference")
            line[r["contrast"]] = r["difference"]
        self.table("families", ("stratum", "system", "family_index"), list(family.values()), 144)
        self.coverage()
        self.review(info, sessions)
        self.examples()
        self.figures(index(paired, PAIR))
        return self.stats


    def coverage(self):
        cells, expected = rows(self.own, "coverage"), []
        for s in COHORTS:
            for label, scope in (("all", "01"), ("eligible", "1"), ("ineligible", "0")):
                subset = [r for r in cells if r["system"] == s and r["eligible"] in scope]

                def total(k, arm="C"):
                    return sum(int(r[k]) for r in subset if r["arm"] == arm)

                b, c = total("passed", "B"), total("passed")
                eligible = sum(int(r["n"]) for r in subset if r["arm"] == "C" and r["eligible"] == "1")
                expected.append(dict(system=s, eligibility=label, n=total("n"), eligible=eligible,
                                     independent=total("independent"), proved=total("proved"),
                                     B_passed=b, C_passed=c, C_minus_B_rate=(c-b)/total("n")))
        self.table("coverage", ("system", "eligibility"), expected, 9)

    def review(self, info, sessions):
        receipt = Counter(info["receipts"])
        n = receipt["submitted"]
        expected = []
        for k, m in info["agreement"].items():
            changes = dict(disputed_true="", disputed_false="")
            changes.update(info["corrections"][k])
            expected.append(dict(synthetic=0, field="all_fields" if k == "all" else k,
                                 n=n, agree=m, disagree=n-m, rate=m/n, **changes))
        self.table("review-agreement", ("field",), expected, 6)
        check(not info["guesses"], "unexpected non-empty group guess")
        expected = [dict(synthetic=0, reviewer=k, n=m, A=0, B=0, C=0, null=m, valid=0,
                         hits=0, hit_rate="") for k, m in (("first", n), ("second", n),
                                                           ("third", info["adjudicated"]))]
        self.table("review-guesses", ("reviewer",), expected, 3)
        self.table("review-coverage", (), [dict(synthetic=0, scheduled=len(sessions),
                   submitted=n, missing=receipt["missing"], timeout=receipt["timeout"],
                   invalid=receipt["invalid"], error=receipt["error"],
                   excluded_from_review=len(sessions)-n, abstain=info["receipts_by_status"]["abstain"],
                   noncompliant=sum(r["compliant"] == "0" for r in sessions),
                   edited_runs=sum(r["edits"] != "0" for r in sessions))], 1)

    def examples(self):
        # Apply the case selection to the official rows separately.
        official = index(rows(self.official, "sessions"), ("id", "system", "arm"))
        candidates = defaultdict(list)
        for q, s, arm in sorted(official):
            r = official[q, s, arm]
            if r["receipt"] != "submitted":
                continue
            first, accepted = r["first_failed_check"], r["passed"] == "1"
            if r["stratum"] == "complete":
                if arm != "C" and accepted:
                    other = official[q, s, "B" if arm == "A" else "A"]
                    if other["receipt"] == "submitted" and other["passed"] == "0":
                        candidates[arm + "_only"].append(r)
                if first == "semantics" and r["mismatched_values"] == "0" and r["reproduced"] == "1":
                    candidates["values_only"].append(r)
                if accepted and r["false_claim"] == "accept":
                    candidates["wrong_claim"].append(r)
                if first == "replay":
                    candidates["replay"].append(r)
                if arm == "C" and first == "independent_check":
                    candidates["C_check"].append(r)
                if arm == "C" and first == "theorem":
                    candidates["C_proof"].append(r)
                if arm == "C" and r["eligible"] == r["proved"] == "1":
                    candidates["C_covered"].append(r)
            if r["stratum"] == "incomplete" and r["action"] != "clarify":
                candidates["need_question"].append(r)
            if r["stratum"] == "unsupported" and r["action"] != "unsupported":
                candidates["outside_scope"].append(r)
        source = rows(self.own, "examples")
        check({x["label"] for x in source} ==
              set("A_only B_only values_only wrong_claim C_check C_proof C_covered need_question "
                  "outside_scope replay".split()), "labels")
        for row in source:
            hits = candidates[row["label"]]
            check(len(hits) == int(row["count"]) and all(row[k] == (hits[0][k] if hits else "")
                  for k in ("run", "id", "arm", "system")), "case selection")
        self.stats["examples"] = dict(labels=len(source), populated=sum(bool(v) for v in candidates.values()))

    def figures(self, pairs):
        # Use only static SVGs generated by the two trusted plotters.
        for folder, ours in ((self.own, True), (self.official, False)):
            root = ET.parse(folder / "contrasts.svg").getroot()
            marks = root.findall(".//" + NS + "circle")
            check(len(marks) == 9, "figure points")
            center, scale = (755, 570) if ours else (421, 224)
            bound = 0.0000051 if ours else 0.00501
            err = []
            spans = {}
            for p in root.findall(".//" + NS + "path"):
                m = re.match(r"M([\d.]+) ([\d.]+)H([\d.]+)", p.get("d", ""))
                if m and p.get("stroke-width") in ("2", "3"):
                    a, y, b = map(float, m.groups())
                    spans[y] = (a, b)
            for i, mark in enumerate(marks):
                y, x = float(mark.get("cy")), float(mark.get("cx"))
                row = pairs["complete", COHORTS[i%3], SIGNS[i//3]]
                texts = [t.text for t in root.findall(".//" + NS + "text")
                         if float(t.get("y")) == y + (6 if ours else 5)]
                d = float(row["difference"])
                err.append(abs(x - center - scale*d))
                check(texts[0].replace("−", "-") == row["contrast"] and
                      texts[1] == ("合并" if row["system"] == "pooled" else row["system"]),
                      "plot labels")
                label = "区间未估计"
                if row["lower"]:
                    endpoints = [float(row[k]) for k in ("lower", "upper")]
                    err.extend(abs(g-center-scale*e) for g, e in zip(spans.pop(y), endpoints))
                    label = "[%.2f, %.2f]" % tuple(100*p for p in endpoints)
                else:
                    check(y not in spans, "constant family interval")
                expected = (f"{100*d:.2f}" if ours else f"{100*d:+.2f}") + " " + label
                check(" ".join(" ".join(texts[2:]).split()) == expected, "plot value labels")
            check(not spans and max(err) <= bound, "plot coordinates")
            self.stats["independent_svg" if ours else "registered_svg"] = dict(
                rows=len(marks), x_coordinates=len(err), max_pixel_error=max(err))


def revisions(initial, corrected, save):
    before, after = [index(rows(folder, "sessions"), ("run",)) for folder in (initial, corrected)]
    check(before.keys() == after.keys(), "revision keys")
    changes = []
    counts = Counter()
    for key in sorted(after):
        a, b = before[key], after[key]
        for field in a:
            if field in ("first_failed_check", "passed"):
                continue
            if field == "mismatched_values" and a["stratum"] != "complete":
                check(a[field] == "0" and b[field] == "", "non-applicable")
            else:
                check(a[field] == b[field], "an input changed: " + field)
        veto = a["wrong_model"] == "1" or a["unfounded"] == "1"
        expected = "semantics" if veto and a["first_failed_check"] not in ("receipt", "status") \
            else a["first_failed_check"]
        check(expected == b["first_failed_check"] and (not expected) == bool(int(b["passed"])),
              "unexplained first failure")
        if a["first_failed_check"] == expected:
            check(a["passed"] == b["passed"], "unexplained pass")
            continue
        changed = a["passed"] != b["passed"]
        changes.append({**{k: b[k] for k in ("run", "id", "stratum", "system", "arm",
                                             "wrong_model", "unfounded")},
                        "before": a["first_failed_check"] or "passed", "after": expected,
                        "pass_changed": int(changed)})
        if changed:
            counts[b["stratum"]] += 1
    if save:
        with save.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(changes[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(changes)
    return dict(first_stage_differences=len(changes), passed_differences=sum(counts.values()),
                by_stratum=counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("independent", type=Path)
    parser.add_argument("registered", type=Path)
    parser.add_argument("--initial", type=Path)
    parser.add_argument("--changes", type=Path, help="new CSV for stage changes from --initial")
    args = parser.parse_args()
    result = Crosscheck(args.independent, args.registered).run()
    if args.initial:
        result["revision"] = revisions(args.initial, args.independent, args.changes)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))

