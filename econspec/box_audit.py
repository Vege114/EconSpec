"""Gate the secondary integer calculation on a validated numerical record."""

import json
from fractions import Fraction
from itertools import combinations
from math import prod

from . import enclosures
from .controls.rational_enclosures import audit_leaf


def _geometry(region):
    """Recheck relative coverage by volume and disjointness, ignoring split paths."""

    def domain(row):
        return {k: tuple(map(Fraction, v)) for k, v in row["box"].items()}

    def volume(box):
        return prod(hi - lo for lo, hi in box.values())

    root = domain(region)
    boxes = [domain(row) for row in region["leaves"]]
    for box in boxes:
        if box.keys() != root.keys() or not all(
            root[k][0] <= lo < hi <= root[k][1] for k, (lo, hi) in box.items()
        ):
            return False
    if sum(map(volume, boxes)) != volume(root):
        return False
    return all(
        any(a[k][1] <= b[k][0] or b[k][1] <= a[k][0] for k in root)
        for a, b in combinations(boxes, 2)
    )


def audit(spec: dict, certificate: dict) -> dict:
    """Use a second arithmetic path only for validated, canonical inputs."""
    primary = enclosures.verify(spec, certificate)
    failures = []
    checked = skipped = 0
    if not primary["valid"]:
        # Partial results have no stand-alone certificate. Only inspect their
        # determinate subset after reproducing the entire bounded computation.
        partial = False
        if (
            primary["reason"] == "incomplete"
            and isinstance(certificate, dict)
            and certificate.get("status") == "partial"
        ):
            fresh = enclosures.run(spec)
            try:
                partial = json.dumps(certificate, sort_keys=True, allow_nan=False) == json.dumps(
                    fresh, sort_keys=True
                )
            except (ValueError, TypeError, RecursionError):
                pass
            certificate = fresh
        if not partial:
            return {
                "status": "failed",
                "valid": False,
                "checked": 0,
                "skipped": 0,
                "failures": [primary],
            }
    for region in certificate["regions"]:
        if not _geometry(region):
            failures.append({"region": region["id"], "reason": "coverage"})
        for leaf in region["leaves"]:
            if leaf["joint"] is None:
                skipped += 1
                continue
            try:
                audit_leaf(certificate, leaf)
            except (
                ValueError,
                AssertionError,
                ArithmeticError,
                KeyError,
                TypeError,
                IndexError,
            ) as exc:
                failures.append(
                    {
                        "region": region["id"],
                        "path": leaf["path"],
                        "reason": "arithmetic_limit"
                        if isinstance(exc, (ValueError, ArithmeticError))
                        else "unconfirmed_estimate",
                    }
                )
            checked += 1
    status = "failed" if failures else "partial" if skipped or not primary["valid"] else "verified"
    return {
        "status": status,
        "valid": status == "verified",
        "checked": checked,
        "skipped": skipped,
        "failures": failures,
    }
