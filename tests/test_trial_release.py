"""Offline tamper tests using only a public registration and fabricated replies."""

import json
import stat
import tempfile
import unittest
import warnings
import zipfile
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from tests.test_trial_review import audit
from tests.test_trial_review import review as mark
from tests.test_trial_submission import ITEM, encoded
from tools import protocol_v2 as design
from tools import trial_release as pub
from tools import trial_review as blind
from tools import trial_seal as seal
from tools.trial_transport import encode


class EnvelopeTests(unittest.TestCase):
    def test_public_cost_note_changes_no_observation(self):
        from tests.test_trial_breakdown import synthetic

        result, _, _ = synthetic()
        registered = pub.tables.render(result, synthetic=True)["tables.md"]
        published = pub._measured_cost_labels(registered)
        self.assertNotIn("实付美元", published)
        self.assertNotIn("内核秒", published)
        self.assertIn("未核对实际扣款", published)
        self.assertIn("证书检查秒", published)
        changes = [
            before
            for before, after in zip(registered.splitlines(), published.splitlines(), strict=True)
            if before != after
        ]
        self.assertEqual(len(changes), 3)
        self.assertTrue(changes[0].startswith("每格为中位数"))
        self.assertTrue(all(line.startswith("| 题层 | 系统 | 组 |") for line in changes[1:]))
        with self.assertRaisesRegex(ValueError, "Unexpected registered"):
            pub._measured_cost_labels(published)

    def test_same_item_all_six_first_requests(self):
        plan = design.schedule([ITEM], bytes(32))
        reg = pub.registration()
        question = {
            "id": ITEM,
            "prompt": "合成算例",
            "fields": ["y"],
            "claims": ["第一项", "第二项"],
        }
        copy = (json.dumps(question, indent=2, ensure_ascii=False) + "\n").encode()
        reg["dispatch_index_sha256"] = blind.digest({ITEM: pub.digest(copy)})
        filename = f"opening/questions/{ITEM}.json"
        files = {filename: encode({**question, "ignored": "ignore extra original metadata"})}
        events = []
        for row in plan:
            payload = reg["arms"][row["arm"]]["requests"][row["system"]].copy()
            payload.update(
                input=[
                    {
                        "role": "user",
                        "content": json.dumps(question, ensure_ascii=False, separators=(",", ":")),
                    }
                ],
                max_output_tokens=16384,
                tool_choice="auto",
            )
            events.append(
                {
                    "kind": "reserve",
                    "run": row["run"],
                    "request_sha256": pub.digest(encode(payload)),
                }
            )
        pub.check_questions(files, reg, plan, events + [dict(events[0], request_sha256="0" * 64)])
        with self.assertRaisesRegex(ValueError, "Missing first"):
            pub.check_questions(files, reg, plan, events[1:])
        with self.assertRaisesRegex(ValueError, "Dispatch copy"):
            pub.check_questions({filename: encode({**question, "claims": []})}, reg, plan, events)
        events[1]["request_sha256"] = events[0]["request_sha256"]
        with self.assertRaisesRegex(ValueError, "First request mismatch"):
            pub.check_questions(files, reg, plan, events)

    def test_custody_writes_once_and_projects_no_credentials(self):
        data = {"one": "普通说明".encode(), "sub/two": b"2", "seed.bin": bytes(range(32))}
        seal.screen(data)
        for token in (
            b"Bearer " + b"x" * 24,
            b"encrypted_content",
            b"resp_" + b"3" * 22,
            b"/Users/person",
            b"example@example.com",
            b"OPENAI_API_KEY",
            b"/private/tmp/example",
        ):
            with self.assertRaisesRegex(ValueError, "^Check possible private material in one$"):
                seal.screen({"one": token})
        first = seal.zip_bytes(data)
        self.assertEqual(first, seal.zip_bytes(dict(reversed(data.items()))))
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "first"
            seal.save({"test.zip": first}, output)
            with self.assertRaises(FileExistsError):
                seal.save({"test.zip": b"second"}, output)
            self.assertEqual(pub.unpack(output / "test.zip", pub.digest(first), set(data)), data)

    def test_public_registration_and_member_list(self):
        registered = pub.registration()
        self.assertEqual(registered["sessions"], 2160)
        ids = design.item_ids(design.read(design.PUBLIC))
        names = pub.members(ids)
        self.assertEqual(len(names), 720 + len(pub.BOUND) + len(pub.FIXED))
        self.assertFalse(any("response.bin" in name or "request.json" in name for name in names))

    def test_zip_and_digest(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "sample.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as writer:
                writer.writestr("one", b"payload")
            sha = pub.digest(archive.read_bytes())
            self.assertEqual(pub.unpack(archive, sha, {"one"}), {"one": b"payload"})
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                pub.unpack(archive, "0" * 64, {"one"})
            with self.assertRaisesRegex(ValueError, "inventory"):
                pub.unpack(archive, sha, {"one", "two"})
            with patch.object(pub, "MAX_EXPANDED", 5), self.assertRaises(ValueError):
                pub.unpack(archive, sha, {"one"})
            with patch.object(pub, "MAX_FILE", 5), self.assertRaises(ValueError):
                pub.unpack(archive, sha, {"one"})
            with patch.object(pub, "MAX_ZIP", 5), self.assertRaises(ValueError):
                pub.unpack(archive, sha, {"one"})

    def test_no_extraction_or_ambiguous_files(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "sample.zip"
            link = zipfile.ZipInfo("one")
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            for members in [("../one",), ("one", "one"), (link,)]:
                with zipfile.ZipFile(archive, "w") as writer, warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    for member in members:
                        writer.writestr(member, b"data")
                with self.assertRaises(ValueError):
                    pub.unpack(archive, pub.digest(archive.read_bytes()), {"one"})
                self.assertEqual([archive], list(archive.parent.iterdir()))

    def test_decode_arrays_null_and_reject_ambiguous_json(self):
        self.assertEqual(pub.decode(b"[1,2]"), [1, 2])
        self.assertIsNone(pub.decode(b"null"))
        for raw in (b'{"a":1,"a":1}', b'null, "extra":0', b"[NaN]", b"1e-10000"):
            with self.assertRaises(ValueError):
                pub.decode(raw)

    def test_escaped_private_data_in_nested_or_incomplete_submissions(self):
        def inspect(original):
            seal.screen({"deliveries.json": encode({"run": {"raw_submission": original}})})

        inspect(None)
        inspect(r'{"example":"\u002fmath\u002fvalue"}')
        for original in (
            r'{"example":"\u002fUsers\u002fexample"}',
            r'{"example":"\/home\/example"}',
            r'{"partial":"\u004fPENAI_API_KEY',
            r'{"example":"somebody\u0040example.org"}',
            r'{"example":"\uFF0FUsers\uFF0Fexample"}',
        ):
            with self.assertRaisesRegex(ValueError, "in deliveries.json$"):
                inspect(original)

    def test_locked_hash_of_every_file(self):
        files = dict.fromkeys(pub.BOUND, b"{}")
        lock = {
            "schema": pub.LOCK,
            "registration_sha256": pub.REGISTRATION,
            "ledger_tip": "f" * 64,
            "prepared_sha256": "a" * 64,
            "joined_sha256": "b" * 64,
            "audit_manifest_sha256": "c" * 64,
            "findings_sha256": "d" * 64,
            "raw_batch": "e" * 64,
            "batch": "1" * 64,
            "reviewed_sha256": "2" * 64,
            "agreement_sha256": "3" * 64,
            "files": {name: pub.digest(data) for name, data in files.items()},
        }
        pub.verify_lock(lock, files)
        for bad in ({"extra": "side channel"}, {"prepared_sha256": "missing"}):
            with self.assertRaisesRegex(ValueError, "handoff field"):
                pub.verify_lock(lock | bad, files)
        for name in files:
            with self.assertRaisesRegex(ValueError, "Locked input"):
                pub.verify_lock(lock, {**files, name: b"{}\n"})


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.plan = design.schedule([ITEM], bytes(32))
        self.mapping = blind.registry(self.plan, [ITEM])
        self.deliveries = {
            run: {
                "receipt_status": "submitted",
                "raw_submission": encoded(),
                "received_at": "2026-01-01T00:00:00+00:00",
                "source_sha256": "5" * 64,
                "error": None,
            }
            for run in self.mapping
        }
        keys = sorted(self.mapping)
        self.deliveries[keys[0]].update(receipt_status="timeout", error="deadline")
        self.deliveries[keys[1]].update(
            receipt_status="invalid", error="invalid_json", raw_submission="invalid"
        )
        self.deliveries[keys[2]].update(
            receipt_status="error", error="request_failed", raw_submission=None
        )
        self.deliveries[keys[3]].update(
            receipt_status="invalid", error="refusal", raw_submission=None
        )
        self.run = keys[4]
        self.eligible = {ITEM: False}
        self.raw, self.receipts = pub.raw_receipts(self.mapping, self.deliveries)
        batch = blind.digest(blind.index(self.receipts, self.mapping.keys(), "test"))
        change = {
            "schema": pub.packets.SCHEMA,
            "raw_batch": batch,
            "archivist": "anonymous",
            "reviewed_all": True,
            "changes": [],
        }
        form = blind.prepare(self.mapping, self.receipts)
        first, second = mark(form, "r1"), mark(form, "r2")
        second["rows"][4]["checks"][0] = False
        _, disputed = blind.compare(form, first, second)
        third = mark(disputed, "r3")
        third["rows"][0]["checks"] = [False, False, False]
        audits = [audit(row) for row in self.receipts]
        for entry in audits:
            entry["evidence"] = "auditor=mock_auditor original_sha256=example | mock"
        self.merged, agreement = blind.merge(
            self.mapping, self.receipts, first, second, audits, third
        )
        self.lock = {
            "raw_batch": batch,
            "batch": form["batch"],
            "reviewed_sha256": blind.digest(self.merged),
            "agreement_sha256": blind.digest(agreement),
        }
        self.files = {
            "changes.json": encode(change),
            "deliveries.json": encode(self.deliveries),
            "reviews/first.json": encode(first),
            "reviews/second.json": encode(second),
            "reviews/third.json": encode(third),
            "audits.json": encode(audits),
        }

    def test_first_delivery_is_reparsed_without_running_it(self):
        texts, _, _, _, _, _, rows, agreement = pub.reconstruct(
            self.plan, self.eligible, self.files, self.lock
        )
        self.assertIn("raise RuntimeError", texts[self.run])
        self.assertEqual(rows, self.merged)
        self.assertEqual(rows[4]["checks"], [False, True, True])
        self.assertEqual(agreement["missing"], 4)
        self.assertIsNone(rows[0]["answer"])
        self.assertIsNone(rows[1]["answer"])

    def test_extra_metadata_and_reused_aliases(self):
        original = pub.decode(self.files["reviews/third.json"])
        for extra, reason in (
            ({"reviewer": "MOCK_AUDITOR"}, "Overlapping"),
            ({"reviewer": "Anonymous"}, "Overlapping"),
            ({"extra": "do not publish"}, "Extra review metadata"),
        ):
            self.files["reviews/third.json"] = encode(original | extra)
            with self.assertRaisesRegex(ValueError, reason):
                pub.reconstruct(self.plan, self.eligible, self.files, self.lock)

    def test_reject_missing_or_replaced_originals(self):
        for key, value in (
            ("receipt_status", "invalid"),
            ("raw_submission", None),
            ("raw_submission", encoded(id="wrong")),
            ("unrelated", "not projected"),
        ):
            altered = deepcopy(self.deliveries)
            altered[self.run][key] = value
            with self.assertRaises(ValueError):
                pub.raw_receipts(self.mapping, altered)
        del self.deliveries[self.run]
        with self.assertRaisesRegex(ValueError, "coverage"):
            pub.raw_receipts(self.mapping, self.deliveries)

    def test_raw_and_anonymous_hashes_and_adjudication_cannot_be_swapped(self):
        for key in self.lock:
            with self.assertRaises(ValueError):
                pub.reconstruct(self.plan, self.eligible, self.files, {**self.lock, key: "0" * 64})
        with self.assertRaisesRegex(ValueError, "Eligibility drift"):
            pub.reconstruct(self.plan, {ITEM: True}, self.files, self.lock)
        self.files["reviews/third.json"] = b"null"
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            pub.reconstruct(self.plan, self.eligible, self.files, self.lock)
