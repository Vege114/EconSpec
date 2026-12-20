"""Invented numbers and coordinates only. No paper, solver or control files."""

import json
import math
import unittest
from copy import deepcopy

from tools.compare_shaaf import compare


def synthetic():
    box = [111.1, 222.2, 333.3, 444.4]
    page = {"page": 740, "pdf_page": 311}
    cells = {
        "y": "413.070",
        "s1_y": "678.901",
        "s2_y": "204.34",
        "I": "-572.00",
        "c": "824",
        "c_prime": "914.0100",
        "Gk1": "768.134",
        "Gk2": "-419.321",
    }
    summary = {"k_star": "154.31", "y_star": "316.22", "c_star": "879", "k_golden": "427"}

    def row(k):
        return {"k": k, **{name: float(cell) for name, cell in cells.items()}}

    def anchor(k, series, color, value=None, reason=None):
        return {
            "k": k,
            "series": series,
            "color": color,
            "x_px": k + 91,
            "y_px": [514, 516],
            "center_y_px": 515,
            "half_span_px": 1,
            "value": value,
            "status": "unavailable" if reason else "available",
            "reason": reason,
            "tolerance": 0.24 if series else None,
        }

    broad = anchor(163, "Gk1", "ochre", reason="stroke_half_span_exceeds_tolerance")
    broad.update(y_px=[499, 531], half_span_px=16)
    hidden = anchor(163, None, "slate", reason="no_visible_stroke")
    hidden.update(y_px=None, center_y_px=None, half_span_px=None)
    targets = {
        "table": {
            **page,
            "rows": [
                {"k": k, "cells": dict(cells), "bbox_pt": dict.fromkeys(cells, box)}
                for k in (0, 137)
            ],
            "steady": summary,
            "steady_bbox_pt": dict.fromkeys(summary, box),
        },
        "figures": {
            "6": {
                **page,
                "image": "synthetic_unscaled",
                "bbox_pt": box,
                "y_axis": None,
                "anchors": [anchor(137, None, "ochre", reason="unscaled_vertical_axis"), hidden],
            },
            "7": {
                **page,
                "image": "synthetic_scaled",
                "bbox_pt": box,
                "y_axis": {"axis_span": 12.0, "units_per_pixel": 0.12},
                "anchors": [
                    anchor(137, "Gk1", "ochre", 768.134),
                    anchor(137, "Gk2", "slate", -419.321),
                    broad,
                ],
            },
        },
    }
    initial = row(0)
    initial.update(Gk1=None, Gk2=None)
    prediction = {
        "rows": [row(137), initial],  # reverse order to require capital-key matching
        "steady": {
            "s1": {name: float(cell) for name, cell in summary.items()},
            "s2": {name: float(cell) + 777 for name, cell in summary.items()},
        },
        "figures": {name: [row(163), row(137)] for name in ("6", "7")},
    }
    return prediction, targets


def select(result, **fields):
    hits = [r for r in result["records"] if all(r[key] == value for key, value in fields.items())]
    (record,) = hits
    return record


class ShaafComparisonTests(unittest.TestCase):
    def setUp(self):
        self.prediction, self.targets = synthetic()

    def score(self):
        return compare(self.prediction, self.targets)

    def test_coverage_priority_and_no_mutation(self):
        before = deepcopy((self.prediction, self.targets))
        result = self.score()
        self.assertEqual(before, (self.prediction, self.targets))
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertEqual(
            result["counts"], {"total": 29, "match": 20, "mismatch": 4, "unavailable": 5}
        )
        for key, count in result["counts"].items():
            self.assertEqual(sum(group[key] for group in result["by_group"].values()), count)
        for group in ("table_direct", "table_assumption"):
            self.assertEqual(result["by_group"][group]["total"], 8)
        self.assertEqual(result["by_column"]["Gk1"]["total"], 2)
        self.assertEqual(result["by_column"]["Gk1"]["unavailable"], 1)
        self.assertEqual(result["by_group"]["steady_public"]["match"], 2)
        self.assertEqual(result["by_group"]["steady_alternative_public"]["mismatch"], 2)
        self.assertIn("no scenario label", result["notes"]["steady_primary"])
        self.assertEqual(result["by_group"]["steady_primary"]["match"], 2)
        self.assertEqual(result["by_group"]["steady_alternative"]["mismatch"], 2)
        self.assertEqual(result["by_figure"]["7"]["match"], 2)
        self.assertEqual(result["by_figure"]["6"]["unavailable"], 2)

    def test_never_selects_better_summary_assignment(self):
        cases = self.prediction["steady"]
        cases["s1"], cases["s2"] = cases["s2"], cases["s1"]
        result = self.score()
        self.assertEqual(result["by_group"]["steady_primary"]["mismatch"], 2)
        self.assertEqual(result["by_group"]["steady_alternative"]["match"], 2)
        first = select(result, source="steady", scenario="s1", column="k_star")
        other = select(result, source="steady", scenario="s2", column="k_star")
        self.assertEqual(first["group"], "steady_public")
        self.assertEqual(other["group"], "steady_alternative_public")
        self.assertEqual(first["location"], other["location"])
        self.assertEqual(first["printed"], other["printed"])
        self.assertEqual(first["error"], 777)
        self.assertEqual(first["status"], "mismatch")

    def test_printed_precision_endpoint_and_column_grouping(self):
        row = self.prediction["rows"][0]
        row.update(y=413.0705000001, I=-572.0050000001, c=824.5000000002, c_prime=914.0100500002)
        result = self.score()
        y = select(result, source="table", k=137, column="y")
        self.assertEqual(y["printed"], "413.070")
        self.assertEqual(y["error"], y["tolerance"])
        self.assertEqual(y["tolerance"], 0.0005000001)
        self.assertEqual(y["status"], "match")
        self.assertEqual(y["location"]["bbox_pt"], self.targets["table"]["rows"][1]["bbox_pt"]["y"])
        self.assertEqual(result["by_group"]["table_direct"]["mismatch"], 0)
        self.assertEqual(result["by_group"]["table_assumption"]["mismatch"], 2)
        self.assertEqual(result["by_column"]["c"]["mismatch"], 1)
        self.assertEqual(result["by_column"]["c_prime"]["mismatch"], 1)
        row["I"] = -572.0050000002
        self.assertEqual(self.score()["by_group"]["table_direct"]["mismatch"], 1)

    def test_undefined_and_uncalibrated_are_retained(self):
        result = self.score()
        zero = select(result, source="table", k=0, column="Gk2")
        self.assertEqual(zero["status"], "unavailable")
        self.assertEqual(zero["reason"], "undefined_prediction")
        self.assertEqual(zero["printed"], "-419.321")
        self.assertIsNone(zero["prediction"])
        self.assertIsNone(zero["error"])
        unscaled = select(result, figure="6", k=137)
        self.assertEqual(unscaled["reason"], "unscaled_vertical_axis")
        self.assertIsNone(unscaled["printed"])
        self.assertIsNone(unscaled["tolerance"])
        self.assertIsNone(select(result, figure="6", k=163)["location"]["y_px"])
        broad = select(result, figure="7", k=163)
        self.assertEqual(broad["reason"], "stroke_half_span_exceeds_tolerance")
        self.assertEqual(broad["location"]["y_px"], [499, 531])
        self.assertIsNone(broad["printed"])
        self.assertIsNone(broad["error"])
        self.assertIsNotNone(broad["prediction"])

    def test_same_capital_and_each_chart_threshold(self):
        self.prediction["figures"]["7"][1]["Gk1"] = 768.374
        self.prediction["figures"]["7"][1]["Gk2"] = -419.562
        result = self.score()
        self.assertEqual(result["by_figure"]["7"]["match"], 1)
        self.assertEqual(result["by_figure"]["7"]["mismatch"], 1)
        self.assertEqual(select(result, figure="7", k=137, column="Gk2")["error"], 0.241)
        fig = self.targets["figures"]["7"]
        fig["y_axis"]["axis_span"] = 64
        for anchor in fig["anchors"]:
            anchor["tolerance"] = 0.64
        self.assertEqual(self.score()["by_figure"]["7"]["match"], 2)

    def test_reject_missing_duplicate_and_invalid_data(self):
        for value in (math.nan, math.inf, True, None, "413"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                prediction, targets = synthetic()
                prediction["rows"][0]["y"] = value
                compare(prediction, targets)
        self.prediction["rows"].append(dict(self.prediction["rows"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.score()
        self.prediction, self.targets = synthetic()
        self.targets["table"]["rows"][0]["cells"].pop("Gk2")
        with self.assertRaisesRegex(ValueError, "columns"):
            self.score()
        self.prediction, self.targets = synthetic()
        self.targets["table"]["steady"]["c_star"] = 879
        with self.assertRaisesRegex(ValueError, "decimal string"):
            self.score()

    def test_reject_inflated_allowance_duplicate_or_spurious_chart_data(self):
        figure = self.targets["figures"]["7"]
        figure["anchors"][0]["tolerance"] = 700
        with self.assertRaisesRegex(ValueError, "allowance"):
            self.score()
        figure["anchors"][0]["tolerance"] = 0.24
        figure["anchors"].append(figure["anchors"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.score()
        figure["anchors"].pop()
        figure["anchors"][-1].update(status="available", reason=None, value=768.134)
        with self.assertRaisesRegex(ValueError, "unreadable"):
            self.score()
        self.prediction, self.targets = synthetic()
        self.targets["figures"]["6"]["anchors"][0].update(
            status="available", reason=None, value=768.134, series="Gk1"
        )
        with self.assertRaisesRegex(ValueError, "uncalibrated"):
            self.score()
