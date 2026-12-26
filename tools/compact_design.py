"""Reconstruct the two-stage, public-item EconSpec follow-up without running submissions."""

import argparse
import csv
import hashlib
import io
import json
import re
import zipfile
from collections import Counter, defaultdict
from itertools import permutations
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "docs/evidence/protocol-v2"
SOURCES = {
    "exhibits/sessions.csv": "d10b06526609b0f5030d95e3dcd26a413fbe45f4dd57afe23159d512e1c02937",
    "replication.zip": "c190da2316e8b04228dcfa58004b33f9fa129d5dd151d7ef48d976e2440a2959",
    "commitments.json": "94384fe44c0f8793496320e00f76af26c9cca8e8c9045f67bd83be97afbff295",
}
SEED = "EconSpec compact study v1"
OLD_PREFIX = "EconSpec v3.1.0 regression | "
OLD_IDS = "aee506f173ff4e3a658d335bd361b06873981d3af363cd35bf92edc62bdc5621"
STRATA = {"complete": (24, 10), "incomplete": (12, 5), "unsupported": (12, 5)}
ARMS = {"dev": "BC", "holdout": "ABC"}
SYSTEMS = ("S1", "S2")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(obj):
    raw = json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return _sha(raw.encode())


def _rank(*labels):
    return _sha("|".join((SEED, *labels)).encode("ascii"))


def _checked(name):
    data = (SOURCE / name).read_bytes()
    if _sha(data) != SOURCES[name]:
        raise ValueError(f"Unexpected SHA-256 for {name}")
    return data


def _index(csv_bytes):
    """Project only item ID, stratum and family number before either draw."""
    rows = csv.reader(io.StringIO(csv_bytes.decode("utf-8")), strict=True)
    header = next(rows)
    columns = [header.index(k) for k in ("id", "stratum", "family_no")]
    labels = {}
    counts = Counter()
    for row in rows:
        uid, kind, number = (row[i] for i in columns)
        group = kind, int(number)
        if not re.fullmatch("H[0-9a-f]{16}", uid) or labels.setdefault(uid, group) != group:
            raise ValueError(f"Inconsistent item label {uid}")
        counts[uid] += 1
    expected = {
        (kind, number): size
        for kind, (families, size) in STRATA.items()
        for number in range(1, families + 1)
    }
    if Counter(labels.values()) != expected or set(counts.values()) != {6}:
        raise ValueError("Expected six rows per item across the 48 frozen families")
    return labels


def _excluded(labels):
    """Reconstruct the previous regression's 48 per-family plus two global draws."""
    ids = [uid for uid, (kind, _) in labels.items() if kind == "complete"]
    counts = Counter()
    keep, remainder = [], []
    for uid in sorted(ids, key=lambda name: _sha((OLD_PREFIX + name).encode("ascii"))):
        counts[labels[uid]] += 1
        (keep if counts[labels[uid]] <= 2 else remainder).append(uid)
    excluded = set(keep + remainder[:2])
    if digest(sorted(excluded)) != OLD_IDS:
        raise ValueError("Previous regression sample mismatch")
    return excluded


def _draw(labels):
    pool = defaultdict(list)
    for uid in labels.keys() - _excluded(labels):
        pool[labels[uid]].append(uid)
    phases = {phase: {} for phase in ARMS}
    for group, ids in sorted(pool.items()):
        ordered = sorted(ids, key=lambda uid: (_rank("draw", uid), uid))
        if group[0] == "complete":
            phases["dev"][ordered.pop(0)] = group
        phases["holdout"][ordered[0]] = group
    return phases


def _schedule(phase, items):
    """Assign each system equally many of each arm order within each stratum."""
    orders = list(permutations(ARMS[phase]))
    blocks = []
    for system in SYSTEMS:
        for kind in STRATA:
            ids = [uid for uid, group in items.items() if group[0] == kind]
            ids.sort(key=lambda uid: (_rank("order", phase, system, uid), uid))
            if len(ids) % len(orders):
                raise ValueError("Cannot balance all orders in this stratum")
            for i, uid in enumerate(ids):
                blocks.append(
                    (_rank("block", phase, system, uid), system, uid, orders[i % len(orders)])
                )
    return [
        {
            "phase": phase,
            "id": uid,
            "system": system,
            "arm": arm,
            "run": _rank("run", phase, system, uid, arm),
        }
        for _, system, uid, order in sorted(blocks)
        for arm in order
    ]


def _materials(items):
    """Read selected JSON only after the schedule is fixed. Never import archive code."""
    manifest = json.loads(_checked("commitments.json"))
    stamps = {item["id"]: item for item in manifest["items"]}
    questions, key = {}, {}
    with zipfile.ZipFile(io.BytesIO(_checked("replication.zip"))) as archive:
        salts = json.loads(archive.read("opening/salts.json"))
        eligible = json.loads(archive.read("eligible.json"))

        def read(uid, part):
            path = f"{part}s/{uid}.json"
            raw = archive.read("opening/" + path)
            prefix = f"{manifest['schema']}\0{path}\0".encode("ascii")
            if _sha(prefix + bytes.fromhex(salts[path]) + raw) != stamps[uid][part]:
                raise ValueError(f"Commitment mismatch for {path}")
            return json.loads(raw)

        for uid, (kind, number) in sorted(items.items()):
            question = read(uid, "question")
            ref = read(uid, "reference")
            if not (
                set(question) == {"id", "prompt", "fields", "claims"}
                and question["id"] == ref["id"] == uid
                and ref["stratum"] == kind
                and ref["family"] == f"{kind[0]}{number:02d}"
                and len(ref["assumptions"]) == 3
                and eligible[uid] is (ref["family"] in {"c14", "c15"})
            ):
                raise ValueError(f"Inconsistent opening for {uid}")
            questions[uid] = question
            key[uid] = dict(ref, family_no=number, eligible=eligible[uid])
    return questions, key


def build():
    """Return participant questions, separate scoring data, and the locked allocation."""
    phases = _draw(_index(_checked("exhibits/sessions.csv")))
    schedule = [row for phase, items in phases.items() for row in _schedule(phase, items)]
    selected = phases["dev"] | phases["holdout"]
    if len(selected) != 72 or len(schedule) != 384 or len({r["run"] for r in schedule}) != 384:
        raise ValueError("Incomplete or duplicated compact trial")
    questions, key = _materials(selected)
    return {"questions": questions, "key": key, "schedule": schedule}


def manifest(plan):
    result = {"seed": SEED, "excluded_ids_sha256": OLD_IDS, "sources": SOURCES}
    for phase in ARMS:
        rows = [row for row in plan["schedule"] if row["phase"] == phase]
        ids = sorted({row["id"] for row in rows})
        result[phase] = {
            "items": len(ids),
            "sessions": len(rows),
            "strata": dict(Counter(plan["key"][uid]["stratum"] for uid in ids)),
            "eligible_items": sum(plan["key"][uid]["eligible"] for uid in ids),
            "ids_sha256": digest(ids),
            "schedule_sha256": digest(rows),
            "questions_sha256": digest({uid: plan["questions"][uid] for uid in ids}),
            "key_sha256": digest({uid: plan["key"][uid] for uid in ids}),
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--part", choices=("manifest", "schedule", "questions", "key"), default="manifest"
    )
    args = parser.parse_args()
    plan = build()
    out = manifest(plan) if args.part == "manifest" else plan[args.part]
    print(json.dumps(out, ensure_ascii=False, allow_nan=False, indent=2))
