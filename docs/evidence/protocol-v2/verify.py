"""Verify revealed materials without importing submissions or the private reference program."""

import argparse
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

SCHEMA = "econspec.holdout.commitments.v2"
FAMILIES = {"complete": 24, "incomplete": 12, "unsupported": 12}
COUNTS = {"complete": 240, "incomplete": 60, "unsupported": 60}
STATUS = {"complete": "solved", "incomplete": "clarify", "unsupported": "unsupported"}
ARTIFACTS = ("build.py", "audit.py", "handoff.md")


def _require(ok, name):
    if not ok:
        raise ValueError(f"Holdout verification failed at {name}")


def _read(path):
    _require(path.is_file() and not path.is_symlink(), path.name)
    return path.read_bytes()


def _unique(pairs):
    data = dict(pairs)
    _require(len(data) == len(pairs), "duplicate JSON key")
    return data


def _json(raw):
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    _require(isinstance(data, dict), "JSON object")
    return data


def _hex(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def _texts(items, n=None):
    return (
        isinstance(items, list)
        and (n is None or len(items) == n)
        and all(isinstance(value, str) and value.strip() for value in items)
    )


def _validate(question, reference, key):
    _require(question.get("id") == key == reference.get("id"), key)
    _require(_texts([question.get("prompt")]), key)
    layer = reference.get("stratum")
    _require(isinstance(layer, str) and layer in STATUS, key)
    _require(reference.get("status") == STATUS[layer], key)
    _require(_texts([reference.get(k) for k in ("family", "reasoning", "lean", "source")]), key)
    _require(_texts(reference.get("assumptions"), 3), key)
    fields = question.get("fields")
    values = reference.get("values")
    _require(_texts(fields) and isinstance(values, dict), key)
    _require(fields and len(set(fields)) == len(fields) and _texts(question.get("claims"), 2), key)
    q = reference.get("questions")
    limits = reference.get("limitations")
    _require(_texts(q) and _texts(limits), key)
    claims = reference.get("claims")
    if layer == "complete":
        _require(set(fields) == values.keys(), key)
        _require(
            isinstance(claims, list)
            and len(claims) == 2
            and all(type(item) is bool for item in claims)
            and sum(claims) == 1,
            key,
        )
        for x in values.values():
            _require(type(x) in (int, float) and math.isfinite(x), key)
    else:
        _require(not values and claims == [], key)
        _require(bool(q if layer == "incomplete" else limits), key)
    return layer, reference["family"]


def verify(directory: Path, manifest: Path | None = None) -> dict[str, dict]:
    """Return references indexed by anonymous ID only after every commitment is checked."""
    folder = Path(directory)
    doc = _json(_read(Path(manifest) if manifest else Path(__file__).with_name("commitments.json")))
    _require(doc.get("schema") == SCHEMA and doc.get("algorithm") == "sha256", "schema")
    _require(doc.get("families") == FAMILIES and doc.get("counts") == COUNTS, "design")
    artifacts = doc.get("artifacts")
    _require(isinstance(artifacts, dict) and artifacts.keys() == set(ARTIFACTS), "artifacts")
    items = doc.get("items")
    _require(isinstance(items, list) and len(items) == sum(COUNTS.values()), "sample")
    for sub in ("questions", "references"):
        _require(not (folder / sub).is_symlink(), sub)
    salts = _json(_read(folder / "salts.json"))
    _require(all(map(_hex, salts.values())), "salt format")
    _require(len(salts) == len(set(salts.values())) == 2 * len(items) + len(artifacts), "salts")

    def checked(name, expected):
        _require(name in salts and _hex(expected), name)
        data = _read(folder / name)
        prefix = f"{SCHEMA}\0{name}\0".encode("ascii")
        digest = hashlib.sha256(prefix + bytes.fromhex(salts[name]) + data).hexdigest()
        _require(digest == expected, name)
        return data

    for name, expected in artifacts.items():
        checked(name, expected)
    references = {}
    families = {layer: Counter() for layer in FAMILIES}
    for item in items:
        _require(isinstance(item, dict) and item.keys() == {"id", "question", "reference"}, "item")
        key = item["id"]
        _require(isinstance(key, str) and re.fullmatch("H[0-9a-f]{16}", key), "id")
        _require(key not in references, key)
        q = _json(checked(f"questions/{key}.json", item["question"]))
        r = _json(checked(f"references/{key}.json", item["reference"]))
        layer, family = _validate(q, r, key)
        families[layer][family] += 1
        references[key] = r
    for layer, counts in families.items():
        _require(len(counts) == FAMILIES[layer], layer)
        _require(set(counts.values()) == {COUNTS[layer] // FAMILIES[layer]}, layer)
    _require(len(set().union(*families.values())) == sum(FAMILIES.values()), "family overlap")
    for name in ("questions", "references"):
        sub = folder / name
        _require({p.name for p in sub.iterdir()} == {f"{k}.json" for k in references}, name)
    return references


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Root of the disclosed study materials")
    verified = verify(parser.parse_args().directory)
    print(f"Verified {len(verified)} question/reference pairs and {len(ARTIFACTS)} artifacts.")
