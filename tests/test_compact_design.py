"""Pin the public compact sample without accessing model credentials or private pilot files."""

import hashlib
import io
import json
import unittest
import zipfile
from collections import Counter
from itertools import groupby, permutations

from tools import compact_design as design


class CompactDesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = design.build()
        cls.labels = design._index(design._checked("exhibits/sessions.csv"))
        cls.schedule = cls.plan["schedule"]
        cls.key = cls.plan["key"]
        cls.groups = {
            phase: {r["id"] for r in cls.schedule if r["phase"] == phase}
            for phase in ("dev", "holdout")
        }

    def test_excluded_questions_match_the_previous_50_item_bundle(self):
        ids = design._excluded(self.labels)
        self.assertEqual(len(ids), 50)
        self.assertTrue(ids.isdisjoint(self.key))
        ordered = sorted(
            ids,
            key=lambda uid: hashlib.sha256(
                ("EconSpec v3.1.0 regression | " + uid).encode()
            ).digest(),
        )
        with zipfile.ZipFile(io.BytesIO(design._checked("replication.zip"))) as archive:
            items = [json.loads(archive.read(f"opening/questions/{uid}.json")) for uid in ordered]
        payload = (json.dumps(items, ensure_ascii=False, indent=2) + "\n").encode()
        self.assertEqual(
            hashlib.sha256(payload).hexdigest(),
            "a02bf410afb3439b68344933be06e1c13abe9ee97ff080fa0bfc2d0288c9d6b5",
        )

    def test_draw_ignores_results_and_input_row_order(self):
        rows = [
            f"{uid},{kind},{number},ignored\n"
            for uid, (kind, number) in reversed(self.labels.items())
            for _ in range(6)
        ]
        header = "id,stratum,family_no,passed\n"
        labels = design._index((header + "".join(rows)).encode())
        self.assertEqual(labels, self.labels)
        phases = design._draw(labels)
        self.assertEqual({k: set(v) for k, v in phases.items()}, self.groups)
        self.assertEqual(
            [r for phase, items in phases.items() for r in design._schedule(phase, items)],
            self.schedule,
        )
        with self.assertRaisesRegex(ValueError, "six rows"):
            design._index((header + "".join(rows[1:])).encode())
        rows[0] = rows[0].split(",")[0] + ",complete,99,ignored\n"
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            design._index((header + "".join(rows)).encode())

    def test_layers_semantic_rubrics_and_eligible_partial_certificates(self):
        self.assertTrue(self.groups["dev"].isdisjoint(self.groups["holdout"]))
        self.assertEqual(set(self.plan["questions"]), set(self.key))
        self.assertEqual(set(self.key), self.groups["dev"] | self.groups["holdout"])
        status = {"complete": "solved", "incomplete": "clarify", "unsupported": "unsupported"}
        for phase, ids in self.groups.items():
            families = {f"c{i:02d}" for i in range(1, 25)}
            if phase == "holdout":
                families.update(f"{c}{i:02d}" for c in "iu" for i in range(1, 13))
            self.assertEqual(Counter(self.key[uid]["family"] for uid in ids), Counter(families))
            self.assertEqual(
                {self.key[uid]["family"] for uid in ids if self.key[uid]["eligible"]},
                {"c14", "c15"},
            )
            self.assertEqual(sum(len(self.key[uid]["values"]) for uid in ids), 220)
            for uid in ids:
                ref, task = self.key[uid], self.plan["questions"][uid]
                self.assertEqual(set(task), {"id", "prompt", "fields", "claims"})
                self.assertEqual((ref["id"], task["id"]), (uid, uid))
                self.assertEqual((ref["stratum"], ref["family_no"]), self.labels[uid])
                self.assertEqual(ref["status"], status[ref["stratum"]])
                self.assertEqual(len(ref["assumptions"]), 3)
                self.assertEqual(len(task["claims"]), 2)
                if ref["status"] == "solved":
                    self.assertEqual(list(ref["values"]), task["fields"])
                    self.assertEqual(sorted(ref["claims"]), [False, True])
                else:
                    self.assertEqual((ref["values"], ref["claims"]), ({}, []))
                    self.assertTrue(
                        ref["questions" if ref["status"] == "clarify" else "limitations"]
                    )

    def test_blocks_orders_and_run_labels(self):
        self.assertEqual(len({r["run"] for r in self.schedule}), 384)
        self.assertEqual([r["phase"] for r in self.schedule], ["dev"] * 96 + ["holdout"] * 288)
        for row in self.schedule:
            self.assertRegex(row["run"], "^[a-f0-9]{64}$")
        orders = Counter()
        blocks = set()
        for block, group in groupby(self.schedule, lambda r: (r["phase"], r["id"], r["system"])):
            self.assertNotIn(block, blocks)
            blocks.add(block)
            phase, uid, system = block
            self.assertIn(system, ("S1", "S2"))
            order = "".join(r["arm"] for r in group)
            self.assertEqual(sorted(order), list("BC" if phase == "dev" else "ABC"))
            orders[phase, self.key[uid]["stratum"], system, order] += 1
        for system in ("S1", "S2"):
            for order in ("BC", "CB"):
                self.assertEqual(orders["dev", "complete", system, order], 12)
            for order in permutations("ABC"):
                for kind, count in (("complete", 4), ("incomplete", 2), ("unsupported", 2)):
                    self.assertEqual(orders["holdout", kind, system, "".join(order)], count)

    def test_seed_and_order_match_frozen_plan(self):
        self.assertEqual(
            design.digest(self.plan),
            "b508d259f082913382b38f8357f355409fc05d65cca8d1a5f9fc6365a494ec60",
        )
        summary = design.manifest(self.plan)
        self.assertEqual(summary["dev"]["sessions"], 96)
        self.assertEqual(summary["holdout"]["sessions"], 288)
        self.assertEqual(summary["holdout"]["eligible_items"], 2)
        self.assertNotIn("key", summary["holdout"])


if __name__ == "__main__":
    unittest.main()
