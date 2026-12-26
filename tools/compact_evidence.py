"""Cross-check the compact study's public receipts, issued attachments and spending.

This checks links between released records. Checking the original issuer or a network
response also requires the private journals. No participant program is executed.
"""

import json
import re
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import compact_summary as tech
from tools import trial_budget as budget
from tools import trial_transport as wire

need = tech.need
SHA = re.compile("[0-9a-f]{64}")
VERSIONS = {"dev": "3.2.0", "holdout": "3.3.0"}


def check_attachment(row):
    """Never infer issuance from words printed by the participant's program."""
    offers = row["offered_sources"]
    need(isinstance(offers, dict) and row["preview"] == bool(offers), "Invalid preview")
    need(type(row["printed_marker"]) is bool, "Invalid marker observation")
    for name, source in offers.items():
        need(
            re.fullmatch("[1-9]|[12][0-9]|3[0-2]", name)
            and int(name) <= row["tools"]
            and SHA.fullmatch(source),
            "Invalid issued attachment",
        )
    number = row["chosen_number"]
    if number is None:
        need(not row["attached"], "Missing attachment selection")
        need(not row["solved"] or row["repeats"], "Missing inline replay")
        return
    need(row["solved"] and re.fullmatch("0[1-9]|[12][0-9]|3[0-2]", number), "Invalid number")
    target = offers.get(str(int(number)))
    need(row["attached"] == (target is not None), "Unissued attachment")
    if target is None:
        need(not row["repeats"] and "attachment" in row["reason"], "Replayed unissued source")
    else:
        need(
            len(row["repeats"]) == 3 and all(r["source"] == target for r in row["repeats"]),
            "Attachment source mismatch",
        )


def check_cost(row):
    # All compact sessions have fewer total input tokens than the long-context
    # threshold for even a single request. Their per-turn costs therefore add.
    system = row["system"]
    need(
        row["requests"] > 0
        and row["input_tokens"] <= wire.PRICING["systems"][system]["long_context_threshold"],
        "Cannot aggregate long requests",
    )
    expected = budget.estimate_pico(wire.PRICING, system, row["input_tokens"], row["output_tokens"])
    need(expected == row["charged_pico"], "Token cost mismatch")
    need(row["unknown"] in (0, 1), "Multiple unmeasured requests")
    if row["unknown"]:
        need(
            row["receipt"] == "error" and row["reason"] == "request_failed",
            "Unknown request must end the session",
        )
        quote = budget.quote_pico(wire.PRICING, system, budget.MAX_OUTPUT - row["output_tokens"])
    else:
        quote = 0
    need(quote == row["unknown_pico"], "Unmeasured reserve mismatch")


def check_meter(rows, meter):
    def total(name):
        return sum(r[name] for r in rows)

    for name in ("requests", "unknown", "output_tokens", "input_tokens"):
        need(total(name) == meter[name], "Meter mismatch: " + name)
    need(
        meter["pending"] == meter["pending_usd"] == 0
        and meter["metered"] + meter["unknown"] == meter["requests"],
        "Unreconciled requests",
    )
    known, extra = total("charged_pico"), total("unknown_pico")
    need(
        known / budget.PICO == meter["metered_usd"]
        and extra / budget.PICO == meter["unknown_usd"]
        and (known + extra) / budget.PICO == meter["encumbered_usd"]
        and 0 <= meter["encumbered_usd"] <= meter["peak_usd"] <= 10,
        "Spending or reserve mismatch",
    )


def validate(plan):
    report = json.loads((tech.ROOT / "meter.json").read_bytes())
    phases = {}
    for phase, version in VERSIONS.items():
        rows = tech.load(phase, plan)
        phases[phase] = rows
        meter = report["stages"][phase]
        raw = (tech.ROOT / f"register-{phase}.json").read_bytes()
        reg = json.loads(raw)
        need(wire.digest(raw) == meter["preflight_sha256"], "Registration fingerprint")
        need(
            reg["phase"] == phase
            and reg["version"] == version
            and reg["models"] == wire.SYSTEMS
            and reg["cap_usd"] == report["shared"]["cap_usd"] == 10,
            "Registration mismatch",
        )
        need(
            reg["schedule"] == tech.design.digest(plan["schedule"])
            and reg["meta"] == tech.design.manifest(plan),
            "Schedule mismatch",
        )
        need(
            meter["concurrent_sessions"] <= reg["workers"] == 12 and reg["repetitions"] == 3,
            "Execution limits",
        )
        need(
            all(meter[name] == len(rows) for name in ("closed", "started", "expected", "receipts")),
            "Incomplete receipt ledger",
        )
        for row in rows:
            check_cost(row)
            need(
                row["receipt"] in ("submitted", "invalid", "error")
                and row["action"] in (None, "abstain", "solved", "clarify", "unsupported"),
                "Invalid receipt status",
            )
            need(
                (row["submission"] is None) == (row["receipt"] == "error"),
                "Missing submission digest",
            )
            if row["submission"] is not None:
                need(SHA.fullmatch(row["submission"]), "Invalid submission digest")
            if row["solved"]:
                need(
                    set(row["values"]) == set(plan["questions"][row["id"]]["fields"]),
                    "Unexpected output fields",
                )
            need(len({r["output"] for r in row["repeats"]}) <= 1, "Different printed outputs")
            if phase == "holdout":
                check_attachment(row)
        check_meter(rows, meter)
    check_meter(phases["dev"] + phases["holdout"], report["shared"])
    return phases


if __name__ == "__main__":
    for name, rows in validate(tech.design.build()).items():
        print(
            name,
            len(rows),
            "sessions",
            sum(r["requests"] for r in rows),
            "requests",
            sum(len(r["repeats"]) for r in rows),
            "replays",
        )
