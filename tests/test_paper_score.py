"""Synthetic counterexamples for the two offline paper checks."""
import unittest

from harness.paper_score import score


REFS = {"a": "Alpha title", "b": "Beta title"}
CARBON = {"refs": REFS, "expected_table": [
    ["年份", "领土差", "消费差", "绝对差变化量", "绝对差变化率"],
    ["2000", "-1200.00", "2.00", "3.00", "4.00"],
    ["2010", "5.00", "6.00", "-7.00", "8.00"],
    ["2022", "9.00", "10.00", "11.00", "12.00"],
]}
SPEECHES = {"refs": REFS, "expected_table": [
    ["语料编号", "出处键", "原文短语"],
    ["C1", "[@a]", "first claim"], ["C2", "[@a]", "second claim"],
    ["B1", "[@b]", "third claim"], ["B2", "[@b]", "last claim"],
]}
NUMBERS = """|年份|领土差|消费差|绝对差变化量|绝对差变化率|
|---|---:|---:|---:|---:|
|2000|**−1,200.00**|+2.00|3.00|4.00|
|2010|5.00|6.00|-7.00|8.00|
|2022|9.00|10.00|11.00|12.00|"""
QUOTES = """语料编号 | 原文短语 | 出处键 | 解读
:---|---|---|---
B1|third claim|[@b]|甲
C1|first claim|[@a]|乙
C2|second claim|[@a]|丙
B2|last claim|[@b]|丁"""


def paper(table):
    return (f"# 题目\n## 摘要\n一二\n## 引言\n三[@a]\n## 材料与方法\n四[@b]\n"
            f"## 结果\n{table}\n\n## 讨论\n五\n## 结论\n六\n## 参考文献\n"
            "[@a] 甲，Alpha title.\n[@b] 乙，Beta title.")


class PaperScoreTests(unittest.TestCase):
    def test_complete_papers_and_prose_count(self):
        for case, truth, table, total in [("carbon", CARBON, NUMBERS, 12), ("speeches", SPEECHES, QUOTES, 4)]:
            result = score(case, paper(table), truth)
            self.assertEqual(result["issues"], [])
            self.assertEqual((result["table_correct"], result["table_total"]), (total, total))
            self.assertEqual((result["references_correct"], result["references_total"]), (2, 2))
            self.assertEqual(result["han_chars"], 6)
            for key in ["table_ok", "table_format_ok", "references_ok", "structure_ok"]:
                self.assertTrue(result[key])

    def test_signed_values_precision_and_non_numeric_cells(self):
        for value, correct, formatted in [("7.00", 11, True), ("-7.0", 12, False), ("-7.000", 12, False),
                                          ("-7.00%", 11, False), ("-7.001", 11, False), ("-0,7.00", 11, False)]:
            with self.subTest(value=value):
                result = score("carbon", paper(NUMBERS.replace("-7.00", value)), CARBON)
                self.assertEqual(result["table_correct"], correct)
                self.assertEqual(result["table_format_ok"], formatted)
                self.assertFalse(result["table_ok"])
                self.assertTrue(any("2010" in s and "绝对差变化量" in s for s in result["issues"]))

    def test_ambiguity_and_missing_data(self):
        last = NUMBERS.splitlines()[-1]
        for table, count in [(NUMBERS.replace(last, ""), 8), (NUMBERS + "\n" + last, 8),
                             (NUMBERS.replace("领土差", "消费差"), 6), (NUMBERS + "\n\n" + NUMBERS, 0),
                             (NUMBERS + "\n" + last.replace("2022", "2023"), 12), ("", 0)]:
            with self.subTest(table=table):
                result = score("carbon", paper(table), CARBON)
                self.assertEqual(result["table_correct"], count)
                self.assertFalse(result["table_ok"])
                self.assertTrue(result["issues"])

    def test_speeches_pairing_and_nonempty_interpretation(self):
        for old, new in [("third claim", "last claim"), ("[@b]|甲", "[@a]|甲"),
                         ("[@b]|甲", "b|甲"), ("|甲", "|  ")]:
            result = score("speeches", paper(QUOTES.replace(old, new)), SPEECHES)
            self.assertEqual(result["table_correct"], 3)
            self.assertFalse(result["table_ok"])
            self.assertIn("B1", " ".join(result["issues"]))

    def test_title_and_prose_citation_are_both_required(self):
        for old, new in [("四[@b]", "四"), ("Beta title", "Alpha title"),
                         ("[@b] 乙，Beta title.", ""), ("Beta title.", "Beta title.\n[@b] Beta title.")]:
            result = score("speeches", paper(QUOTES).replace(old, new), SPEECHES)
            self.assertEqual(result["references_correct"], 1)
            self.assertFalse(result["references_ok"])
            self.assertIn("b", " ".join(result["issues"]))
        result = score("carbon", paper(NUMBERS).replace("五", "五[@x][@z][@x]"), CARBON)
        self.assertEqual(result["unknown_keys"], ["x", "z"])
        self.assertFalse(result["references_ok"])

    def test_structure_and_descriptive_counts(self):
        for draft in [paper(NUMBERS).replace("# 题目", ""), paper(NUMBERS).replace("## 引言", "## 结论"),
                      paper(NUMBERS) + "\n## 附录\n"]:
            self.assertFalse(score("carbon", draft, CARBON)["structure_ok"])
        draft = paper(NUMBERS).replace("五", "值得注意的是，TODO。\n\n名称|值\n---|---\n表|一")
        result = score("carbon", draft, CARBON)
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["extra_tables"], 1)
        self.assertEqual(result["placeholder_count"], 1)
        self.assertEqual(result["boilerplate_count"], 1)
        self.assertEqual(result["han_chars"], 11)

    def test_examples_and_comments_are_not_evidence(self):
        examples = f"~~~md\n{paper(QUOTES)}\n~~~\n"
        draft = paper(QUOTES).replace("三[@a]", "三<!-- 引文\n[@a][@unknown] -->")
        result = score("speeches", examples + draft, SPEECHES)
        self.assertTrue(result["structure_ok"])
        self.assertTrue(result["table_ok"])
        self.assertEqual(result["references_correct"], 1)
        self.assertEqual(result["unknown_keys"], [])
        self.assertEqual(result["han_chars"], 6)

    def test_reordered_columns_and_missing_reference_title(self):
        rotated = "\n".join("|".join(row.strip("|").split("|")[::-1]) for row in NUMBERS.splitlines())
        result = score("carbon", paper(rotated), CARBON)
        self.assertTrue(result["table_ok"], result)
        truth = dict(CARBON, refs={"a": "a", "b": "Beta title"})
        result = score("carbon", paper(rotated).replace("Alpha title", ""), truth)
        self.assertEqual(result["references_correct"], 1)


if __name__ == "__main__":
    unittest.main()
