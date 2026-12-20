import csv
import hashlib
import json
import unittest
from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from econspec import estimation, olg
from econspec.jsonio import decode_json, encode_json
from econspec.model import SpecError
from tools import fetch_moments

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "estimation.json"


def refresh_digest(dataset):
    payload = "\n".join(dataset["rows"]) + "\n"
    dataset["rows_sha256"] = hashlib.sha256(payload.encode("ascii")).hexdigest()


class EstimationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = decode_json(EXAMPLE.read_bytes())
        cls.result = estimation.run(cls.spec)

    def test_annual_source_and_alignment(self):
        self.assertEqual(set(estimation.SCHEMA["required"]), set(self.spec))
        for name, count in (("nipa", 175), ("assets", 36)):
            source = self.result["source"][name]
            self.assertTrue(source["matches_reference_rows"])
            self.assertTrue(source["matches_reference_metadata"])
            self.assertEqual(source["row_count"], count)
            self.assertEqual(source["url"], fetch_moments.SOURCES[name][0])
        self.assertEqual(self.result["checks"]["max_accounting_gap_millions"], 1)
        rows = self.result["cleaned"]
        self.assertEqual([r["year"] for r in rows], list(range(1991, 2026)))
        last = rows[-1]
        income = 15_736_706 - 1_369_831
        self.assertEqual(last["factor_income"], income)
        self.assertEqual(last["average_stock"], (25_282_063 + 26_701_482) / 2)
        self.assertAlmostEqual(last["labor_share"], 8_811_794 / income)
        self.assertAlmostEqual(last["depreciation_share"], 2_417_719 / income)
        self.assertAlmostEqual(last["net_surplus_share"], 3_137_362 / income)

    def test_recovery_precedes_public_fit(self):
        proof = self.result["simulation"]
        self.assertEqual(proof["truth"], {"alpha": 0.32, "annual_depreciation": 0.08})
        self.assertEqual(proof["truth"], proof["parameters"])
        self.assertEqual(proof["max_parameter_error"], 0.0)
        with (
            patch.object(estimation, "_clean", side_effect=AssertionError),
            patch.object(estimation, "_fit", return_value=estimation._Parameters(0, 0)),
            self.assertRaisesRegex(SpecError, "recovery failed"),
        ):
            estimation.run(self.spec)

    def test_independent_fraction_fit_with_distinct_weights(self):
        spec = deepcopy(self.spec)
        spec["design"]["weights"]["early"] = {"labor_share": "1/2", "depreciation_share": "4/3"}
        spec["design"]["weights"]["late"] = {"labor_share": 3, "depreciation_share": 5}
        # Reparse the two CSV extracts, form exact yearly ratios and differentiate by hand.
        data = {}
        for key in ("nipa", "assets"):
            for code, year, value in csv.reader(spec["source"][key]["rows"]):
                data[int(year), code] = int(value.replace(",", ""))
        means = []
        for start in (1991, 2006):
            labor = cfc = exposure = 0
            for y in range(start, start + 15):
                f = data[y, "A455RC"] - data[y, "W325RC"]
                stock = data[y, "k1pnofi2es00"] + data[y - 1, "k1pnofi2es00"]
                labor += Fraction(data[y, "A460RC"], 15 * f)
                cfc += Fraction(data[y, "B456RC"], 15 * f)
                exposure += Fraction(stock, 30 * f)
            means.append((labor, cfc, exposure))
        (l0, d0, q0), (l1, d1, q1) = means
        alpha = 1 - (l0 + 6 * l1) / 7
        annual = (4 * d0 * q0 + 15 * d1 * q1) / (4 * q0**2 + 15 * q1**2)
        result = estimation.run(spec)
        estimate = result["estimate"]
        self.assertAlmostEqual(estimate["parameters"]["alpha"], float(alpha), places=14)
        self.assertAlmostEqual(
            estimate["parameters"]["annual_depreciation"], float(annual), places=14
        )
        self.assertEqual(estimate["jacobian_rank"], 2)
        self.assertAlmostEqual(
            estimate["objective"],
            sum(t["weight"] * (t["fitted"] - t["target"]) ** 2 for t in estimate["targets"]),
            places=14,
        )
        self.assertTrue(estimation.verify(spec, result)["valid"])

    def test_untargeted_moments_and_no_lookahead(self):
        actual = self.result["validation"]
        self.assertEqual([x["year"] for x in actual["holdout"]], list(range(2021, 2026)))
        self.assertAlmostEqual(actual["untargeted_train_labor_share_sd"]["observed"], 0.03125431194)
        self.assertAlmostEqual(actual["holdout_errors"]["labor_share"]["rmse"], 0.05045921695)
        self.assertAlmostEqual(
            actual["holdout_errors"]["depreciation_share"]["rmse"], 0.00440940075
        )
        spec = deepcopy(self.spec)
        # Change the final wage and surplus observations in opposite directions.
        data = spec["source"]["nipa"]
        data["rows"] = [
            r.replace("8,811,794", "8,911,794").replace("3,137,362", "3,037,362")
            for r in data["rows"]
        ]
        refresh_digest(data)
        revised = estimation.run(spec)
        self.assertFalse(revised["source"]["nipa"]["matches_reference_rows"])
        self.assertNotEqual(revised["validation"]["holdout_errors"], actual["holdout_errors"])
        for key in ("estimate", "uncertainty", "alternative_estimates", "policy"):
            self.assertEqual(self.result[key], revised[key])

    def test_bootstrap_and_equally_fitting_markup(self):
        intervals = self.result["uncertainty"]["percentile_95"]
        self.assertAlmostEqual(intervals["alpha"][0], 0.33052208848)
        self.assertAlmostEqual(intervals["annual_depreciation"][1], 0.09070473501)
        spec = deepcopy(self.spec)
        spec["design"]["bootstrap"]["seed"] += 1
        resampled = estimation.run(spec)
        self.assertEqual(resampled["estimate"], self.result["estimate"])
        self.assertNotEqual(resampled["uncertainty"]["percentile_95"], intervals)
        original = self.result["estimate"]
        adjusted = self.result["alternative_estimates"]["markup"]
        self.assertEqual(adjusted["objective"], original["objective"])
        self.assertAlmostEqual(
            1 - adjusted["parameters"]["alpha"], 1.2 * (1 - original["parameters"]["alpha"])
        )

    def test_compounding_and_policy_reversals(self):
        policy = self.result["policy"]
        self.assertEqual(
            policy["reversals_vs_estimated"],
            {"initial_old": [], "birth_0": ["alternative_period"], "steady": ["markup"]},
        )
        for case in policy["cases"].values():
            m = olg.parse(case["model"])
            self.assertTrue(olg.verify(m, case["candidate"])["valid"])
            d = case["annual_parameters"]["annual_depreciation"]
            self.assertAlmostEqual(
                float(m.depreciation), 1 - (1 - d) ** case["years_per_period"], places=11
            )
        self.assertAlmostEqual(
            policy["cases"]["estimated"]["consumption_equivalent"]["birth_0"], 0.006544368
        )
        spec = deepcopy(self.spec)
        spec["policy"]["parameters"]["payroll_tax"] = "1/10"
        equal = estimation.run(spec)["policy"]
        self.assertTrue(all(not v for v in equal["reversals_vs_estimated"].values()))
        for case in equal["cases"].values():
            self.assertEqual(set(case["preferred"].values()), {"unresolved"})

    def test_archive_audit_without_estimator_or_equilibrium_solver(self):
        archived = decode_json(encode_json(self.result).encode())
        archived["estimate"]["targets"][0]["weight"] = 1
        with (
            patch.object(estimation, "_fit", side_effect=AssertionError),
            patch.object(olg, "solve", side_effect=AssertionError),
        ):
            checks = estimation.verify(self.spec, archived)
            self.assertTrue(checks["valid"], checks)
            self.assertLess(checks["residual"], 1e-14)
            archived["policy"]["cases"]["markup"]["candidate"]["policy"]["steady"]["wage"] = 1
            self.assertFalse(estimation.verify(self.spec, archived)["valid"])

    def test_tampered_reports(self):
        for path, value in [
            (("simulation", "truth", "alpha"), 0.33),
            (("cleaned", 2, "labor_share"), 0.5),
            (("estimate", "parameters", "alpha"), 0.33),
            (("estimate", "targets", 0, "weight"), True),
            (("uncertainty", "percentile_95", "alpha", 1), 0.35),
            (("validation", "holdout", 1, "labor_share", "error"), 0.0),
            (("policy", "cases", "estimated", "preferred", "steady"), "policy"),
            (("policy", "cases", "low_alpha_draw", "candidate"), {}),
            (("policy", "reversals_vs_estimated", "birth_0"), []),
            (("checks", "valid"), 1),
        ]:
            with self.subTest(path=path):
                corrupted = deepcopy(self.result)
                field = corrupted
                for key in path[:-1]:
                    field = field[key]
                field[path[-1]] = value
                self.assertFalse(estimation.verify(self.spec, corrupted)["valid"])

    def test_reject_missing_duplicate_malformed_and_unbalanced_data(self):
        for bad in ("missing", "duplicate", "code", "comma", "digest", "account", "stock"):
            with self.subTest(bad=bad), self.assertRaises(SpecError):
                spec = deepcopy(self.spec)
                data = spec["source"]["assets" if bad == "stock" else "nipa"]
                rows = data["rows"]
                if bad in ("missing", "stock"):
                    rows.pop(0)
                elif bad == "duplicate":
                    rows.append(rows[0])
                elif bad == "code":
                    rows[0] = rows[0].replace("A455RC", "B555RC")
                elif bad == "comma":
                    rows[0] = rows[0].replace("3,231,237", "32,31,237")
                else:
                    rows[0] = rows[0].replace("3,231,237", "3,231,242")
                if bad != "digest":
                    refresh_digest(data)
                estimation.run(spec)

    def test_reject_design_and_provenance_errors(self):
        for path, value in [
            (("source", "unit"), "billion current USD"),
            (("source", "retrieved_utc"), "2026-02-29"),
            (("source", "assets", "url"), "file:///foo"),
            (("design", "weights", "early", "labor_share"), 0),
            (("design", "weights", "late", "depreciation_share"), True),
            (("design", "bootstrap", "draws"), 100_000),
            (("design", "bootstrap", "block_years"), 10),
            (("design", "fit_end"), 2025),
            (("policy", "years_per_period"), -10),
            (("policy", "markup_sensitivity"), 2),
            (("policy", "parameters", "alpha"), "1/3"),
        ]:
            with self.subTest(path=path), self.assertRaises(SpecError):
                spec = deepcopy(self.spec)
                field = spec
                for key in path[:-1]:
                    field = field[key]
                field[path[-1]] = value
                estimation.run(spec)

    def test_fetcher_requires_registry_units_and_complete_rows(self):
        registry = b'k1pnofi2es00,"Nonfinancial","Current Dollars","Level",-6,FAAt601:4,parent\r\n'
        lines = self.spec["source"]["assets"]["rows"][-2:]
        content = fetch_moments.HEADER + b"\r\n" + ("\r\n".join(lines) + "\r\n").encode("ascii")
        for metadata, body, valid in (
            (registry, content, True),
            (registry.replace(b",-6,", b",-9,"), content, False),
            (registry.split(b",FAAt")[0], content, False),
            (registry.replace(b"601:4", b"601:3"), content, False),
            (registry, content + content, False),
            (registry, fetch_moments.HEADER, False),
        ):
            with patch.object(
                fetch_moments, "download", side_effect=[(metadata, ""), (body, "date")]
            ):
                if valid:
                    subset = fetch_moments.extract("assets", 2024, 2025)
                    self.assertEqual(subset["rows"], lines)
                    self.assertEqual(subset["file_sha256"], hashlib.sha256(content).hexdigest())
                else:
                    with self.assertRaises(ValueError):
                        fetch_moments.extract("assets", 2024, 2025)
        with patch.object(
            fetch_moments, "extract", side_effect=lambda name, *_: self.spec["source"][name]
        ):
            fixture = fetch_moments.fetch()
            fixture["source"]["retrieved_utc"] = self.spec["source"]["retrieved_utc"]
            self.assertEqual(fixture, self.spec)

    def test_portable_inputs(self):
        self.assertEqual(decode_json(EXAMPLE.read_bytes()), self.spec)
        json.dumps([estimation.SCHEMA, self.result], allow_nan=False)
        self.assertTrue(estimation.verify(self.spec, self.result)["valid"])
