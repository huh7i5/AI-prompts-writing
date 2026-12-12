"""Exercise the installed style gate on the published paper and its raw-data checker."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from harness.tools import WorkspaceToolRuntime


EXAMPLE = Path(__file__).resolve().parents[1] / "docs/examples/capital-bikeshare"
PAPER = (EXAMPLE / "paper.md").read_text(encoding="utf-8")
ROW = "| 两年合并 | 500/231 | −764.6 | +1019.2 | +254.7 |"


class TableFidelityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name)
        self.runtime = WorkspaceToolRuntime(self.workspace)

    def gate(self, source, draft, mode="polish"):
        return self.runtime.gate_draft_style(draft, mode=mode, source_text=source)

    def test_published_paper_and_counterfactuals_against_raw_files(self):
        self.assertEqual(PAPER.count(ROW), 1)
        variants = [
            (ROW, []),
            (ROW.replace("−764.6 | +1019.2", "+1019.2 | −764.6"), ["临时用户差值", "注册用户差值"]),
            (ROW.replace("−764.6", "+764.6"), ["临时用户差值"]),
        ]
        for row, columns in variants:
            with self.subTest(row=row):
                draft = PAPER.replace(ROW, row)
                report = self.gate(PAPER, draft)
                self.assertEqual(report["status"], "BLOCKED" if columns else "PASS")
                self.assertEqual(report["table_fidelity"],
                                 dict(source_tables=3, matched_tables=3, source_numeric_cells=47, compared_cells=47))
                errors = [f for f in report["findings"] if f["code"] == "TABLE_VALUE_CHANGED"]
                self.assertEqual([f["column"] for f in errors], columns)
                for finding in errors:
                    self.assertEqual(finding["row"], "两年合并")
                    self.assertEqual(draft.splitlines()[finding["line"] - 1], row)

                path = self.workspace / "candidate.md"
                path.write_text(draft, encoding="utf-8")
                check = subprocess.run([sys.executable, "-X", "utf8", str(EXAMPLE / "check_paper.py"), "--paper", str(path)],
                                       capture_output=True, encoding="utf-8")
                self.assertEqual(check.returncode == 0, not columns)
                if columns:
                    self.assertIn("ValueError: 观察期 / 两年合并:", check.stderr)
                else:
                    self.assertIn("Verified 13 labeled rows in 3 tables", check.stdout)

    def test_composite_keys_reordered_rows_columns_format_and_fences(self):
        source = "| year | group | change |\n| --- | --- | --- |\n| 2012 | A\\|B | −8.5 |\n| 2012 | C | +4.2 |"
        draft = "change | **group** | year\n---: | :--- | ---\n4.2 | C | 2012\n-8.5 | A\\|B | 2012"
        report = self.gate(source + "\n\n~~~md\n" + source + "\n~~~", draft)
        self.assertEqual(report["status"], "PASS", report)
        self.assertEqual(report["table_fidelity"]["compared_cells"], 2)

    def test_partial_duplicate_or_renamed_tables_report_coverage(self):
        source = "| group | n |\n| --- | --- |\n| A | 7 |\n| B | 7 |"
        for draft, compared in [(source.split("\n| B")[0], 1), (source + "\n| B | 7 |", 1),
                                (source.replace("group", "sample"), 0), (source + "\n\n" + source, 0)]:
            with self.subTest(draft=draft):
                report = self.gate(source, draft)
                self.assertEqual(report["status"], "WARN")
                self.assertEqual(report["table_fidelity"]["compared_cells"], compared)
                self.assertIn("TABLE_COMPARISON_PARTIAL", [f["code"] for f in report["findings"]])
        ambiguous = "| group | n | n |\n| --- | --- | --- |\n| A | 7 | 8 |"
        report = self.gate(ambiguous, ambiguous)
        self.assertEqual(report["status"], "WARN")
        self.assertEqual(report["table_fidelity"]["compared_cells"], 0)

    def test_only_source_preserving_modes_bind_table_labels(self):
        source = "| group | delta |\n| --- | --- |\n| A | 4.2 |\n| B | -4.2 |"
        swapped = source.replace("A | 4.2", "A | -4.2").replace("B | -4.2", "B | 4.2")
        for mode in ("polish", "anti-slop", "anti-defensive"):
            self.assertEqual(self.gate(source, swapped, mode)["status"], "BLOCKED")
        for mode in ("translate", "draft", "structure", "grammar-only"):
            self.assertNotIn("table_fidelity", self.gate(source, swapped, mode))


if __name__ == "__main__":
    unittest.main()
