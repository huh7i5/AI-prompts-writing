"""Regression and negative controls for the optional annual comparison engine."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from harness.study_panel import analyze_panel
from harness.verified_tables import CONFIG, check_verified_tables


SPEC = dict(kind="panel", time="year", group="site", groups=["A", "B"], left="load",
            right="demand", unit="kWh", decimals=2, components=["day", "night"])
CSV = """site,year,load,demand,day,night,population,category
B,2017,4,4,3,1,90,town
A,2015,5,9,3,2,100,city
B,2015,4,5,2,2,90,town
A,2017,32,30,20,12,100,city
A,2016,8,2,6,2,100,city
B,2016,4,4,3,1,90,town
"""
# The gap goes 1,4,28. Its magnitude relative to the demand gap changes
# sign in 2016, one year before the largest movement in the load gap.


@unittest.skipUnless(importlib.util.find_spec("pandas"), "Install requirements-research.txt for panel analysis")
class PanelTests(unittest.TestCase):
    def test_unordered_input_is_paired_by_key_not_position(self):
        src = "\ufeff" + CSV + "C,2016,77,99,50,27,82,town\n"
        result = analyze_panel(src, SPEC)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(result["profile"]["skipped"], 1)
        self.assertEqual(result["profile"]["unused_numeric"], ["population"])
        self.assertEqual(result["capabilities"], {"comparison": True, "components": True, "versions": False})
        exp = result["experiments"]
        self.assertEqual(exp["contribution_end"], 2016)
        self.assertEqual(exp["switch_ends"], [2016])
        self.assertEqual(exp["largest_change_end"], 2017)
        self.assertEqual(exp["by_version"]["single"]["opposite_order"], [2016])
        trend, parts = result["charts"]
        self.assertEqual(trend["labels"], ["2015", "2016", "2017"])
        self.assertEqual(trend["series"][0]["values"], ["1", "4", "28"])
        self.assertEqual(parts["series"][0]["values"], ["2", "1"])
        self.assertEqual(len(result["verified_tables"]["tables"]), 2)

    def test_discovery_does_not_assume_meaning_or_use_undeclared_components(self):
        spec = {k: v for k, v in SPEC.items() if k != "components"}
        result = analyze_panel(CSV, spec)
        self.assertEqual(result["profile"]["candidate_components"][0]["columns"], ["day", "night"])
        self.assertFalse(result["capabilities"]["components"])
        self.assertEqual([c["id"] for c in result["charts"]], ["trend"])
        self.assertNotIn("贡献", result["markdown"])

    def test_missing_part_never_becomes_zero_and_does_not_remove_totals(self):
        data = CSV.replace("5,9,3,2", "5,9,,2")
        result = analyze_panel(data, SPEC)
        exp = result["experiments"]
        self.assertIsNone(exp["by_version"]["single"]["changes"][0]["breakdown"])
        self.assertEqual(result["profile"]["missing_components"][0]["column"], "day")
        self.assertEqual(exp["contribution_end"], 2017)
        self.assertEqual(exp["switch_ends"], [2016])
        data = CSV.replace("8,2,6,2", "8,2,,2")
        self.assertFalse(analyze_panel(data, SPEC)["capabilities"]["components"])

    def test_exact_then_round_no_ratio_when_denominator_zero(self):
        data = ("site,year,load,demand,day,night\n"
                "A,2018,2.005,7,2.001,0.005\nB,2018,2,4,1,1\n"
                "A,2019,2.005,7,2.000,0.005\nB,2019,2,4,1,1\n")
        result = analyze_panel(data, SPEC)
        self.assertIn("| 2018 | 0.01 |", result["markdown"])
        change = result["experiments"]["by_version"]["single"]["changes"][0]
        self.assertEqual(change["agreement"], 0)
        self.assertIsNone(change["breakdown"]["top_two_pct"])
        self.assertEqual(change["breakdown"]["residual"], "0.001")
        self.assertIn("差额变化为零", result["markdown"])

    def test_explicit_interval_stays_fixed_when_a_component_is_missing(self):
        data = CSV.replace("5,9,3,2", "5,9,,2")
        fixed = analyze_panel(data, dict(SPEC, focus="switch"))
        self.assertFalse(fixed["capabilities"]["components"])
        self.assertIsNone(fixed["experiments"]["contribution_end"])
        self.assertIn("2015—2016", fixed["profile"]["unavailable"])
        self.assertEqual([c["id"] for c in fixed["charts"]], ["trend"])
        largest = analyze_panel(data, dict(SPEC, focus="largest"))
        self.assertEqual(largest["experiments"]["contribution_end"], 2017)

    def test_labels_do_not_change_the_columns_used_for_exploration(self):
        spec = dict(SPEC, labels={"day": "白天", "night": "夜间", "load": "负荷"})
        self.assertIn("白天", analyze_panel(CSV, spec)["markdown"])
        del spec["components"]
        result = analyze_panel(CSV, spec)
        self.assertEqual(result["profile"]["candidate_components"][0]["columns"], ["day", "night"])
        with self.assertRaisesRegex(ValueError, "labels"):
            analyze_panel(CSV, dict(spec, labels={"missing": "未知"}))

    def test_reject_invalid_or_ambiguous_inputs(self):
        for text, hint in [
            (CSV + "B,2017,4,4,3,1,90,town\n", "重复"),
            (CSV.replace("B,2017,4,4,3,1,90,town\n", ""), "两组"),
            (CSV.replace("2017", "2019"), "缺年"),
            (CSV.replace("8,2,6,2", "8,2,6,1"), "分项"),
            (CSV.replace("8,2,6,2", "8,2,6,NaN"), "有限"),
            (CSV.replace("8,2,6,2", ",2,6,2"), "有限"),
            (CSV.replace("2016", "20.16"), "整数年份"),
            (CSV.replace("year", "load"), "表头"),
        ]:
            with self.subTest(hint=hint), self.assertRaisesRegex(ValueError, hint):
                analyze_panel(text, SPEC)
        for change in [dict(primary="x"), dict(components=["day", "day"]), dict(unit="kg|h"),
                       dict(groups=["A", "A"]), dict(decimals=True), dict(formula="2+2")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                analyze_panel(CSV, {**SPEC, **change})

    def test_real_releases_common_window_and_component_balance(self):
        case = Path(__file__).resolve().parents[1] / "docs/validation/study/research"
        spec = json.loads((case / "project.json").read_text(encoding="utf8"))["analysis"]
        result = analyze_panel((case / spec.pop("csv")).read_text(encoding="utf8"), spec)
        exp = result["experiments"]
        self.assertEqual(result["n"], 204)
        self.assertEqual(len(result["profile"]["missing_components"]), 8)
        self.assertEqual(exp["common"]["years"], list(range(1990, 2023)))
        self.assertEqual(exp["common"]["always_opposite"], [1992, 1994, 2006, 2007, 2008])
        self.assertEqual(exp["common"]["changed"], [2021])
        self.assertEqual(exp["contribution_end"], 2008)
        row = next(r for r in exp["by_version"]["2026"]["changes"] if r["end"] == 2008)
        self.assertEqual(row["left_change"], "719.242")
        self.assertEqual(row["breakdown"]["top_two"], ["coal_co2", "oil_co2"])
        self.assertEqual(row["breakdown"]["top_two_pct"], "94.78")
        self.assertEqual(row["breakdown"]["residual"], "0.000")
        self.assertEqual([c["id"] for c in result["charts"]], ["trend", "contribution", "agreement"])
        self.assertIn("-38.879", result["markdown"])
        self.assertIn("236.826 到 -1242.743", result["markdown"])
        self.assertIn("204.946 到 -1243.083", result["markdown"])
        self.assertIn("125.198 到 -1321.333", result["markdown"])
        self.assertEqual(row["right_groups"], ["419.796", "-307.493"])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / CONFIG).parent.mkdir()
            (root / CONFIG).write_text(json.dumps(result["verified_tables"]), encoding="utf8")
            self.assertFalse(check_verified_tables(root, result["markdown"], require_all=True))
            bad = result["markdown"].replace("471.178", "-471.178")
            self.assertEqual(check_verified_tables(root, bad)[0]["code"], "VERIFIED_TABLE_VALUE")
