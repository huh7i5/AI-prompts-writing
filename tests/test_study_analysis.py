"""Offline checks for paired calculations and the resulting author reference file."""
import json
import tempfile
import unittest
from pathlib import Path

from harness.config import REPO_ROOT
from harness.study_analysis import analyze
from harness.verified_tables import CONFIG, check_verified_tables


SPEC = dict(key=["站点"], left="今年", right="去年", unit="人次", decimals=2)
HEADER = "站点,今年,去年\n"


class StudyAnalysisTests(unittest.TestCase):
    def test_archived_carbon_values_and_verification(self):
        path = REPO_ROOT / "docs/validation/paper-bench/cases/carbon/observations.csv"
        result = analyze(path.read_text(encoding="utf-8"), dict(
            key=["country", "year"], left="consumption_co2", right="co2", unit="Mt CO₂", decimals=3))
        self.assertEqual(result["n"], 6)
        table, = result["verified_tables"]["tables"]
        self.assertTrue(table["required"])
        self.assertEqual(table["key"], "country / year")
        self.assertEqual([r["差额"] for r in table["rows"]],
                         ["-410.751", "-1368.569", "-1284.162", "206.914", "224.406", "505.046"])
        draft = result["markdown"]
        self.assertIn("差额 = consumption_co2 − co2", draft)
        self.assertIn("Mt CO₂", draft)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / CONFIG).parent.mkdir()
            (root / CONFIG).write_text(json.dumps(result["verified_tables"]), encoding="utf-8")
            self.assertEqual(check_verified_tables(root, draft), [])
            self.assertEqual(check_verified_tables(root, "")[0]["code"], "VERIFIED_TABLE_MISSING")
            issue, = check_verified_tables(root, draft.replace("-410.751", "410.751"))
            self.assertEqual((issue["code"], issue["row"], issue["column"]),
                             ("VERIFIED_TABLE_VALUE", "China / 2000", "差额"))

    def test_decimal_precision_sign_and_original_order(self):
        raw = "\ufeff" + HEADER + '"乙,站",1.0049,.9999\n甲,-1.005,0\n丙,0.00,4e-4\n'
        raw += "大数,1000000000000000000000000000000.005,1000000000000000000000000000000\n"
        rows = analyze(raw, SPEC)["verified_tables"]["tables"][0]["rows"]
        self.assertEqual(list(rows[0].values()), ["乙,站", "1.00", "1.00", "0.01"])
        self.assertEqual([r["差额"] for r in rows], ["0.01", "-1.01", "0.00", "0.01"])
        self.assertIn("| 甲 | 2 | 1 | 1 |", analyze(HEADER + "甲,1.5,1\n", dict(SPEC, decimals=0))["markdown"])

    def test_invalid_specifications(self):
        for spec in (None, {}, dict(SPEC, extra=0), dict(SPEC, key=[]), dict(SPEC, key="站点"),
                     dict(SPEC, key=[[]]), dict(SPEC, key=["站点"] * 2), dict(SPEC, left="去年"),
                     dict(SPEC, left="站点"), dict(SPEC, right="不存在"), dict(SPEC, unit=""),
                     dict(SPEC, unit="元\n| 伪造"), dict(SPEC, decimals=-1), dict(SPEC, decimals=13),
                     dict(SPEC, decimals=2.0), dict(SPEC, decimals=True)):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                analyze(HEADER + "甲,1,2\n", spec)

    def test_malformed_csv_and_ambiguous_keys(self):
        for raw in (None, "", HEADER, "站点,今年,今年,去年\n甲,1,2,3\n", "站点,今年\n甲,1\n",
                    HEADER + "甲,1,2\n甲,1,3", HEADER + "甲,1,2,3", HEADER + "甲,1",
                    HEADER + "甲,1,\n", HEADER + ",1,2", HEADER + '"甲\n乙",1,2',
                    HEADER + "甲|乙,1,2", HEADER + "甲 / 乙,1,2", HEADER + "_甲_,1,2",
                    HEADER + "<img>,1,2", HEADER + '"甲,1,2'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                analyze(raw, SPEC)

    def test_non_numeric_cells_are_never_evaluated(self):
        for cell in ["NaN", "Inf", "-Infinity", " 2", "1_000", '"1,234"', "1.3%", "4.0kg",
                     "1e99999999", "1\n", "=1+1", "__import__('os').getcwd()"]:
            with self.subTest(cell=cell), self.assertRaises(ValueError):
                analyze(HEADER + f"乙,{cell},1\n", SPEC)


if __name__ == "__main__":
    unittest.main()
