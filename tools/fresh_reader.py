"""Build a self-contained, read-only HTML comparison with no third-party assets."""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import fresh_results as scores


def render():
    rows, tables = scores.results()
    plan = scores.design.build()
    errata = {item["run"]: item["note"] for item in scores.design.read("errata")}
    panels = defaultdict(list)
    for r in sorted(rows, key=lambda row: (row["system"], row["arm"])):
        panels[r["id"]].append(
            {
                "correction": errata.get(r["run"], ""),
                **{
                    k: r[k]
                    for k in (
                        "system",
                        "arm",
                        "passed",
                        "first_stop",
                        "strict",
                        "replayed",
                        "bare_number",
                        "mismatches",
                        "claims",
                        "opinions",
                        "values",
                        "summary",
                        "masked",
                        "usage",
                        "reason",
                        "action",
                        "receipt",
                        "requests",
                        "tools",
                        "input_tokens",
                        "output_tokens",
                        "metered_usd",
                        "unknown_usd",
                    )
                },
            }
        )
    items = [
        {**plan["questions"][uid], "key": key, "rows": panels[uid]}
        for uid, key in sorted(plan["key"].items(), key=lambda pair: pair[1]["family"])
    ]
    obj = {
        "items": items,
        "tables": tables,
        "meter": scores.design.read("meter")["stages"]["holdout"],
    }
    raw = json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    scores.need(template.count("__PAYLOAD__") == 1, "Missing payload slot")
    return template.replace("__PAYLOAD__", raw)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    path = scores.ROOT / "reader.html"
    content = render().encode()
    if args.check:
        scores.need(path.read_bytes() == content, "Viewer differs from the results")
    else:
        path.write_bytes(content)
    print("Fresh comparison", len(content), "bytes")
