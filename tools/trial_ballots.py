"""Display issued material and record each explicit judgment in a separate room.

Only the coordinator stages a room. The reader needs the staged copy alone.
Nothing is inferred from an answer, a keyword or another reader's decision.
"""

import argparse
import copy
import json
import os
import re
import sys
import unicodedata
from collections import Counter
from itertools import groupby
from pathlib import Path

if __package__:
    from . import trial_packets as packet
    from . import trial_review as rubric
    from .trial_transport import digest, encode, write
else:
    if sys.flags.isolated:
        sys.path.append(str(Path(__file__).resolve().parent))
    import trial_packets as packet
    import trial_review as rubric
    from trial_transport import digest, encode, write


def need(ok, why):
    if not ok:
        raise ValueError(why)


def read(path):
    need(path.is_file() and not path.is_symlink(), "Expected a regular file")
    return packet._decode(path.read_bytes())


KEYS = {"id", "prompt", "fields", "claims", "criteria"}
BRIEF_PIN = "120a43bd61b58aad199e9876e863465bc5bc39c199ca71e1fdc5cc5966492d55"


def check_briefs(directory):
    """Read the same bytes that were checked, even for a third reader's subset."""
    pin = {}
    items = {}
    for p in sorted(directory.iterdir()):
        need(
            p.is_file() and not p.is_symlink() and re.fullmatch(r"H[a-f0-9]{16}\.json", p.name),
            "Unexpected reviewer file",
        )
        raw = p.read_bytes()
        pin[p.stem] = digest(raw)
        items[p.stem] = packet._decode(raw)
    need(len(pin) == 360 and rubric.digest(pin) == BRIEF_PIN, "Brief projection changed")
    return items


def verify_opening(files, references):
    """After opening, reconstruct only the five fields shown to reviewers."""
    pin = {}
    for key, ref in references.items():
        question = packet._decode(files[f"opening/questions/{key}.json"])
        projected = {k: question[k] for k in ("id", "prompt", "fields", "claims")}
        projected["criteria"] = ref["assumptions"]
        pin[key] = digest(
            json.dumps(
                projected, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ).encode()
        )
    need(len(pin) == 360 and rubric.digest(pin) == BRIEF_PIN, "Opened reviewer material changed")


def visible(s):
    if not isinstance(s, str):
        s = json.dumps(s, ensure_ascii=False)
    return "".join(
        c
        if c.isprintable() and unicodedata.category(c) != "Cf"
        else json.dumps(c, ensure_ascii=True)[1:-1]
        for c in s
    )


def stage(room, directory, brief, alias, adjudication=False):
    briefs = check_briefs(brief)
    need(not room.exists() and not room.is_symlink(), "Choose a fresh room")
    need(re.fullmatch(r"[A-Za-z0-9_-]{1,48}", alias), "Bad alias")
    if adjudication:
        sources = [("third.json", read(directory))]
    else:
        names = sorted(p.name for p in directory.iterdir())
        need(
            names and names == [f"packet-{i:03d}.json" for i in range(1, len(names) + 1)],
            "Wrong packet files",
        )
        sources = [(name, read(directory / name)) for name in names]
    seen = set()
    items = {}
    batch = sources[0][1]["batch"]
    for _, obj in sources:
        need(
            set(obj) == {"schema", "batch", "reviewer", "rows"}
            and obj["schema"] == rubric.SCHEMA
            and obj["batch"] == batch
            and obj["reviewer"] == "",
            "Not an anonymous blank",
        )
        for row in obj["rows"]:
            key = row["id"]
            need(
                re.fullmatch(r"H[a-f0-9]{16}", key)
                and re.fullmatch("[a-f0-9]{64}", row["run"])
                and row["run"] not in seen,
                "Anonymous linkage",
            )
            seen.add(row["run"])
            if key not in items:
                q = briefs[key]
                need(
                    q["id"] == key
                    and set(q) == KEYS
                    and len(q["criteria"]) == 3
                    and len(q["claims"]) == 2,
                    "Incorrect brief",
                )
                items[key] = q
            need(
                set(row)
                == {
                    "run",
                    "id",
                    "checks",
                    "wrong_model",
                    "unfounded",
                    "evidence",
                    "guess",
                    "summary",
                    "status",
                }
                and row["status"] in ("solved", "clarify", "unsupported", "abstain", "missing")
                and row["checks"] == [None] * 3
                and row["wrong_model"] is None
                and row["unfounded"] is None
                and row["evidence"] == ""
                and row["guess"] is None,
                "Wrong blank row",
            )
            if row["status"] == "missing":
                need(not adjudication and row["summary"] is None, "Absent row in adjudication")
            else:
                summary = row["summary"]
                need(
                    set(summary) == set(rubric.SUMMARY)
                    and all(rubric.text(value) for value in summary.values()),
                    "Invalid summary",
                )
    need(seen, "No assigned rows")
    if not adjudication:
        counts = Counter(row["id"] for _, src in sources for row in src["rows"])
        need(len(counts) == 360 and set(counts.values()) == {6}, "Incomplete")
    data = {"reviewer": alias, "items": items, "sources": sources}
    room.mkdir(mode=0o700, parents=True)
    (room / "notes").mkdir(mode=0o700)
    sha = write(room / "blank.json", data)
    write(room / "pin.json", {"sha": sha})
    print(json.dumps({"sha": sha, "slots": len(seen), "items": len(items)}))


def get(room):
    obj = packet._pinned(room / "blank.json", read(room / "pin.json")["sha"])
    flat = [r for _, src in obj["sources"] for r in src["rows"]]
    rows = sorted(flat, key=lambda r: (r["id"], r["run"]))
    numbered = {i: r for i, r in enumerate(rows, 1) if r["status"] != "missing"}
    return obj, numbered


def notes(room, rows):
    seen = {}
    for f in sorted((room / "notes").iterdir()):
        need(f.suffix == ".json", "Different note")
        page = packet._pinned(f, f.stem)
        for row in page:
            i = row["index"]
            need(
                i not in seen and i in rows and row["original"] == rubric.digest(rows[i]),
                "Changed, absent or repeated row",
            )
            seen[i] = row
    return seen


def submit(room, rows, seen):
    new = {}
    for line in sys.stdin:
        if not line.strip():
            continue
        m = re.fullmatch(r"([0-9]+)\s+([01]{5})\s+([ABC-])\s+(.+)", line.strip())
        need(m, "Use an index, five binary judgments, a guess or -, and evidence")
        i = int(m[1])
        need(i in rows and i not in new and i not in seen, f"Unassigned or duplicate row {i}")
        evidence = m[4].strip()
        need(evidence and len(evidence) <= 2500, "Empty or overly long evidence")
        bits = [x == "1" for x in m[2]]
        new[i] = {
            "index": i,
            "original": rubric.digest(rows[i]),
            "checks": bits[:3],
            "wrong_model": bits[3],
            "unfounded": bits[4],
            "guess": None if m[3] == "-" else m[3],
            "evidence": evidence,
        }
    need(new, "No entries")
    data = encode(list(new.values()))
    write(room / "notes" / (digest(data) + ".json"), data)
    print("saved", len(new), "remaining", len(rows) - len(seen) - len(new))


def display(obj, rows, seen, count):
    need(count > 0, "Expected a positive item count")
    children = sorted((i, r) for i, r in rows.items() if i not in seen)
    for j, (key, it) in enumerate(groupby(children, key=lambda t: t[1]["id"])):
        if j >= count:
            break
        brief = obj["items"][key]
        print(
            "\n题",
            visible(brief["prompt"]),
            "\n字段",
            visible(brief["fields"]),
            "\n断言",
            visible(brief["claims"]),
        )
        print("判据", *(str(k) + ". " + visible(s) for k, s in enumerate(brief["criteria"], 1)))
        for i, r in it:
            print(str(i), r["status"])
            print(
                " ｜ ".join(
                    k + " " + visible(r["summary"][field])
                    for k, field in zip(
                        ("主体", "约束", "产权", "方程", "信息", "结论"), rubric.SUMMARY
                    )
                )
            )
    print("remaining", len(children))


def finish(room, obj, rows, seen):
    need(set(rows) == set(seen), "Incomplete")
    by_run = {
        rows[i]["run"]: {
            k: seen[i][k] for k in ("checks", "wrong_model", "unfounded", "guess", "evidence")
        }
        for i in rows
    }
    forms = {}
    for name, source in obj["sources"]:
        dest = copy.deepcopy(source)
        dest["reviewer"] = obj["reviewer"]
        for r in dest["rows"]:
            if r["status"] != "missing":
                r.update(by_run[r["run"]])
        rubric._review(source, dest)
        forms[name] = dest
    out = room / "returned"
    out.mkdir(mode=0o700, exist_ok=False)
    manifest = {k: write(out / k, v) for k, v in forms.items()}
    sha = write(room / "sealed.json", manifest)
    print(json.dumps({"rows_reviewed": len(seen), "files": len(forms), "manifest": sha}))


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("room", type=Path)
    modes = p.add_subparsers(dest="mode", required=True)
    st = modes.add_parser("stage")
    st.add_argument("packets", type=Path)
    st.add_argument("brief", type=Path)
    st.add_argument("alias")
    st.add_argument("--third", action="store_true")
    view = modes.add_parser("read")
    view.add_argument("count", type=int, default=3, nargs="?")
    for s in ("put", "status", "finish"):
        modes.add_parser(s)
    a = p.parse_args()
    if a.mode == "stage":
        return stage(a.room, a.packets, a.brief, a.alias, a.third)
    obj, rows = get(a.room)
    seen = notes(a.room, rows)
    if a.mode == "put":
        submit(a.room, rows, seen)
    elif a.mode == "read":
        display(obj, rows, seen, a.count)
    elif a.mode == "finish":
        finish(a.room, obj, rows, seen)
    else:
        print(json.dumps({"filled": len(seen), "due": len(rows) - len(seen)}))


if __name__ == "__main__":
    main()
