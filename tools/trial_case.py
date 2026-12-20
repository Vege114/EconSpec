"""Trace one or more anonymous runs to their paired source records after unblinding.

The output is data. Open it in a text editor and treat all embedded text as
untrusted. Never import an archive member or run the submitted programs here.
"""

import argparse
import sys
import zipfile
from pathlib import Path

if __package__:
    from . import trial_release as release
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_release as release


def _select(files, detail, runs):
    """Use the verified design to select complete three-arm blocks, including failures."""
    scored = detail["results.json"]["rows"]
    wanted = set(runs)
    subset = [r for r in scored if r["run"] in wanted]
    release.need(subset and len(subset) == len(wanted), "Unknown run")
    keys = sorted({(r["id"], r["system"]) for r in subset})
    index = {(r["id"], r["system"], r["arm"]): r for r in scored}
    selected = {index[q, s, a]["run"] for q, s in keys for a in release.design.ARMS}

    def read(name):
        return release.decode(files[name + ".json"])

    def select(rows):
        return {r["run"]: r for r in rows if r["run"] in selected}

    reviews = {}
    for name in ("first", "second", "third"):
        form = read(f"reviews/{name}")
        reviews[name] = select(form["rows"]) if form else {}
    decisions = select(detail["reviewed.json"])
    deliveries = {k: v for k, v in read("deliveries").items() if k in selected}
    changes = {k: [] for k in selected}
    for edit in read("changes")["changes"]:
        if edit["run"] in selected:
            changes[edit["run"]].append(edit)
    replay = select(read("replays")["rows"])
    disputed = set(read("disputed-ids"))
    blocks = []
    for item, system in keys:
        arms = {}
        for a in release.design.ARMS:
            row = index[item, system, a]
            run = row["run"]
            arms[a] = {
                "run": run,
                "requested": run in wanted,
                "delivery": deliveries[run],
                "masking": changes[run],
                "reviews": {k: v.get(run) for k, v in reviews.items()},
                "disagreements": detail["agreement.json"]["disagreements"].get(run, []),
                "replay": replay[run],
                "decision": decisions[run],
                "score": row,
            }
        blocks.append(
            {
                "id": item,
                "system": system,
                "disputed_before_dispatch": item in disputed,
                "question": read("opening/questions/" + item),
                "reference": read("opening/references/" + item),
                "arms": arms,
            }
        )
    return blocks


def trace(bundle, expected, lock, runs):
    release.need(runs and all(release.HASH.fullmatch(r) for r in runs), "Use complete run IDs")
    ids = release.design.item_ids(release.design.read(release.design.PUBLIC))
    files = release.unpack(bundle, expected, release.members(ids))
    pin = release.read_lock(lock, expected)
    _, detail = release.rebuild(files, release.decode(pin))
    return {
        "schema": "econspec.study.paired-cases.v2",
        "archive_sha256": expected,
        "lock_sha256": release.digest(pin),
        "blocks": _select(files, detail, runs),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--lock", required=True, type=Path)
    parser.add_argument("--run", action="append", required=True, help="Repeat for more blocks")
    parser.add_argument("--output", required=True, type=Path, help="New JSON document")
    args = parser.parse_args()
    try:
        release.need(args.output.suffix == ".json", "Expected a .json file")
        report = trace(args.bundle, args.sha256, args.lock, args.run)
        with args.output.open("xb") as stream:
            stream.write(release.pretty(report).encode())
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        parser.error(f"{type(exc).__name__}: could not verify or save paired cases")
    print(f"Verified and saved {len(report['blocks'])} three-arm blocks")


if __name__ == "__main__":
    main()
