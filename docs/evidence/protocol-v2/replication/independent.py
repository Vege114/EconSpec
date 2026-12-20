#!/usr/bin/env python3
"""Offline recalculation for the locked second study. Standard library only.

Read the registered inputs as bytes and JSON. Never execute, import, extract,
render or interpolate code or instructions from submissions or ZIP members.
This independent implementation is deliberately specific to this one snapshot.
"""
import argparse
import csv
import hashlib
import io
import itertools
import json
import math
import re
import statistics
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

BUNDLE = "c190da2316e8b04228dcfa58004b33f9fa129d5dd151d7ef48d976e2440a2959"
LOCK = "3e7737ec6a5215c5050b484e9efd06e947fbb1b693bce6786b82f7994e91d22c"
RULING = "6907756c8e42e452863e9f61193c8132cc4fb6674aefa6ec41e4fcf3a77d8f7f"
BRIEFS = "120a43bd61b58aad199e9876e863465bc5bc39c199ca71e1fdc5cc5966492d55"
SYSTEMS = ("S1", "S2")
ARMS = "ABC"
CONTRASTS = ("BA", "CB", "CA")
ACTIONS = dict(complete="solved", incomplete="clarify", unsupported="unsupported")
DESIGN = dict(complete=(24, 10), incomplete=(12, 5), unsupported=(12, 5))
NOTES = ("assumptions", "questions", "limitations")
SUMMARY = set("agents constraints ownership equations information conclusion".split())
AUX = ("program", "replay_instructions", "independent_method", "lean_scope")
FIELDS = {"id", "status", "values", "claims", "summary", *NOTES, *AUX}
COSTS = ("input_tokens", "output_tokens", "usd", "review_seconds", "replay_seconds", "lean_seconds")
LABELS = ("A_only", "B_only", "values_only", "wrong_claim", "C_check", "C_proof",
          "C_covered", "need_question", "outside_scope", "replay")
JUDGMENTS = ("check1", "check2", "check3", "wrong_model", "unfounded")


def require(ok, what):
    if not ok:
        raise ValueError(what)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def compact(v, *, sort=True):
    return json.dumps(v, ensure_ascii=False, sort_keys=sort, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(v):
    return sha(compact(v))


def unique(pairs):
    pairs = list(pairs)
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate key")
    return result


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def number(s):
    x = float(s)
    require(finite(x), "non-finite number")
    return x


def decode(data):
    return json.loads(data, object_pairs_hook=unique, parse_float=number, parse_constant=number)


def inputs(base):
    def checked(path, h):
        data = (base / path).read_bytes()
        require(sha(data) == h, "file digest: " + path)
        return data

    lock = decode(checked("blind-lock.json", LOCK))
    reg = decode(checked("registration.json", lock["registration_sha256"]))
    commit = decode(checked("commitments.json", reg["preregistration_sha256"]))
    ruling = checked("prechecks/arbitration.md", RULING)
    disputed = set(re.findall(r"\bH[0-9a-f]{16}\b", ruling.decode("utf-8")))
    require(reg["sessions"] == 2160 and len(disputed) == 5, "design")
    data = checked("replication.zip", BUNDLE)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        require(len(z.infolist()) == len(set(z.namelist())) == 737, "ZIP directory")
        require(sum(x.file_size for x in z.infolist()) < 36_000_000, "ZIP size")
        files = {name: z.read(name) for name in z.namelist()}
    for name, h in {**lock["files"], "eligible.json": reg["eligibility"]["eligible.json"],
                    "theorem-review.json": reg["eligibility"]["review.json"],
                    "seed.bin": reg["schedule"]["seed_sha256"]}.items():
        require(sha(files[name]) == h, "member digest: " + name)
    require(sorted(disputed) == decode(files["disputed-ids.json"]), "pre-dispatch exclusion list")

    salts = decode(files["opening/salts.json"])
    expected = dict(commit["artifacts"])
    for entry in commit["items"]:
        for stem in ("question", "reference"):
            expected[f"{stem}s/{entry['id']}.json"] = entry[stem]
    require(salts.keys() == expected.keys() and len(set(salts.values())) == 723, "salt inventory")
    for name, h in expected.items():
        prefix = b"econspec.holdout.commitments.v2\0" + name.encode("ascii") + b"\0"
        salt = bytes.fromhex(salts[name])
        require(len(salt) == 32 and sha(prefix + salt + files["opening/" + name]) == h,
                "salted commitment")

    references, briefs = {}, {}
    for entry in commit["items"]:
        q = entry["id"]
        prompt, ref = (decode(files[f"opening/{stem}/{q}.json"]) for stem in ("questions", "references"))
        require(re.fullmatch(r"H[0-9a-f]{16}", q) and q == ref["id"] == prompt["id"], "item ID")
        layer, family = ref["stratum"], ref["family"]
        require(re.fullmatch(layer[0] + r"[0-9]{2}", family) and ref["status"] == ACTIONS[layer],
                "family or required status")
        require(len(ref["assumptions"]) == 3 and len(prompt["claims"]) == 2, "rubric")
        if layer == "complete":
            require(sorted(ref["values"]) == sorted(prompt["fields"]) and
                    all(map(finite, ref["values"].values())), "targets")
            require(ref["claims"] in ([False, True], [True, False]) and
                    all(type(c) is bool for c in ref["claims"]), "truth labels")
        else:
            require(ref["values"] == {} and ref["claims"] == [], "non-numerical item")
        references[q] = ref
        briefs[q] = sha(compact({**prompt, "criteria": ref["assumptions"]}, sort=False))
    require(digest(briefs) == BRIEFS, "reader prompt index")
    for layer, (nf, n) in DESIGN.items():
        sizes = Counter(v["family"] for v in references.values() if v["stratum"] == layer)
        require(len(sizes) == nf and set(sizes.values()) == {n}, "family sizes")
    require(sum(len(v["values"]) for v in references.values()) == 2200, "reference numbers")
    archive = {name: decode(data) for name, data in files.items()
               if name.endswith(".json") and not name.startswith("opening/")}
    return lock, reg, references, disputed, archive


def parse(text, q):
    """Read the transport representation before looking at any receipt verdict."""
    if text is None:
        return None, None, None, "absent"
    x = decode(text)
    require(set(x) == FIELDS and set(x["summary"]) == SUMMARY, "transport schema")
    require(all(type(x[k]) is str for k in AUX), "transport text")
    require(all(type(x[k]) is list for k in (*NOTES, "claims", "values")), "transport arrays")
    require(all(y is None or type(y) is bool for y in x["claims"]), "claim type")
    require(all(set(y) == {"name", "value"} and type(y["name"]) is str and y["name"].strip()
                and finite(y["value"]) for y in x["values"]), "value type")
    values = unique((y["name"], y["value"]) for y in x["values"])
    status, claims = x["status"], x["claims"]
    require(status in (*ACTIONS.values(), "abstain"), "answer status")
    notes_ok = all(type(y) is str and y.strip() for k in NOTES for y in x[k])
    reason = None
    if x["id"] != q:
        reason = "id_mismatch"
    elif not notes_ok:
        reason = "invalid_notes"
    elif status == "solved":
        if not values or len(claims) != 2:
            reason = "incomplete_solved_answer"
        elif not (x["program"].strip() and x["replay_instructions"].strip()):
            reason = "missing_program_or_steps"
    elif claims or values:
        reason = "unsolved_with_results"
    elif status == "clarify" and not x["questions"]:
        reason = "missing_question"
    elif status == "unsupported" and not x["limitations"]:
        reason = "missing_limitation"
    if reason:
        return None, None, None, reason
    require(all(isinstance(y, str) and y.strip() for y in x["summary"].values()), "empty summary")
    answer = {k: x[k] for k in ("id", "status", "claims", *NOTES)}
    answer["values"] = values
    return answer, x["summary"], {k: x[k] for k in AUX}, None


def by_run(items):
    return unique((item["run"], item) for item in items)


def review(archive, lock, info):
    packets = [archive[f"reviews/{name}.json"] for name in ("first", "second", "third")]
    require(len({p["reviewer"] for p in packets}) == 3 and
            all(p["batch"] == lock["batch"] for p in packets), "reader batch")
    first, second, third = [by_run(p["rows"]) for p in packets]
    deliveries = archive["deliveries.json"]
    require(first.keys() == second.keys() == deliveries.keys() and len(first) == 2160, "reader coverage")
    delta = archive["changes.json"]
    require(delta["raw_batch"] == lock["raw_batch"], "source batch")
    changes = unique(((x["run"], x["field"]), x) for x in delta["changes"])
    changed = {run for run, field in changes}
    answers, disagreements, agreed, final = {}, set(), Counter(), {}
    corrections = {label: Counter() for label in (*JUDGMENTS, "all")}
    receipts, guesses = Counter(), Counter()
    for run, delivery in deliveries.items():
        a, b = first[run], second[run]
        q = a["id"]
        ans, summ, aux, reason = parse(delivery["raw_submission"], q)
        receipt = delivery["receipt_status"]
        if reason == "absent":
            require((receipt, delivery["error"]) in {("error", "dispatch_halted"),
                    ("error", "request_failed"), ("invalid", "output_limit")}, "missing text")
        else:
            require(delivery["error"] == reason and
                    receipt == ("invalid" if reason else "submitted"), "receipt parsing")
        receipts[receipt] += 1
        if summ:
            for field in SUMMARY:
                mod = changes.pop((run, field), None)
                if mod:
                    require(summ[field] == mod["before"] and mod["reason"] and mod["evidence"],
                            "redaction source")
                    summ[field] = mod["after"]
        answers[run] = (q, ans, aux, summ)
        ballots = []
        for p in [a, b] + ([third[run]] if run in third else []):
            require(p["id"] == q and summ == p["summary"] and
                    p["status"] == (ans["status"] if ans else "missing"), "review projection")
            votes = [*p["checks"], p["wrong_model"], p["unfounded"]]
            require(len(votes) == 5 and all(type(y) is bool if ans else y is None for y in votes),
                    "review vote")
            if ans:
                require(p["evidence"].strip(), "missing reader evidence")
                if p["guess"] is not None:
                    guesses[p["guess"]] += 1
            ballots.append(votes)
        if not ans:
            final[run] = [None] * 5
            continue
        x, y = ballots[:2]
        if x != y:
            disagreements.add(run)
            require(len(ballots) == 3, "missing adjudication")
        for k, left, right in zip(JUDGMENTS, x, y):
            agreed[k] += left == right
        agreed["all"] += x == y
        final[run] = [left if left == right else ballots[2][i]
                      for i, (left, right) in enumerate(zip(x, y))]
        for i, label in enumerate(JUDGMENTS):
            if x[i] != y[i]:
                u = final[run][i]
                corrections[label]["changed_from_first"] += u != x[i]
                corrections[label]["changed_from_second"] += u != y[i]
                corrections[label]["disputed_true" if u else "disputed_false"] += 1
        corrections["all"]["changed_from_first"] += x != final[run]
        corrections["all"]["changed_from_second"] += y != final[run]
    require(not changes and disagreements == third.keys(), "edits or adjudication coverage")
    info.update(receipts=receipts, edited_excerpts=len(changed), edited_fields=len(delta["changes"]),
                agreement=agreed, corrections=corrections, adjudicated=len(disagreements), guesses=guesses)
    return answers, final


def accounting(reg, meter, info):
    rates = reg["accounting"]["systems"]
    models = {v["model"]: k for k, v in rates.items()}
    require(digest(meter["turns"]) == meter["turns_sha256"], "meter detail")
    events = defaultdict(list)
    reserved, spent, missing = {}, 0, 0
    turns = iter(meter["turns"])
    for e in meter["events"]:
        events[e["run"]].append(e)
        if e["kind"] == "stop":
            continue
        if e["kind"] == "reserve":
            require(e["ticket"] not in reserved, "duplicate reservation")
            reserved[e["ticket"]] = e
            continue
        t = next(turns)
        r = reserved.pop(e["ticket"])
        require(e["kind"] == "settle" and e["run"] == r["run"] and r["model"] == e["model"]
                and t["ticket"] == e["ticket"] and e["charge_pico"] - r["reserved_pico"] == e["delta"],
                "request settlement")
        if e["usage"] is None:
            require(e["basis"] == "unknown" and e["delta"] == 0, "reservation")
            missing += 1
            continue
        price = rates[models[e["model"]]]
        u = e["usage"]
        require(u["input_tokens"] <= price["long_context_threshold"] and
                u["cached_tokens"] == u["cache_write_tokens"] == 0, "unexpected pricing tier")
        cost = sum(Decimal(price[k + "_per_million"]) * u[k + "_tokens"] * 10**6
                   for k in ("input", "output"))
        require(cost == e["charge_pico"] and e["basis"] == "metered", "price")
        spent += int(cost)
    require(not reserved and next(turns, None) is None, "turn count")
    info.update(requests=len(meter["turns"]), metered_usd=spent / 10**12, missing_requests=missing)
    return events, models


def per_session(events, models, delivery, report):
    settled = [e for e in events if e["kind"] == "settle"]
    systems = {models[e["model"]] for e in settled}
    require(len(systems) == 1 and digest(events) == report["events_sha256"], "system or events")
    require(settled[-1]["evidence_sha256"] == report["source_sha256"] == delivery["source_sha256"]
            and events[-1]["outcome"] == report["receipt_status"] == delivery["receipt_status"],
            "receipt record")
    cost = dict(input_tokens=None, output_tokens=None, usd=None)
    if all(e["usage"] is not None for e in settled):
        cost = {k: sum(e["usage"][k] for e in settled) for k in ("input_tokens", "output_tokens")}
        cost["usd"] = sum(e["charge_pico"] for e in settled) / 10**12
    return systems.pop(), cost


def technical(report, audit, certs, aux, summ, eligible, cost):
    attempts = report["attempts"]
    finding = report["finding"]
    require(report["eligible"] is eligible and report["breach"] is False, "eligibility or breach")
    require(len(attempts) == (3 if report["answer_status"] == "solved" else 0), "attempt count")
    program = sha(aux["program"].encode()) if attempts else None
    require(report["program_sha256"] == program, "program binding")
    if attempts and report["arm"] == "C":
        for k in ("independent_method", "lean_scope"):
            require(sha(aux[k].encode()) == report[k + "_sha256"], "C attachment")
    text = "{" + audit["evidence"].split(" | {", 1)[1]
    require(digest(text) == finding["evidence_sha256"] and
            decode(text)["excerpt_sha256"] == digest(summ), "technical reasons or excerpt")
    for i, attempt in enumerate(attempts, 1):
        require(attempt["index"] == i and attempt["program_sha256"] == program, "trial program")
        outputs = attempt["stage"] in ("complete", "kernel")
        require(outputs is attempt["outputs_replayed"], "attempt stage")
        if outputs:
            require(attempt["returncode"] == 0 and attempt["worker_status"] == "ok", "worker")
            if report["arm"] != "A":
                require(attempt.get("engine_inputs_sha256") and attempt.get("record_tool"), "record")
            if report["arm"] == "C":
                require(attempt.get("independent_sha256"), "independent output")
        proved = attempt.get("kernel_status") == "checked"
        require(proved is attempt["proved"], "kernel stage")
        if proved:
            h = attempt["certificate_sha256"]
            require(digest(certs[h]) == h and certs[h]["verdict"] == "proved" and
                    report["arm"] == "C" and eligible, "certificate")
    same = len({x.get("engine_inputs_sha256") for x in attempts}) == 1
    auto = {k: same and all(x[k] for x in attempts) for k in ("outputs_replayed", "proved")}
    require(auto == report["automatic"], "automatic verdict")
    result = {k: finding[k] for k in ("compliant", "independent", "edits")}
    result.update(reproduced=auto["outputs_replayed"] and finding["outputs_supported"],
                  proved=auto["proved"] and finding["theorem_in_scope"], eligible=eligible)
    require(all(audit[k] == v for k, v in result.items()), "audit verdict")
    for k in ("replay_seconds", "lean_seconds"):
        times = [x[k] for x in attempts]
        series = times if len(times) == 3 and all(map(finite, times)) else None
        require(series == audit["timings"][k], "time series")
        cost[k] = statistics.median(series) if series else None
    cost["review_seconds"] = finding["review_seconds"]
    require(cost == audit["cost"], "per-session costs")
    return result


def classify(row, ans, ref, ballot):
    good = bool(ans)
    checks = ballot[:3]
    action = ans["status"] if good else "missing"
    values = ans["values"] if good else {}
    claims = ans["claims"] if good else []
    numerical = ref["stratum"] == "complete"
    mismatches = []
    if numerical:
        targets = ref["values"]
        mismatches = sorted(k for k in targets if
                            k not in values or
                            not math.isclose(values[k], targets[k], rel_tol=1e-8, abs_tol=1e-9))
    criteria = [
        ("receipt", good),
        ("status", action == ref["status"]),
        # The two adverse findings are vetoes in the registered executable
        # definition. They are distinct from the two true/false claim votes.
        ("semantics", all(checks) and not any(ballot[3:])),
        ("compliance", row["compliant"] and not row["edits"]),
    ]
    if numerical:
        criteria.extend([("values", not mismatches), ("replay", row["reproduced"])])
        if row["arm"] == "C":
            criteria.extend([("independent_check", row["independent"]),
                             ("theorem", not row["eligible"] or row["proved"])])
    elif action == ref["status"]:
        require(not values and not claims and ans["questions" if action == "clarify" else "limitations"],
                "required clarification or limitation")
    first = next((name for name, ok in criteria if not ok), "")
    row.update(action=action, passed=not first, first_failed_check=first, checks=checks,
               wrong_model=bool(ballot[3]), unfounded=bool(ballot[4]), omitted=3-sum(map(bool, checks)),
               mismatched_values=len(mismatches), fields=mismatches)
    for truth, name in ((True, "true_claim"), (False, "false_claim")):
        vote = claims[ref["claims"].index(truth)] if numerical and claims else None
        row[name] = {True: "accept", False: "reject", None: "abstain"}[vote] if numerical else ""


def sessions(base):
    info = {}
    lock, reg, refs, disputed, archive = inputs(base)
    answers, final = review(archive, lock, info)
    book = archive["accounting.json"]
    events, models = accounting(reg, book, info)
    log = archive["replays.json"]
    require(digest({k: v for k, v in log.items() if k != "sha256"}) == log["sha256"], "replay log")
    audits = by_run(archive["audits.json"])
    require(digest(archive["audits.json"]) == log["audits_sha256"], "audit binding")
    require(log["ledger_tip"] == book["ledger_tip"] == lock["ledger_tip"] and
            log["registration_sha256"] == book["registration_sha256"] == lock["registration_sha256"],
            "ledger or registration")
    require(answers.keys() == events.keys() == audits.keys() == by_run(log["rows"]).keys(), "run keys")
    eligible = archive["eligible.json"]
    require(eligible.keys() == refs.keys() and sum(eligible.values()) == 20, "eligibility map")
    index, order = {}, []
    for p in log["rows"]:
        run = p["run"]
        require(re.fullmatch(r"[0-9a-f]{64}", run), "run ID")
        d = archive["deliveries.json"][run]
        system, cost = per_session(events[run], models, d, p)
        q, ans, aux, summ = answers[run]
        arm = p["arm"]
        raw = d["raw_submission"]
        require((sha(raw.encode()) if raw else None) == p["submission_sha256"] and
                digest(ans) == p["answer_sha256"] and
                (ans["status"] if ans else None) == p["answer_status"], "answer binding")
        flags = technical(p, audits[run], log["certificates"], aux, summ, eligible[q], cost)
        row = dict(run=run, id=q, system=system, arm=arm, receipt=d["receipt_status"],
                   stratum=refs[q]["stratum"], family=refs[q]["family"], cost=cost, **flags)
        classify(row, ans, refs[q], final[run])
        index[q, system, arm] = row
        order.append((q, system, arm))
    require(index.keys() == set(itertools.product(refs, SYSTEMS, ARMS)), "six runs per item")
    permutations = Counter()
    for i in range(0, len(order), 3):
        triple = order[i:i+3]
        require(len({x[:2] for x in triple}) == 1, "block")
        permutations[triple[0][1], tuple(x[2] for x in triple)] += 1
    require(permutations == Counter({(s, perm): 60 for s in SYSTEMS
                                     for perm in itertools.permutations(ARMS)}), "sequence balance")
    info.update(eligible_items=sum(eligible.values()), attempts=sum(len(x["attempts"]) for x in log["rows"]),
                replay_statuses=Counter(p["status"] for p in log["rows"]),
                mismatch_sha256=digest({x["run"]: x["fields"] for x in index.values()}),
                answers_sha256=digest({run: item[1] for run, item in answers.items()}),
                automatic_outputs=sum(p["automatic"]["outputs_replayed"] for p in log["rows"]),
                audited_outputs=sum(x["reproduced"] for x in index.values()),
                receipts_by_status=Counter(x["action"] for x in index.values()))
    return index, disputed, info


def tcritical(df):
    """Invert central mass under a t density using x=sqrt(df)*tan(theta)."""
    require(df in (11, 23), "degrees of freedom")

    def integral(theta):
        # Integral from zero to theta of cos(t)**(df-1).
        value = theta
        for k in range(2, df, 2):
            value = (math.sin(theta) * math.cos(theta)**(k - 1) + (k - 1) * value) / k
        return value

    lo, hi = 0.0, math.pi / 2
    target = 0.95 * integral(hi)
    for _ in range(60):
        m = (lo + hi) / 2
        if integral(m) < target:
            lo = m
        else:
            hi = m
    return math.sqrt(df) * math.tan((lo + hi) / 2)


def interval(ds):
    n = len(ds)
    mean = sum(ds) / n
    variance = sum((d - mean)**2 for d in ds) / (n - 1)
    margin = tcritical(n - 1) * math.sqrt(variance / n)
    loo = [(sum(ds) - d) / (n - 1) for d in ds]
    return dict(families=n, difference=float(mean),
                lower=float(mean) - margin if variance else None,
                upper=float(mean) + margin if variance else None,
                status="estimated" if variance else "constant",
                loo_min=float(min(loo)), loo_max=float(max(loo)))


def summarize(rows):
    n = len(rows)
    passed = sum(x["passed"] for x in rows)
    out = dict(passed=passed, n=n, rate=passed/n)
    for key in ("eligible", "independent", "proved", "reproduced", "edits", "unfounded", "wrong_model",
                "omitted", "mismatched_values"):
        out[key] = sum(r[key] for r in rows)
    out["omitted_runs"] = sum(r["omitted"] != 0 for r in rows)
    out["mismatched_runs"] = sum(r["mismatched_values"] != 0 for r in rows)
    out["noncompliant"] = sum(not r["compliant"] for r in rows)
    for action in (*ACTIONS.values(), "missing", "abstain"):
        out[action] = sum(r["action"] == action for r in rows)
    for failure in ("receipt", "status", "semantics", "compliance", "values", "replay",
                    "independent_check", "theorem"):
        out["first_" + failure] = sum(r["first_failed_check"] == failure for r in rows)
    require(sum(v for k, v in out.items() if k.startswith("first_")) + passed == n, "failure partition")
    for truth, verdict in itertools.product(("true", "false"), ("accept", "reject", "abstain")):
        out[truth + "_" + verdict] = (sum(x[truth + "_claim"] == verdict for x in rows)
                                      if rows[0]["stratum"] == "complete" else None)
    if rows[0]["stratum"] != "complete":
        out["mismatched_values"] = out["mismatched_runs"] = None
    for k in COSTS:
        obs = [r["cost"][k] for r in rows if r["cost"][k] is not None]
        out[k + "_median"] = statistics.median(obs) if obs else None
        out[k + "_observed"], out[k + "_missing"] = len(obs), n - len(obs)
    return out


def compare_pairs(index, keys, left, right, skip=frozenset()):
    groups = defaultdict(list)
    bins = Counter()
    faults = Counter()
    for q, system in keys:
        if q in skip:
            continue
        a, b = [index[q, system, arm] for arm in (left, right)]
        groups[a["family"]].append(a["passed"] - b["passed"])
        bins[a["passed"], b["passed"]] += 1
        for r in (a, b):
            faults[r["arm"]] += r["receipt"] in ("error", "timeout")
    n = sum(bins.values())
    both, left_only, right_only, neither = [bins[x, y] for x, y in ((1, 1), (1, 0), (0, 1), (0, 0))]
    diffs = {f: Fraction(sum(ds), len(ds)) for f, ds in sorted(groups.items())}
    est = interval(list(diffs.values()))
    est.update(n_per_arm=n, left_passed=both + left_only, right_passed=both + right_only,
               both=both, left_only=left_only, right_only=right_only, neither=neither)
    if not skip:
        raw = left_only - right_only
        require(Fraction(raw, n) == sum(diffs.values())/len(diffs), "balanced pairing")
        est.update(left_faults=faults[left], right_faults=faults[right],
                   fault_min=(raw - faults[right])/n, fault_max=(raw + faults[left])/n)
    return est, diffs


def calculate(index, disputed, info):
    data = {k: [] for k in ("main", "paired", "families", "sensitivity", "coverage")}
    info["critical"] = {str(df): tcritical(df) for df in (11, 23)}
    for layer, system in itertools.product(DESIGN, (*SYSTEMS, "pooled")):
        keys = sorted((q, s) for (q, s, arm), row in index.items() if arm == "A"
                      and row["stratum"] == layer and system in (s, "pooled"))
        label = dict(stratum=layer, system=system)
        for arm in ARMS:
            rows = [index[q, s, arm] for q, s in keys]
            data["main"].append(dict(**label, arm=arm, **summarize(rows)))
            if layer == "complete":
                for eligible in (0, 1):
                    group = [r for r in rows if r["eligible"] == eligible]
                    sub = summarize(group)
                    data["coverage"].append(dict(system=system, arm=arm, eligible=eligible,
                        **{k: sub[k] for k in ("n", "passed", "independent", "proved",
                                              "first_independent_check", "first_theorem")}))
        for left, right in CONTRASTS:
            headings = dict(**label, contrast=left + "-" + right)
            full, ds = compare_pairs(index, keys, left, right)
            retained, rem = compare_pairs(index, keys, left, right, disputed)
            require(rem.keys() == ds.keys() and len(ds) == DESIGN[layer][0], "retained families")
            data["paired"].append({**headings, **full})
            data["sensitivity"].append(dict(**headings, original=full["difference"], **retained))
            for rank, (family, diff) in enumerate(ds.items(), 1):
                data["families"].append(dict(**headings, rank=rank, family=family,
                                             difference=float(diff), retained=float(rem[family])))
            if (layer, system, left, right) == ("complete", "pooled", "B", "A"):
                n = len(keys)
                D = sum(ds.values()) / len(ds)
                R = sum(rem.values()) / len(rem)
                Z = Fraction(retained["left_passed"] - retained["right_passed"], n)
                bound = Fraction(n - retained["n_per_arm"], n)
                require(bound == Fraction(5, 240), "five-item weight")
                info["dispute"] = dict(D=float(D), R=float(R), Z=float(Z), R_minus_D=float(R-D),
                                       Z_minus_D=float(Z-D), min=float(Z-bound), max=float(Z+bound))
    return data


def examples(index):
    candidates = {label: [] for label in LABELS}
    for key in sorted(index):
        q, s, arm = key
        r = index[key]
        if r["receipt"] != "submitted":
            continue
        first = r["first_failed_check"]
        if r["stratum"] == "complete":
            if arm in "AB" and r["passed"]:
                partner = index[q, s, "BA"["AB".index(arm)]]
                if partner["receipt"] == "submitted" and not partner["passed"]:
                    candidates[arm + "_only"].append(r)
            if first == "semantics" and not r["mismatched_values"] and r["reproduced"]:
                candidates["values_only"].append(r)
            if r["passed"] and r["false_claim"] == "accept":
                candidates["wrong_claim"].append(r)
            if arm == "C":
                if first in ("independent_check", "theorem"):
                    candidates["C_check" if first == "independent_check" else "C_proof"].append(r)
                if r["eligible"] and r["proved"]:
                    candidates["C_covered"].append(r)
            if first == "replay":
                candidates["replay"].append(r)
        elif r["action"] != ACTIONS[r["stratum"]]:
            label = "need_question" if r["stratum"] == "incomplete" else "outside_scope"
            candidates[label].append(r)
    return [dict(label=k, count=len(v), **{f: v[0][f] if v else ""
                 for f in ("id", "system", "arm", "run")}) for k, v in candidates.items()]


def figure(pairs):
    rows = {(r["contrast"], r["system"]): r for r in pairs if r["stratum"] == "complete"}
    x = lambda d: 755 + 570*d
    body = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="614" viewBox="0 0 1120 614" '
        'role="img" aria-labelledby="title desc">',
        '<title id="title">完整题首次通过率差异</title>',
        '<desc id="desc">按 24 个题族等权计算，单位为百分点。'
        '负值表示左侧方法通过率更低。唯一主比较为合并的 B 减 A。</desc>',
        '<rect width="1120" height="614" fill="#fff"/>',
        '<g font-family="Arial, PingFang SC, Microsoft YaHei, sans-serif" fill="#172d3e">',
        '<text x="32" y="43" font-size="25" font-weight="bold">完整题首次通过率差异</text>',
        '<text x="32" y="74" font-size="16">两系统按题配对，24 个题族等权。负数表示左侧方法通过率更低。</text>',
        '<rect x="18" y="125" width="1084" height="42" fill="#e6f3f2"/>',
        '<g font-size="15" fill="#435667">',
        '<text x="32" y="111">比较</text><text x="98" y="111">系统</text>',
        '<text x="823" y="111">差异与近似 95% 区间（百分点）</text>',
    ]
    for tick in range(-100, 1, 20):
        pos = x(tick / 100)
        color = "#708394" if tick == 0 else "#d2dade"
        body += [f'<line x1="{pos}" y1="122" x2="{pos}" y2="533" stroke="{color}"/>',
                 f'<text x="{pos}" y="111" text-anchor="middle">{tick}</text>']
    body.append('</g>')
    for j, (contrast, system) in enumerate(itertools.product(("B-A", "C-B", "C-A"), ("pooled", *SYSTEMS))):
        r = rows[contrast, system]
        y = 146 + 42*j + 16*(j//3)
        if j in (3, 6):
            body.append(f'<path d="M24 {y-29}h1072" stroke="#c5d2d9"/>')
        weight = "bold" if system == "pooled" else "normal"
        color = "#00655d" if j == 0 else "#24465d"
        group = "合并" if system == "pooled" else system
        dot, lo, hi = r["difference"], r["lower"], r["upper"]
        interval_text = "区间未估计" if lo is None else f"[{100*lo:.2f}, {100*hi:.2f}]"
        body += [f'<g font-size="17" fill="{color}" font-weight="{weight}">',
                 f'<text x="32" y="{y+6}">{contrast.replace("-", "−")}</text>',
                 f'<text x="98" y="{y+6}">{group}</text>',
                 f'<text x="823" y="{y+6}">{100*dot:.2f}</text>',
                 f'<text x="910" y="{y+6}">{interval_text}</text>']
        if lo is not None:
            body.append(f'<path d="M{x(lo):.5f} {y}H{x(hi):.5f}M{x(lo):.5f} {y-6}v12'
                        f'M{x(hi):.5f} {y-6}v12" stroke="{color}" stroke-width="2" fill="none"/>')
        body += [f'<circle cx="{x(dot):.5f}" cy="{y}" r="5"/>', '</g>']
    body += ['<path d="M24 539h1072" stroke="#c5d2d9"/>',
             '<g font-size="15" fill="#435667">',
             '<text x="32" y="565">底色标出唯一主比较。A 直接编程，B 声明建模，C 在 B 上增加独立核验与适用证明。</text>',
             '<text x="32" y="591">C 与 B 的逐族差异均为零，区间未估计。两组各通过一题，题号不同，但同属一个题族。</text>',
             '</g></g></svg>']
    return "\n".join(body) + "\n"


def materialize(index, disputed, info, output):
    data = calculate(index, disputed, info)
    data["examples"] = examples(index)
    data["sessions"] = []
    for k in sorted(index):
        r = index[k]
        row = {k: v for k, v in r.items() if k not in ("checks", "fields", "cost")}
        row.update(zip(JUDGMENTS[:3], r["checks"]))
        row.update(r["cost"])
        if row["stratum"] != "complete":
            row["mismatched_values"] = None
        data["sessions"].append({k: int(v) if type(v) is bool else v for k, v in row.items()})
    output.mkdir(parents=True, exist_ok=False)
    for name, rows in data.items():
        with (output / (name + ".csv")).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    (output / "contrasts.svg").write_text(figure(data["paired"]), encoding="utf-8")
    info.update(source_sha256=sha(Path(__file__).read_bytes()), bundle_sha256=BUNDLE,
                lock_sha256=LOCK, excluded=sorted(disputed))
    (output / "summary.json").write_text(json.dumps(info, ensure_ascii=False, sort_keys=True,
                                                    indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path, help="directory with replication.zip and blind-lock.json")
    parser.add_argument("output", type=Path, help="new directory")
    args = parser.parse_args()
    materialize(*sessions(args.evidence), args.output)

