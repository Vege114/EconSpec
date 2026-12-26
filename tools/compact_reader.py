"""Pack aggregate tables and read-only case comparisons in one offline HTML file."""

import argparse
import json
import sys
from pathlib import Path

if __package__:
    from . import compact_results as scores
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import compact_results as scores


def render():
    root = scores.ROOT
    rows, tables = scores.results()
    plan = scores.tech.design.build()
    data = {}
    for row in rows:
        uid = row["id"]
        ref = plan["key"][uid]
        if uid not in data:
            data[uid] = {
                **plan["questions"][uid],
                "family": ref["family"],
                "stratum": ref["stratum"],
                "targets": ref["values"],
                "truth": ref["claims"],
                "reason": ref["reasoning"],
                "criteria": ref["assumptions"],
                "expected": ref["status"],
                "rows": [],
            }
        data[uid]["rows"].append(
            {
                k: row[k]
                for k in (
                    *scores.FIELDS,
                    "mismatches",
                    "values",
                    "claims",
                    "opinions",
                    "usage",
                    "rejected_selection",
                )
            }
        )
    samples = sorted(data.values(), key=lambda q: q["family"])
    obj = {
        "samples": samples,
        "agreement": scores.agreement(rows),
        "tables": tables,
        "meter": json.loads((root / "meter.json").read_bytes())["shared"],
    }
    payload = json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False).replace(
        "<", r"\u003c"
    )
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    scores.need(template.count("__PAYLOAD__") == 1, "Template placeholder")
    return template.replace("__PAYLOAD__", payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    cli = parser.parse_args()
    page = render().encode()
    out = scores.ROOT / "reader.html"
    if cli.check:
        scores.need(out.read_bytes() == page, "Reader does not match evidence")
    else:
        out.write_bytes(page)
    print("case viewer", len(page), "bytes")
