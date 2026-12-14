import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.verified_tables import check_verified_tables


TABLE = """| 站点 | 增量 | 记录 |
| --- | ---: | --- |
| 甲 | -2.0 | [@north] |
| 乙 | 1000 | [@south] |"""


class VerifiedTableTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "paper"
        self.path = self.root / "02_evidence/verified_tables.json"
        self.path.parent.mkdir(parents=True)
        self.spec = dict(name="流量增量", key="站点", numeric=["增量"], rows=[
            {"站点": "甲", "增量": "-2.00", "记录": "[@north]"},
            {"站点": "乙", "增量": 1000, "记录": "[@south]"},
        ])

    def check(self, draft=TABLE, *extra):
        config = dict(schema_version=1, tables=[self.spec, *extra])
        self.path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8-sig")
        return check_verified_tables(self.root, draft)

    def test_opt_in_and_required(self):
        self.assertEqual(check_verified_tables(self.root, TABLE), [])
        self.assertEqual(check_verified_tables(self.root, TABLE, require_all=True)[0]["code"], "VERIFIED_TABLE_CONFIG")
        other = "站点 | 面积\n---|---\n甲 | 27"
        self.assertEqual(self.check(other), [])
        self.assertEqual(check_verified_tables(self.root, other, require_all=True)[0]["code"], "VERIFIED_TABLE_MISSING")
        self.spec["required"] = True
        self.assertEqual(self.check(other)[0]["code"], "VERIFIED_TABLE_MISSING")
        self.assertEqual(self.check(other + "\n\n" + TABLE), [])

    def test_reordered_columns_rows_emphasis_numeric_format_and_escaped_pipe(self):
        reordered = """记录 | 注释 | **站点** | 增量
---|---|---|---:
[@south] | a\\|b | 乙 | +1,000.00
__[@north]__ | c | 甲 | **−2**"""
        self.assertEqual(self.check(reordered), [])

    def test_signed_changes_and_source_swaps_report_exact_cells(self):
        draft = TABLE.replace("-2.0", "+2.0").replace("north", "south")
        errors = self.check(draft)
        self.assertEqual([e["code"] for e in errors], ["VERIFIED_TABLE_VALUE"] * 2)
        self.assertEqual([(e["row"], e["column"], e["expected"], e["actual"]) for e in errors], [
            ("甲", "增量", "-2.00", "+2.0"), ("甲", "记录", "[@north]", "[@south]")])
        self.assertTrue(all(e["severity"] == "BLOCKER" and e["line"] == 3 and e["detail"] for e in errors))

    def test_decimal_not_float_and_text_not_numeric(self):
        self.spec["rows"][0]["增量"] = "-2.0000000000000001"
        self.spec["rows"][0]["记录"] = "001"
        self.assertEqual(len(self.check(TABLE.replace("[@north]", "1"))), 2)
        for token in ("NaN", "2,00", "-2%", "-2 kg", "-2.0001"):
            with self.subTest(token=token):
                self.assertEqual(self.check(TABLE.replace("-2.0", token))[0]["code"], "VERIFIED_TABLE_VALUE")

    def test_missing_ambiguous_and_ragged(self):
        for draft, suffix in (
            (TABLE + "\n\n" + TABLE, "AMBIGUOUS"),
            (TABLE.replace("记录", "说明"), "COLUMN"),
            (TABLE.replace("记录", "增量"), "COLUMN"),
            (TABLE.rsplit("\n", 1)[0], "ROW"),
            (TABLE.replace("乙", "甲"), "ROW"),
            (TABLE.replace("| [@south] |", "|"), "WIDTH"),
        ):
            with self.subTest(draft=draft):
                self.assertEqual(self.check(draft)[0]["code"], "VERIFIED_TABLE_" + suffix)

    def test_fenced_examples_do_not_mask_a_missing_or_wrong_table(self):
        self.spec["required"] = True
        for fence in ("\x60\x60\x60", "~~~~"):
            example = f"{fence}md\n{TABLE}\n{fence}\n\n"
            self.assertEqual(self.check(example)[0]["code"], "VERIFIED_TABLE_MISSING")
            bad = self.check(example + TABLE.replace("1000", "0"))
            self.assertEqual((bad[0]["code"], bad[0]["line"]), ("VERIFIED_TABLE_VALUE", 11))

    def test_two_checks_can_select_different_fields_from_one_table(self):
        second = dict(name="来源", key="站点", rows=[{"站点": "甲", "记录": "[@north]"}])
        self.assertEqual(self.check(TABLE, second), [])

    def test_invalid_config_fails_closed(self):
        for override in (dict(rows=[]), dict(rows=[self.spec["rows"][0]] * 2),
                         dict(required=1), dict(numeric=["无"]), dict(key="姓名"),
                         dict(numeric=["记录"]), dict(rows=[None]), dict(numeric=[{}])):
            with self.subTest(override=override):
                self.assertEqual(self.check(TABLE, dict(self.spec, name="其他", **override))[0]["code"],
                                 "VERIFIED_TABLE_CONFIG")
        for text in ("{", "{}", '{"schema_version":1, "tables":[], "tables":[]}', "null"):
            self.path.write_text(text, encoding="utf-8")
            self.assertEqual(check_verified_tables(self.root, TABLE)[0]["code"], "VERIFIED_TABLE_CONFIG")

    def test_resolved_path_outside_workspace_rejected(self):
        outside = self.root.parent / "outside.json"
        outside.write_text(json.dumps(dict(schema_version=1, tables=[self.spec])), encoding="utf-8")
        try:
            self.path.symlink_to(outside)
        except OSError:
            # Windows can disallow symlink creation. Simulate the same resolved target.
            self.path.touch()
            with patch.object(Path, "resolve", side_effect=[self.root.resolve(), outside.resolve()]):
                errors = check_verified_tables(self.root, TABLE)
        else:
            errors = check_verified_tables(self.root, TABLE)
        self.assertEqual(errors[0]["code"], "VERIFIED_TABLE_CONFIG")


if __name__ == "__main__":
    unittest.main()
