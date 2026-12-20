"""Use the anonymous interface on synthetic material, without any trial answers."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tests.test_trial_review_stats import synthetic_inputs
from tools import trial_ballots as desk
from tools import trial_packets as packets
from tools import trial_review as review


class Ballots(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.briefs = self.root / "brief"
        self.packets = self.root / "packets"
        self.briefs.mkdir()
        self.packets.mkdir()
        self.data = synthetic_inputs()
        plan = self.data["plan"]
        self.mapping = review.registry(plan, {a["id"] for a in plan})
        self.blank = review.prepare(self.mapping, self.data["receipts"])
        self.forms = packets.split(self.blank, 12)
        for name, value in self.forms.items():
            packets._write(self.packets / name, value)
        pins, self.opening, self.references = {}, {}, {}
        for key in set(self.mapping.values()):
            question = {
                "id": key,
                "prompt": "Synthetic\u001b[31m",
                "fields": ["n"],
                "claims": ["prop1", "prop2"],
            }
            conditions = ["one", "two", "three"]
            self.opening[f"opening/questions/{key}.json"] = desk.encode(question)
            self.references[key] = {"assumptions": conditions, "answer": "private-marker"}
            text = json.dumps(
                question | {"criteria": conditions}, ensure_ascii=False, separators=(",", ":")
            )
            pins[key] = desk.write(self.briefs / (key + ".json"), text.encode())
        self.enterContext(patch.object(desk, "BRIEF_PIN", review.digest(pins)))

    def test_briefs_match_only_the_five_issued_fields(self):
        desk.verify_opening(self.opening, self.references)
        key = next(iter(self.references))
        self.references[key]["assumptions"].reverse()
        with self.assertRaisesRegex(ValueError, "Opened reviewer material changed"):
            desk.verify_opening(self.opening, self.references)
        path = self.briefs / (key + ".json")
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "Brief projection changed"):
            desk.stage(self.root / "x", self.packets, self.briefs, "reader")
        self.assertFalse((self.root / "x").exists())

    def test_cannot_issue_a_prefilled_packet(self):
        first = min(self.forms)
        self.forms[first]["rows"][0]["guess"] = "B"
        (self.packets / first).write_bytes(desk.encode(self.forms[first]))
        with self.assertRaisesRegex(ValueError, "Wrong blank row"):
            desk.stage(self.root / "x", self.packets, self.briefs, "reader")

    def test_cannot_omit_or_overwrite_a_judgment(self):
        room = self.root / "x"
        desk.stage(room, self.packets, self.briefs, "reader")
        obj, rows = desk.get(room)
        i = min(rows)
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            desk.finish(room, obj, rows, {})
        for bad in (f"{i} 111 - note", "0 11100 A note", f"{i} 11100 -", f"{i} 11000 D note"):
            with patch.object(sys, "stdin", io.StringIO(bad)), self.assertRaises(ValueError):
                desk.submit(room, rows, {})
        self.assertEqual(desk.notes(room, rows), {})
        line = f"{i} 11001 - synthetic"
        with patch.object(sys, "stdin", io.StringIO(line)):
            desk.submit(room, rows, {})
        saved = desk.notes(room, rows)
        self.assertIsNone(saved[i]["guess"])
        self.assertEqual(saved[i]["checks"], [True, True, False])
        self.assertTrue(saved[i]["unfounded"])
        with patch.object(sys, "stdin", io.StringIO(line)), self.assertRaises(ValueError):
            desk.submit(room, rows, saved)
        note = next((room / "notes").iterdir())
        note.write_bytes(note.read_bytes() + b"\n")
        with self.assertRaises(ValueError):
            desk.notes(room, rows)

    def _return_form(self, alias, change=False, third=False):
        room = self.root / alias
        inbox = self.root / "remaining.json" if third else self.packets
        desk.stage(room, inbox, self.briefs, alias, third)
        obj, rows = desk.get(room)
        with redirect_stdout(io.StringIO()) as text:
            desk.display(obj, rows, {}, 2)
        self.assertIn("Synthetic", text.getvalue())
        for forbidden in ("\x1b", "private-marker", "first-reader", rows[min(rows)]["run"]):
            self.assertNotIn(forbidden, text.getvalue())
        lines = [
            f"{n} " + ("11000 B" if change and n == min(rows) else "11100 -") + " synthetic"
            for n in rows
        ]
        with patch.object(sys, "stdin", io.StringIO("\n".join(lines))):
            desk.submit(room, rows, {})
        desk.finish(room, obj, rows, desk.notes(room, rows))
        hashes = desk.read(room / "sealed.json")
        returns = room / "returned"
        if third:
            self.assertEqual(len(rows), 1)
            return packets._pinned(returns / "third.json", hashes["third.json"])
        output, pins = packets.assemble(self.blank, self.forms, returns)
        self.assertEqual(pins, hashes)
        return output

    def test_two_independent_returns_and_disputed_rows_only(self):
        left = self._return_form("first-reader")
        right = self._return_form("second-reader", change=True)
        _, disputed = review.compare(self.blank, left, right)
        self.assertEqual(len(disputed["rows"]), 1)
        packets._write(self.root / "remaining.json", disputed)
        deciding = self._return_form("arbiter", third=True)
        merged, _ = review.merge(
            self.mapping, self.data["receipts"], left, right, self.data["audits"], deciding
        )
        self.assertEqual(len(merged), 2160)
