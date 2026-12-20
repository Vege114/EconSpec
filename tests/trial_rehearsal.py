"""Full offline integration check on synthetic data. No API client, workers or private materials.

Opt in from a source tree with python3 -m tests.trial_rehearsal. Temporary
receipts are discarded. The only output is a count of checked synthetic rows.
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tests.test_trial_dispatch import respond
from tests.test_trial_session import call, response
from tools import trial_rerun, trial_review

dispatch = trial_rerun.dispatch
wire = dispatch.wire


def no_access(*args, **kwargs):
    raise AssertionError("Unexpected I/O or duplicate request during synthetic rehearsal")


def fake_reply(raw, timeout):
    request = json.loads(raw)
    if len(request["input"]) == 1:
        body = response(call(), model=request["model"])
        return 200, wire.encode(body)
    return respond(raw, timeout)


def fake_worker(source, *, arm, engine_sha256=None, **options):
    return {
        "status": "ok",
        "stdout": "test",
        "arm": arm,
        "engine_sha256": engine_sha256,
        "source_sha256": wire.digest(source.encode()),
    }


def main():
    design = dispatch.design
    ids = design.item_ids(design.read(design.PUBLIC))
    freeze = design.read(dispatch.FREEZE)
    host = {
        "engine": freeze["git"],
        "python": freeze["python"],
        "wheel_sha256": freeze["wheel_sha256"],
        "engine_tree_sha256": dispatch.TREE,
        "lean": "4.24.0",
        "lean_binary_sha256": "a" * 64,
        "kernel": "synthetic",
        "architecture": "synthetic",
        "macos_build": dispatch.sandbox.BUILD.decode(),
    }
    installs = {"B": "/synthetic/one", "C": "/synthetic/two"}
    probes = {s: {"synthetic": True} for s in design.SYSTEMS}
    with TemporaryDirectory() as temp:
        root = Path(temp)
        path = root / "synthetic"
        flags = root / "synthetic-eligibility.json"
        pin = wire.write(flags, {name: False for name in ids})
        prerequisites = {"eligible.json": pin, "review.json": "b" * 64}
        with (
            patch.object(dispatch, "PRIVATE", root),
            patch.object(wire, "Responses", side_effect=no_access),
            patch.object(dispatch.proof, "check_certificate", side_effect=no_access),
            patch.object(dispatch, "runtime", return_value=host),
            patch.object(dispatch, "_prerequisites", return_value=prerequisites),
            patch.object(dispatch, "dispatch_locks", return_value=dict.fromkeys(ids)),
            patch.object(dispatch, "question", lambda name, locks: dict(dispatch.EXAMPLE, id=name)),
            patch.object(dispatch.sandbox, "run_python", fake_worker),
        ):
            with patch.object(dispatch.os, "urandom", return_value=bytes(range(32))):
                registration = dispatch.prepare(path, installs, "synthetic", probes)
            status = dispatch.collect(path, registration, probes, fake_reply)
            replay = dispatch.collect(path, registration, probes, no_access)
        if status != replay or status["closed"] != 2160 or status["locked"]:
            raise ValueError("Unexpected synthetic collection or restart")
        checked = trial_rerun.rerun(
            path, registration_sha256=registration, eligibility=flags, ledger_tip=status["tip"]
        )
        plan = design.read(path / "allocation.json")
        receipts = [design.read(path / "sessions" / row["run"] / "receipt.json") for row in plan]
        blank = trial_review.prepare(trial_review.registry(plan, ids), receipts)
        if (
            checked["closed"] != 2160
            or checked["pending"]
            or len(blank["rows"]) != 2160
            or any(r["status"] != "solved" or not r["summary"] for r in blank["rows"])
        ):
            raise ValueError("Incomplete synthetic audit or review packet")
        print(json.dumps({"synthetic_only": True, "checked": checked["closed"], "duplicates": 0}))


if __name__ == "__main__":
    main()
