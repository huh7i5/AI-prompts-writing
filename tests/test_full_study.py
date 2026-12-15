"""Check the live writing defaults offline. The old short trial must replay unchanged."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from harness import study
from harness.reading import parse, read


PAPER = """# 调查题名
## 摘要
甲。
## 引言
乙 [@record]。
## 材料与方法
### 记录步骤
丙。
## 结果
丁。

| 站点 | 流量 |
| --- | --- |
| 上游 | 高 |

## 讨论
戊。
## 结论
己。
## 参考文献
[@record] 站点调查"""


class FullStudyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "project.json"
        self.project.write_text(json.dumps(dict(idea="站点调查", materials={
            "record": dict(title="站点调查", text="调查记录了站点流量。")})), encoding="utf-8")

    def cli(self, target, *options):
        argv = ["study", "--workspace", str(self.root / target), *options]
        with patch("sys.argv", argv), redirect_stdout(io.StringIO()) as stream:
            study.main()
        return stream.getvalue()

    def test_standard_drafting_and_revision_check_prose_without_forcing_padding(self):
        prompts = {}

        def recorded(name, prompt, model):
            self.assertNotIn(name, prompts)
            prompts[name] = prompt
            if name == "01-topic":
                return json.dumps({key: "站点调查" for key in (
                    "question", "query", "counter", "search", "alternative", "limits")}), {}
            if name == "02-design":
                return "依据站点调查进行比较。", {}
            if name == "03-draft":
                return PAPER, {}
            if name == "05-revision":
                return PAPER.replace("戊。", "戊庚。") + "\n<!-- RESPONSE -->\n补充讨论。", {}
            if name.endswith("-reader"):
                return json.dumps(dict(findings=[], challenge="能否复核？", strength="用词准确。")), {}
            data = parse(prompt.split(study.meaning.INSTRUCTION)[1])
            return json.dumps([dict(id=q["id"], relation="other", quote="", reason="测试句。")
                               for q in data["sentences"]]), {}

        with patch.object(study.Session, "call", side_effect=recorded):
            console = self.cli("paper", "--project", str(self.project), "--live")
        self.assertEqual(len(prompts), 8)
        self.assertIn("已有研究", prompts["02-design"])
        for key in ("03-draft", "05-revision"):
            self.assertIn("5000 至 7500", prompts[key])
            self.assertNotIn("1500 至 2000", prompts[key])
        self.assertIn("替代解释", prompts["03-draft"])
        self.assertIn("三级小标题", prompts["03-draft"])
        result = parse(read(self.root / "paper/05_audit/result.json"))
        self.assertEqual(result["status"], "AUTHOR_REVIEW")
        self.assertEqual((result["initial"]["han_chars"], result["revised"]["han_chars"]), (6, 7))
        for text in (console, read(self.root / "paper/README.md")):
            self.assertIn("初稿 6 字，返修稿 7 字", text)
            self.assertIn("未到 5000 字", text)
        result["rechecked"] = {"han_chars": 5000}
        self.assertNotIn("未到", study.length_note(result))

    def test_switching_between_short_and_standard_fails_before_reusing_a_checkpoint(self):
        options = ["--project", str(self.project), "--live"]
        with patch.object(study, "run", return_value={"status": "DESIGN"}) as run:
            self.cli("short", *options, "--short")
            self.assertTrue(run.call_args.args[0].short)
            self.cli("standard", *options)
            self.assertFalse(run.call_args.args[0].short)
            with self.assertRaisesRegex(ValueError, "--short"):
                self.cli("short", *options)
            with self.assertRaisesRegex(ValueError, "--short"):
                self.cli("standard", *options, "--short")
            self.assertEqual(run.call_count, 2)

    def test_offline_demo_retains_all_saved_prompts_and_old_byte_exact_summary(self):
        with patch("harness.readonly_model.shutil.which", side_effect=AssertionError("demo called model")):
            self.cli("demo", "--demo")
        result = self.root / "demo/05_audit/result.json"
        self.assertEqual(result.read_bytes(), (study.DEMO / "05_audit/result.json").read_bytes())
        self.assertNotIn("paper_format", parse(read(self.root / "demo/study.json")))


if __name__ == "__main__":
    unittest.main()
