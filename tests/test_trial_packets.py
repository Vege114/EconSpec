"""Synthetic only. Stub the verifier's registration and delivery checks, never its workers."""

import io
import json
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from tools import trial_packets as packets

review = packets.review
wire = packets.wire
TIP = "b" * 64
PROGRESS = {"scheduled": 2160, "closed": 2160, "pending": 0, "ledger_tip": TIP}
SECRET = "ARCHIVE_ONLY"
MISTAKE = "约束为 2 + 2 = 5。"


def dump(path, obj):
    raw = wire.encode(obj)
    path.write_bytes(raw)
    return wire.digest(raw)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def fixture(root):
    """Make all 360 x 2 x 3 cells without a commitment, prompt, provider or real answer."""
    root.mkdir()
    (root / "sessions").mkdir()
    allocation = []
    for n in range(360):
        name = f"H{n:016x}"
        for system in ("S2", "S1"):
            for arm in "CBA":
                run = wire.digest(f"synthetic/{name}/{system}/{arm}".encode())
                allocation.append({"run": run, "id": name, "system": system, "arm": arm})
                status = {"A": "timeout", "B": "invalid", "C": "submitted"}[arm]
                row = {
                    "run": run,
                    "receipt_status": status,
                    "received_at": "2026-01-01T00:00:00+00:00",
                    "source_sha256": "c" * 64,
                    "answer": None,
                    "summary": None,
                    "error": SECRET,
                }
                if status == "submitted":
                    row["answer"] = {
                        "id": name,
                        "status": "solved" if system == "S1" else "abstain",
                        "assumptions": [SECRET + " Original Python answer"],
                    }
                    row["summary"] = dict.fromkeys(review.SUMMARY, "只涉及一户。")
                    row["needs_redaction"] = len(allocation) == 1
                    row["submission_sha256"] = "e" * 64
                    if row["needs_redaction"]:
                        row["summary"]["constraints"] = "Python。" + MISTAKE
                folder = root / "sessions" / run
                folder.mkdir()
                dump(folder / "receipt.json", row)
    allocation_sha = dump(root / "allocation.json", allocation)
    flag_sha = dump(root.parent / "eligible.json", {a["id"]: False for a in allocation})
    return dump(
        root / "registration.json",
        {
            "schedule": {"schedule_sha256": allocation_sha},
            "eligibility": {"eligible.json": flag_sha},
        },
    )


def vote(form, who):
    returned = deepcopy(form)
    returned["reviewer"] = who
    returned["rows"].reverse()
    for row in returned["rows"]:
        if row["status"] != "missing":
            row.update(
                checks=[True, who == "R1", False],
                wrong_model=False,
                unfounded=True,
                evidence="参见约束栏。保留原文。 " + row["run"][:5],
                guess="B" if who == "R2" else None,
            )
    return returned


class PacketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.study = cls.root / "study"
        cls.raw = cls.root / "raw"
        cls.prepared = cls.root / "prepared"
        cls.edits = cls.root / "edits.json"
        cls.first = cls.root / "r1"
        cls.second = cls.root / "r2"
        cls.registration = fixture(cls.study)
        cls.args = {
            "registration_sha256": cls.registration,
            "ledger_tip": TIP,
            "eligibility": cls.root / "eligible.json",
        }
        plan = read(cls.study / "allocation.json")
        audit = {
            "summary": {"tip": TIP},
            "sessions": [
                {
                    "state": read(cls.study / "sessions" / a["run"] / "receipt.json")[
                        "receipt_status"
                    ]
                }
                for a in plan
            ],
        }
        registration = (plan, read(cls.args["eligibility"]), {}, audit, set())
        verifier = packets.rerun
        with (
            patch.object(verifier, "_registered", return_value=registration),
            patch.object(verifier, "_delivery", return_value=({}, None)) as delivery,
            patch.object(verifier, "_independent", side_effect=AssertionError("no execution")),
            patch.object(verifier, "rerun", wraps=verifier.rerun) as check,
        ):
            result = packets.extract(cls.study, **cls.args, output=cls.raw)
            check.assert_called_once_with(cls.study, **cls.args, output=None)
            assert delivery.call_count == 2160
        cls.source_pin = result["source_sha256"]
        cls.log = read(cls.raw / "changes.template.json")
        cls.log.update(archivist="Archivist", reviewed_all=True)
        cls.log["changes"][0].update(
            after=MISTAKE, reason="移除工具名称", evidence="首份交付的约束栏，保留算式原文。"
        )
        dump(cls.edits, cls.log)
        result = packets.prepare(
            cls.raw,
            cls.edits,
            source_sha256=cls.source_pin,
            items_per_packet=17,
            output=cls.prepared,
        )
        cls.pin = result["prepared_sha256"]
        cls.blank = read(cls.prepared / "blind.json")
        cls.parts = packets.split(cls.blank, 17)
        for folder, alias in ((cls.first, "R1"), (cls.second, "R2")):
            folder.mkdir()
            for name, form in cls.parts.items():
                dump(folder / name, vote(form, alias))

    def test_raw_receipts_and_blind_projection(self):
        raw = read(self.raw / "original.json")
        source = read(self.raw / "seal.json")
        before = {r["run"]: r for r in raw}
        self.assertEqual(len(before), 2160)
        self.assertEqual(source["raw_batch"], review.digest(before))
        self.assertEqual(len(source["flagged"]), 1)
        self.assertEqual(wire.digest((self.raw / "seal.json").read_bytes()), self.source_pin)
        case = self.log["changes"][0]["run"]
        self.assertEqual(before[case], read(self.study / "sessions" / case / "receipt.json"))
        self.assertEqual(before[case]["summary"]["constraints"], "Python。" + MISTAKE)
        before[case]["summary"]["constraints"] = MISTAKE
        clean = read(self.prepared / "receipts.json")
        self.assertEqual(clean, raw)  # The single manual field is the only difference.
        self.assertEqual(self.blank, review.prepare(source["items"], clean))
        self.assertNotEqual(self.blank["batch"], source["raw_batch"])
        self.assertEqual(read(self.prepared / "changes.json"), self.log)
        self.assertEqual(
            Counter(r["status"] for r in self.blank["rows"]),
            {"missing": 1440, "solved": 360, "abstain": 360},
        )
        for secret in (SECRET, "S1", "S2", "Python", "sha256", "Archivist", "received_at", "arm"):
            self.assertNotIn(secret, json.dumps(self.blank))

    def test_integrity_before_extraction_and_no_partial_output(self):
        dest = self.root / "bad-snapshot"
        path = self.study / "sessions" / self.log["changes"][0]["run"] / "receipt.json"
        raw = path.read_bytes()

        def drift(*args, **kwargs):
            path.write_bytes(raw + b" ")
            return PROGRESS

        for change in ({"registration_sha256": "0" * 64}, {"ledger_tip": ""}):
            with self.assertRaises(ValueError):
                packets.extract(self.study, **{**self.args, **change}, output=dest)
        for progress in (
            dict(PROGRESS, pending=1, closed=2159),
            dict(PROGRESS, ledger_tip="f" * 64),
        ):
            with (
                patch.object(packets.rerun, "rerun", return_value=progress),
                self.assertRaises(ValueError),
            ):
                packets.extract(self.study, **self.args, output=dest)
        try:
            with (
                patch.object(packets.rerun, "rerun", side_effect=drift),
                self.assertRaisesRegex(ValueError, "seal"),
            ):
                packets.extract(self.study, **self.args, output=dest)
        finally:
            path.write_bytes(raw)
        self.assertFalse(dest.exists())
        with self.assertRaises(ValueError):
            packets.extract(self.study, **self.args, output=self.study / "hidden")

    def test_source_and_eligibility_are_pinned_before_release(self):
        dest = self.root / "wrong-source"
        different = self.root / "other-eligibility.json"
        dump(different, {})
        with (
            patch.object(packets.rerun, "rerun", return_value=PROGRESS),
            self.assertRaisesRegex(ValueError, "seal"),
        ):
            packets.extract(self.study, **{**self.args, "eligibility": different}, output=dest)
        with self.assertRaisesRegex(ValueError, "seal"):
            packets.prepare(self.raw, self.edits, source_sha256=TIP, output=dest)
        for filename in ("original.json", "changes.template.json"):
            path = self.raw / filename
            raw = path.read_bytes()
            try:
                path.write_bytes(raw + b" ")
                with self.assertRaisesRegex(ValueError, "seal"):
                    packets.prepare(
                        self.raw, self.edits, source_sha256=self.source_pin, output=dest
                    )
            finally:
                path.write_bytes(raw)
        self.assertFalse(dest.exists())

    def test_screening_reports_but_never_rewrites(self):
        for fragment in (
            "甲使用Ｐｙｔｈｏｎ",
            "EconSpec",
            "Lean 4",
            "系统 S2",
            "第三方 C 组",
            "group: A",
            "使用 manual(path)",
            "运行 export_experiment",
            "GPT-6",
            "print(x)",
            "耗时 45 秒",
            "foo@example.com",
            "~/folder/data",
            "/var/tmp/data",
            "../case/answer",
            r"C:\Users\name",
            "https://example.test",
            "a" * 64,
            "Pyt\u200bhon",
        ):
            with self.subTest(fragment=fragment):
                self.assertTrue(packets.signals(fragment))
        self.assertFalse(packets.signals("c₁+c₂/3 ≤ x。 " + MISTAKE))

    def test_require_human_log_for_every_edited_cell(self):
        run = self.log["changes"][0]["run"]
        row = read(self.study / "sessions" / run / "receipt.json")
        other = "7" * 64
        missing = {"run": other, "receipt_status": "invalid", "answer": None, "summary": None}
        mapping = {run: "item", other: "item"}
        batch = review.digest({run: row, other: missing})
        log = dict(self.log, raw_batch=batch)
        edit = log["changes"][0]
        changes = [
            dict(log, reviewed_all=False),
            dict(log, raw_batch=TIP),
            dict(log, changes=[]),
            dict(log, changes=[edit, edit]),
            dict(log, answer=None),
        ]
        for diff in (
            {"before": "different"},
            {"reason": " "},
            {"evidence": ""},
            {"after": " "},
            {"run": other},
            {"run": "0" * 64},
            {"field": "answer"},
            {"status": "solved"},
            {"after": "arm C"},
            {"after": edit["before"]},
            {"after": "来源 /tmp/model"},
        ):
            changes.append(dict(log, changes=[{**edit, **diff}]))
        for invalid in changes:
            with self.assertRaises(ValueError):
                packets.redact([row, missing], mapping, invalid, batch)
        self.assertEqual(row["summary"]["constraints"], edit["before"])
        empty = dict(log, raw_batch=review.digest({other: missing}), changes=[])
        result = packets.redact([missing], {other: "item"}, empty, empty["raw_batch"])
        self.assertEqual(result, [missing])

    def test_packets_balanced_by_question_with_all_six_rows(self):
        self.assertEqual(len(self.parts), 22)
        lengths = []
        seen = set()
        for name, part in self.parts.items():
            self.assertEqual(read(self.prepared / "packets" / name), part)
            self.assertEqual(set(part), {"schema", "batch", "reviewer", "rows"})
            self.assertEqual(part["reviewer"], "")
            counts = Counter(r["id"] for r in part["rows"])
            self.assertEqual(set(counts.values()), {6})
            self.assertFalse(seen.intersection(counts))
            seen.update(counts)
            lengths.append(len(counts))
        self.assertEqual(len(seen), 360)
        self.assertEqual((min(lengths), max(lengths)), (16, 17))
        self.assertEqual(len(packets.split(self.blank, 1)), 360)
        self.assertEqual(len(packets.split(self.blank, 360)), 1)
        for size in (0, -1, True, 361, 1.5):
            with self.assertRaises(ValueError):
                packets.split(self.blank, size)

    def test_disjoint_reviews_roundtrip_to_original_comparator(self):
        out = self.root / "combined"
        packets.join(self.prepared, self.first, self.second, prepared_sha256=self.pin, output=out)
        left, right = read(out / "first.json"), read(out / "second.json")
        for full, alias in ((left, "R1"), (right, "R2")):
            expected = vote(self.blank, alias)
            expected["rows"].reverse()
            self.assertEqual(full, expected)
        stats, disputes = review.compare(self.blank, left, right)
        self.assertEqual(stats["missing"], 1440)
        self.assertEqual(len(disputes["rows"]), 720)
        self.assertTrue(all(r["checks"] == [None] * 3 for r in disputes["rows"]))
        with self.assertRaises(ValueError):
            packets.join(
                self.prepared, self.first, self.second, prepared_sha256=self.pin, output=out
            )

    def test_cannot_swap_duplicate_omit_or_modify_review_material(self):
        name, other = list(self.parts)[:2]
        path = self.first / name
        raw = path.read_bytes()
        valid = read(path)
        present = next(r for r in valid["rows"] if r["status"] != "missing")
        absent = next(r for r in valid["rows"] if r["status"] == "missing")

        def changed(row, **fields):
            rows = [{**r, **fields} if r is row else r for r in valid["rows"]]
            return dict(valid, rows=rows)

        damaged = [
            dict(valid, batch=TIP),
            dict(valid, reviewer="Other"),
            dict(valid, extra=True),
            dict(valid, rows=valid["rows"][1:]),
            dict(valid, rows=valid["rows"] + [present]),
            read(self.first / other),
            changed(present, summary={}),
            changed(present, id="x"),
            changed(present, checks=[True, 1, False]),
            changed(present, evidence=""),
            changed(absent, evidence="no score"),
            changed(absent, checks=[True] * 3),
        ]
        try:
            for bad in damaged:
                dump(path, bad)
                with self.assertRaises(ValueError):
                    packets.assemble(self.blank, self.parts, self.first)
            path.write_bytes(b'{"reviewer":"Other",' + raw[1:])
            with self.assertRaises(ValueError):
                packets.assemble(self.blank, self.parts, self.first)
            path.unlink()
            with self.assertRaises(ValueError):
                packets.assemble(self.blank, self.parts, self.first)
            path.symlink_to(self.second / name)
            with self.assertRaises(ValueError):
                packets.assemble(self.blank, self.parts, self.first)
        finally:
            path.unlink(missing_ok=True)
            path.write_bytes(raw)

    def test_distinct_people_and_lock_checks_before_join(self):
        out = self.root / "rejected"
        with self.assertRaises(ValueError):
            packets.join(
                self.prepared, self.first, self.first, prepared_sha256=self.pin, output=out
            )
        with self.assertRaises(ValueError):
            packets.join(self.prepared, self.first, self.second, prepared_sha256=TIP, output=out)
        for alias in ("r1", "ARCHIVIST"):
            folder = self.root / ("copy-" + alias)
            folder.mkdir()
            for name, part in self.parts.items():
                dump(folder / name, vote(part, alias))
            with self.assertRaisesRegex(ValueError, "distinct"):
                packets.join(
                    self.prepared, self.first, folder, prepared_sha256=self.pin, output=out
                )
        for path in (
            self.prepared / "blind.json",
            self.prepared / "receipts.json",
            self.prepared / "changes.json",
            self.prepared / "packets" / next(iter(self.parts)),
        ):
            raw = path.read_bytes()
            try:
                path.write_bytes(raw + b" ")
                with self.assertRaisesRegex(ValueError, "seal"):
                    packets.join(
                        self.prepared, self.first, self.second, prepared_sha256=self.pin, output=out
                    )
            finally:
                path.write_bytes(raw)
        self.assertFalse(out.exists())

    def test_cli_does_not_print_upstream_payloads(self):
        stream = io.StringIO()
        with (
            patch.object(packets.rerun, "rerun", side_effect=ValueError(SECRET)),
            redirect_stderr(stream),
            self.assertRaises(SystemExit) as exc,
        ):
            packets.main(
                [
                    "extract",
                    str(self.study),
                    "--registration-sha256",
                    self.registration,
                    "--eligibility",
                    str(self.root / "eligible.json"),
                    "--ledger-tip",
                    TIP,
                    "--output",
                    str(self.root / "not-created"),
                ]
            )
        self.assertEqual(exc.exception.code, 2)
        self.assertNotIn(SECRET, stream.getvalue())
        self.assertFalse((self.root / "not-created").exists())


if __name__ == "__main__":
    unittest.main()
