"""Warnings for narrow quantitative ambiguities are not automatic verdicts."""
import unittest
from pathlib import Path

from harness.claim_flags import warning
from harness.evidence import sentences


class ClaimFlagTests(unittest.TestCase):
    def test_gap_and_change(self):
        for sentence in (
            "若关注重新归属排放后两国相距多少吨，应比较绝对差变化量。",
            "要看两市房价差距有多大，就应使用差距的变化量。",
            "不同学校平均分相差多少分，应该看变化率。",
            "调整后的差距等于差距的变化量。",
            "用差距的改变量来衡量改造后两站相距多远。",
            "To determine how far apart the groups are, compare the change in the gap.",
            "The size of the gap is measured by the percentage change in the gap.",
            "The current gap equals the change in the gap.",
        ):
            with self.subTest(sentence=sentence):
                self.assertIn("差距改变", warning(sentence))

    def test_proportions_and_units(self):
        for sentence in (
            "增长率为 6.5 公斤。",
            "客运量的变化率约为−2.4 万吨。",
            "The growth rate was 15 dollars.",
        ):
            with self.subTest(sentence=sentence):
                self.assertIn("单位", warning(sentence))
        for sentence in ("从 75% 提高到 82%，提高了 7%。", "由 40％ 降至 32％，下降 8％。",
                         "The share rose from 25% to 35%, up 10%."):
            with self.subTest(sentence=sentence):
                self.assertIn("百分点", warning(sentence))

    def test_correct_qualifications(self):
        for sentence in (
            "若关注两市相差多少元，不能用差距变化量。",
            "相差多少吨，要看当年的差值，变化量另列。",
            "两市相距多少公里，用变化率看不出来。",
            "若要判断差距变化了多少，应看差距变化量。",
            "比较两地的差距大小和变化率。",
            "两地区增量相差多少，应比较变化量。",
            "变化率为 2.1%，实际增量为 15 吨。",
            "从 75% 上升到 82%，提高了7个百分点。",
            "由 20% 增长到 24%，增长 20%。",
            "从 99% 提高到 100%，提高 1%。",
            "The rate of change was 3 kg/day.",
            "The rate of change was 3 kg per day.",
            "Do not use the change in the gap to measure how far apart they are.",
            "To see how large the gap is, use the difference; report the change separately.",
        ):
            with self.subTest(sentence=sentence):
                self.assertEqual(warning(sentence), "")

    def test_archived_manuscripts(self):
        folder = Path(__file__).resolve().parents[1] / "docs/validation/paper-bench/runs"
        files = sorted(folder.glob("*/round-1.md"))
        self.assertEqual(len(files), 12)
        flagged = [(p.parent.name, s) for p in files
                   for s, _ in sentences(p.read_text(encoding="utf-8")) if warning(s)]
        self.assertEqual(flagged, [
            ("carbon-1-harness", "若关注重新归属排放后两国相距多少吨，应比较绝对差变化量。")
        ])


if __name__ == "__main__":
    unittest.main()
