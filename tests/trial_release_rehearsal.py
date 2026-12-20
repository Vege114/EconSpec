"""Optional, fully synthetic end-to-end rehearsal, without a network or user programs.

Run python3 -B -m unittest tests.trial_release_rehearsal. The temporary
commitments, seed, records and all resulting charts are discarded on exit.
"""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests import test_trial_audits as fixtures
from tests import test_trial_rerun as runner
from tests.test_trial_session import message, response
from tools import protocol_v2 as design
from tools import trial_audits as audits
from tools import trial_dispatch as dispatch
from tools import trial_packets as packets
from tools import trial_release as pub
from tools import trial_review as review
from tools import trial_seal as seal
from tools import trial_transport as wire


def fabricate(root):
    manifest = {
        "schema": "econspec.holdout.commitments.v2",
        "algorithm": "sha256",
        "counts": design.COUNTS,
        "families": design.FAMILIES,
        "items": [],
        "artifacts": {},
    }
    opening = root / "opening"
    salts, dispatch_index = {}, {}

    def commit(name, data):
        path = opening / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        salt = (len(salts) + 1).to_bytes(32, "big")
        salts[name] = salt.hex()
        return pub.digest(f"{manifest['schema']}\0{name}\0".encode() + salt + data)

    for name in ("build.py", "audit.py", "handoff.md"):
        manifest["artifacts"][name] = commit(name, b"raise AssertionError('do not execute')\n")
    for layer, size in design.COUNTS.items():
        for i in range(size):
            key = f"H{len(manifest['items']):016x}"
            full = layer == "complete"
            q = {**dispatch.EXAMPLE, "id": key}
            ref = {
                "id": key,
                "family": f"{layer}_{i // design.PER_FAMILY[layer]}",
                "stratum": layer,
                "status": design.EXPECTED[layer],
                "assumptions": ["test one", "test two", "test three"],
                "values": {"x": 2} if full else {},
                "claims": [True, False] if full else [],
                "reasoning": "SYNTHETIC",
                "source": "SYNTHETIC",
                "lean": "SYNTHETIC",
                "questions": ["More information"],
                "limitations": ["Not identifiable"],
            }
            raw = (json.dumps(q, ensure_ascii=False, indent=2) + "\n").encode()
            dispatch_index[key] = pub.digest(raw)
            manifest["items"].append(
                {
                    "id": key,
                    "question": commit(f"questions/{key}.json", raw),
                    "reference": commit(f"references/{key}.json", wire.encode(ref)),
                }
            )
    wire.write(opening / "salts.json", salts)
    wire.write(root / "verify.py", (pub.ROOT / "verify.py").read_bytes())
    return wire.write(root / "commitments.json", manifest), review.digest(dispatch_index)


def clarify(raw, timeout):
    request = json.loads(raw)
    item = json.loads(request["input"][0]["content"])
    answer = {
        **fixtures.synthetic.wire(),
        "id": item["id"],
        "status": "clarify",
        "values": [],
        "claims": [],
        "questions": ["Synthetic condition?"],
        "program": "",
        "replay_instructions": "",
        "independent_method": "",
        "lean_scope": "",
    }
    return 200, wire.encode(response(message(json.dumps(answer)), model=request["model"]))


class Rehearsal(unittest.TestCase):
    def setup_study(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(wire.os, "fsync", return_value=None))
        self.enterContext(patch.object(wire, "Responses", side_effect=AssertionError("no service")))
        self.enterContext(
            patch.object(
                dispatch,
                "EXAMPLE",
                {
                    "id": "public_dry_run",
                    "prompt": "合成例题",
                    "fields": ["x"],
                    "claims": ["test", "test2"],
                },
            )
        )
        committed, index = fabricate(root)
        theorem = wire.write(root / "theorem.json", {"synthetic": True})
        five = wire.write(root / "disputed.json", [f"H{i:016x}" for i in range(5)])
        self.enterContext(patch.object(pub, "ROOT", root))
        self.enterContext(patch.object(pub, "DISPUTED", five))
        self.enterContext(patch.object(design, "PUBLIC", root / "commitments.json"))
        self.enterContext(patch.object(dispatch, "COMMITMENTS", committed))
        self.enterContext(patch.object(dispatch, "LOCKED", index))
        registration = dispatch.registration

        def fixture_registration(*args):
            data = registration(*args)
            data["eligibility"]["review.json"] = theorem
            return data

        study = runner.RerunTests()
        self.addCleanup(study.doCleanups)
        with patch.object(dispatch, "registration", fixture_registration):
            study.setUp()
        self.enterContext(patch.object(pub, "REGISTRATION", study.expected))
        wire.write(root / "registration.json", (study.study / "registration.json").read_bytes())
        study.worker.side_effect = fixtures._simulate
        with (
            closing(sqlite3.connect(study.study / "ledger.sqlite")) as db,
            patch.object(study.ledger, "_transaction", side_effect=lambda: nullcontext(db)),
        ):
            for i in range(3):
                study.deliver(i, fixtures._send)
            with self.assertRaises(RuntimeError):
                study.deliver(3, Mock(side_effect=TimeoutError))
            for i in range(4, len(study.plan)):
                study.deliver(i, clarify)
            db.commit()
        progress = study.rerun()
        self.assertEqual(progress["written"], 2160)
        study.blocked.assert_not_called()
        return root, study, progress["ledger_tip"]

    def test_from_unfinished_key_to_rebuilt_exhibits(self):
        root, study, tip = self.setup_study()
        args = {
            "study": study.study,
            "reports": study.output,
            "registration_sha256": study.expected,
            "eligibility": study.flags,
            "ledger_tip": tip,
        }
        prep = audits.prepare(**args, output=root / "draft")
        index = seal.read(root / "draft/originals.json")
        findings = seal.read(root / "draft/findings.json")
        findings["reviewer"] = "mock_auditor"
        for row, original in zip(findings["rows"], index["rows"], strict=True):
            fixtures._decide(row, original)
        pin = wire.write(root / "findings.json", findings)
        result = audits.export(
            **args,
            output=root / "audit",
            findings=root / "findings.json",
            batch_sha256=prep["batch_sha256"],
            findings_sha256=pin,
        )
        audit_rows = seal.read(root / "audit/audits.json")
        receipts = [seal.read(study.sessions / row["run"] / "receipt.json") for row in study.plan]
        receipts.sort(key=lambda row: row["run"])
        mapping = review.registry(study.plan, {row["id"] for row in study.plan})
        form = review.prepare(mapping, receipts)
        first, second = (fixtures._review(form, who) for who in ("mock_one", "mock_two"))
        next(row for row in second["rows"] if row["status"] != "missing")["checks"][1] = False
        _, disputed = review.compare(form, first, second)
        third = fixtures._review(disputed, "mock_three")
        merged, agreement = review.merge(mapping, receipts, first, second, audit_rows, third)
        review.write_new(root / "merged", {"reviewed.json": merged, "agreement.json": agreement})
        review.write_new(root / "joined", {"first.json": first, "second.json": second})
        review.write_new(
            root / "forms",
            {
                "changes.json": {
                    "schema": packets.SCHEMA,
                    "raw_batch": form["batch"],
                    "archivist": "mock",
                    "reviewed_all": True,
                    "changes": [],
                },
                "receipts.json": receipts,
            },
        )
        wire.write(root / "third.json", third)
        wire.write(root / "deviations.json", {"synthetic": True})
        options = SimpleNamespace(
            study=study.study,
            eligibility=study.flags,
            reports=study.output,
            forms=root / "forms",
            joined=root / "joined",
            third=root / "third.json",
            merged=root / "merged",
            audit=root / "audit",
            findings=root / "findings.json",
            deviations=root / "deviations.json",
            output=root / "sealed",
            ledger_tip=tip,
            audit_manifest_sha256=result["manifest_sha256"],
        )
        before = seal.lock(options)
        args = SimpleNamespace(
            sealed=options.output,
            lock=options.output / "blind-lock.json",
            lock_sha256=before["blind_lock_sha256"],
            opening=root / "opening",
            seed=study.study / "seed.bin",
            eligibility=study.flags,
            theorem_review=root / "theorem.json",
            disputed_ids=root / "disputed.json",
            output=root / "packed",
        )
        after = seal.pack(args)
        bundle = args.output / "replication.zip"
        info = pub.reproduce(bundle, after["archive_sha256"], args.lock, output=root / "rebuilt")
        self.assertEqual(info["sessions"], 2160)
        self.assertTrue((root / "rebuilt/contrasts.svg").is_file())
        self.assertTrue((root / "rebuilt/sensitivity.csv").is_file())
        self.assertTrue((root / "rebuilt/review-agreement.csv").is_file())
        self.assertEqual(seal.read(root / "rebuilt/reviewed.json"), merged)
        study.blocked.assert_not_called()
