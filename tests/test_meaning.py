import json
import tempfile
import unittest
from pathlib import Path

from harness import evidence, meaning
from harness.chapters import ChapterFlow
from harness.config import REPO_ROOT
from harness.reading import read, parse
from harness.tools import WorkspaceToolRuntime


class MeaningTests(unittest.TestCase):
    def setUp(self):
        self.items = meaning.questions("# 小结\n\n差值为 5。\n\n结果存在不确定性。", "甲比乙多 5。")
        self.answers = [dict(id=q["id"], relation="supports", quote="甲比乙多 5", reason="两组差值可查。")
                        for q in self.items]
        self.answers[1].update(relation="insufficient", quote="", reason="这里没有误差信息。")

    def test_no_label_leak_or_position_based_merge(self):
        self.assertNotIn("private", meaning.prompt([dict(q, expected="private") for q in self.items]))
        rows = meaning.validate(self.items, self.answers[::-1])
        self.assertEqual([r["line"] for r in rows], [3, 5])
        self.assertEqual(rows[1]["relation"], "insufficient")
        result, receipts = meaning.assess(self.items, "offline", invoke=lambda *_: (json.dumps(self.answers), {}))
        self.assertEqual(result, rows)
        self.assertEqual(len(receipts), 1)

    def test_reject_fabricated_passage_stale_id_or_partial_response(self):
        a, b = self.answers
        for answers in ([a], [a, a], [dict(a, quote=""), b], [dict(a, quote="甲比乙少"), b],
                        [dict(a, id="unknown"), b], [dict(a, relation="correct"), b]):
            with self.assertRaises(ValueError):
                meaning.validate(self.items, answers)
        with self.assertRaises(ValueError):
            meaning.validate(meaning.questions("差值为 5。\n结果存在不确定性。", "材料已更新。"), self.answers)
        with self.assertRaises(ValueError):
            parse('{"relation":"supports","relation":"other"}')

    def test_old_failure_without_numbers_or_citation_reaches_the_local_desks(self):
        base = REPO_ROOT / "docs/validation"
        cases = parse(read(base / "meaning/cases.json"))
        sentence = cases[0]["sentence"]
        text = read(base / "paper-bench/runs/carbon-1-harness/round-1.md")
        self.assertIn(sentence, text)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packet = evidence.build(WorkspaceToolRuntime(root), text, "test")
            row, = [r for r in packet["links"] if r["sentence"] == sentence]
            self.assertNotEqual(row["status"], "supports")
            self.assertIn("相差", row["reason"])
            self.assertEqual(text.count("\n", 0, row["start"]) + 1, 68)
            paper = root / "04_drafts/paper.md"
            paper.parent.mkdir()
            paper.write_bytes(("## 讨论\n\n" + sentence).encode())
            view = ChapterFlow(root).resume()
            self.assertIn("相差", str(view["chapters"][0]["notes"]))
            self.assertFalse(view["can_export"])


if __name__ == "__main__":
    unittest.main()
