"""Invariants for local chapter handoff, review, and export."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from harness.chapters import ChapterConflict, ChapterFlow
from harness.config import ProviderConfig
from harness.evidence import MAP
from scripts.build_evidence_example import prepare


class ChapterSafetyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.flow = ChapterFlow(self.root)

    def save(self, name, text):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode())
        return target

    def step(self, action, view=None, index=0, **opts):
        view = view or self.flow.status()
        return self.flow.step(action, mode=view["mode"], version=view["version"],
                              chapter_id=view["chapters"][index]["id"], **opts)

    def test_cli_handoff_preserves_review_and_original(self):
        outline = self.save("03_backbone/04_outline.md",
                            "# 标题\n\n## 引言\n\n阐明问题。\n\n## 方法\n\n不应发出的实验材料。\n")
        self.save("00_project_spec.json", '{"private_note": "personal details"}')

        def cli(*args, success=True):
            cmd = [sys.executable, "-X", "utf8", "-m", "harness.chapters",
                   "--workspace", str(self.root), "--mode", "outline", *args]
            response = subprocess.run(cmd, capture_output=True, encoding="utf-8")
            self.assertEqual(response.returncode == 0, success, response.stderr)
            return json.loads(response.stdout) if success else response.stderr

        state = cli("status")
        key = state["chapters"][0]["id"]
        request = cli("request", "--chapter", key)
        self.assertNotIn("不应发出", str(request))
        self.assertNotIn("personal details", str(request))
        candidate = self.save("chapter.md", "## 引言\n\n这项研究覆盖 34 个车站。")
        args = ["submit", "--chapter", key, "--version", request["version"], "--candidate", str(candidate)]
        submitted = cli(*args)
        self.assertEqual(submitted["chapters"][0]["status"], "review")
        self.assertIn("34 个车站", cli("request", "--chapter", key)["context"])
        self.assertNotIn("34 个车站", outline.read_text(encoding="utf-8"))
        self.assertIn("刷新", cli(*args, success=False))
        checked = self.step("check", submitted)
        self.assertEqual(checked["chapters"][0]["status"], "review")
        self.assertEqual(self.flow.resume(mode="outline")["version"], checked["version"])
        with self.assertRaises(ValueError):
            self.step("export", checked)
        self.assertEqual(self.step("accept", checked)["chapters"][0]["status"], "ready")

    def test_only_real_single_chapter_drafts_can_advance_an_outline(self):
        self.save("03_backbone/04_outline.md", "# 项目\n\n## 引言\n\n说明问题。\n")
        state = self.flow.status("outline")
        with self.assertRaises(ValueError):
            self.step("check", state)
        for candidate in ["说明问题。", "## 引言\n", "## 题外话\n内容。", "甲。\n## 方法\n乙。", "甲。\n~~~\n乙"]:
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                self.step("submit", state, candidate=candidate)
        self.assertEqual(self.flow.status("outline"), state)
        blocked = self.step("submit", state, candidate="研究对象为[待补]。")
        self.assertEqual(blocked["chapters"][0]["status"], "blocked")
        with self.assertRaises(ValueError):
            self.step("accept", blocked)

    def test_project_stage_and_appendices_restrict_generation(self):
        self.save("00_project_spec.json", '{"study_time_state": "pre-study"}')
        self.save("04_drafts/paper.md", "## 结果与讨论\n\n结果显示样本量为 12 人。\n## 参考文献\n\n题录。\n")
        for row in self.flow.status()["chapters"]:
            with self.assertRaises(ValueError):
                self.flow.request(row["id"])
        self.assertFalse(self.flow.resume()["can_export"])
        self.flow.rt.init_workspace(preset="thesis_zh", overwrite=True)
        state = self.flow.status("outline")
        self.assertEqual([row["status"] for row in state["chapters"]],
                         ["missing", "todo", "todo", "missing", "missing", "missing"])

    def test_changed_inputs_during_model_call_cannot_be_committed(self):
        paper = self.save("04_drafts/paper.md", "## 引言\n\n甲。\n")
        state = self.flow.status()

        def interrupt(*args):
            paper.write_bytes("## 引言\n\n乙。\n".encode())
            return "## 引言\n\n旧问题。", {"model": "offline", "rounds": [], "best_round": 1, "rolled_back": False}

        with patch("harness.chapter_review.write_chapter", side_effect=interrupt):
            with self.assertRaises(ChapterConflict):
                self.step("write", state)
        self.assertEqual(self.flow.status()["chapters"][0]["status"], "todo")
        self.assertFalse((self.root / ".harness/chapters/paper.json").exists())

    def test_failed_save_and_tampering_cannot_silently_replace_a_revision(self):
        self.save("04_drafts/paper.md", "## 方法\n\n按月汇总。\n")
        saved = self.step("submit", candidate="按自然月汇总。")
        with patch("harness.chapters._atomic", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.step("submit", saved, candidate="改为按日汇总。")
        self.assertEqual(ChapterFlow(self.root).status(), saved)
        run = saved["chapters"][0]["run_id"]
        self.save(f".harness/runs/{run}/draft.md", "unrelated")
        current = self.flow.resume()
        self.assertEqual(current["chapters"][0]["status"], "missing")
        self.assertFalse(current["can_export"])

    def test_preamble_and_structure_are_checked(self):
        self.save("04_drafts/paper.md", "# 标题\n\n[待补] [@unknown]\n\n## 引言\n\n短文。\n")
        state = self.flow.status()
        self.assertEqual(state["chapters"][0]["status"], "missing")
        self.save("04_drafts/paper.md", "# 标题\n\n## 引言\n\n### 车站\n\n概况。\n\n![图](map.png)\n")
        self.save("04_drafts/map.png", "fixture")
        draft = self.step("submit", candidate="概况。")
        self.assertEqual(draft["chapters"][0]["status"], "review")
        self.assertTrue(any("图片" in note for note in draft["chapters"][0]["notes"]))

    def test_export_never_overwrites_edited_files_or_assets(self):
        self.save("04_drafts/paper.md", "# 标题\n\n## 引言\n\n概况。\n\n![图](map.png)\n")
        self.assertEqual(self.flow.status()["chapters"][0]["status"], "missing")
        self.save("04_drafts/map.png", "fixture")
        exported = self.step("export", self.flow.resume())
        draft = self.root / exported["export_path"]
        image = next((draft.parent / "figures").glob("*.png"))
        for target in [image, draft]:
            original = target.read_bytes()
            target.write_bytes(b"edited")
            self.assertFalse(self.flow.status()["export_path"])
            with self.assertRaises(ChapterConflict):
                self.step("export")
            self.assertEqual(target.read_bytes(), b"edited")
            target.write_bytes(original)
        self.assertEqual(self.flow.status()["export_path"], exported["export_path"])

    def test_manual_denominator_edit_fails_even_on_first_open(self):
        prepare(self.root, "offline")
        binding = json.loads((self.root / MAP).read_bytes())["bindings"][0]
        self.save("04_drafts/paper.md", "## 摘要\n\n" + binding["example_sentence"] + "\n")
        result = self.flow.resume()
        self.assertEqual(result["chapters"][0]["status"], "blocked")
        self.assertIn("分母变化", str(result["chapters"][0]["notes"]))

    def test_confirmation_event_survives_an_offline_recheck(self):
        self.save("04_drafts/paper.md", "## 引言\n\n样本说明。\n")
        meta = dict(model="fixture", confirmation=True, best_round=1, rolled_back=False, rounds=[])
        with patch("harness.chapter_review.write_chapter", return_value=("## 引言\n\n样本说明。\n", meta)):
            state = self.step("write")
        self.assertEqual(state["chapters"][0]["status"], "review")
        self.assertEqual(self.step("check", state)["chapters"][0]["status"], "review")

    @patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-a", "OPENAI_API_KEY": "test-b"}, clear=True)
    def test_environment_credentials_are_scoped_to_the_exact_preset(self):
        parse = ProviderConfig.from_payload
        self.assertEqual(parse({"provider": "deepseek"}).api_key, "test-a")
        self.assertEqual(parse({"provider": "openai"}).api_key, "test-b")
        self.assertEqual(parse({"provider": "ollama"}).api_key, "ollama-local")
        for name in ["custom", "kimi", "openai", "deepseek", "other"]:
            self.assertFalse(parse({"provider": name, "base_url": "https://example.invalid/v1"}).api_key)
        self.assertFalse(parse({"provider": "kimi"}).api_key)
        self.save("04_drafts/paper.md", "## 方法\n\n按月汇总。\n")
        with patch("harness.orchestrator.OpenAICompatClient.stream_chat") as client:
            with self.assertRaises(ValueError):
                self.step("write", provider_config={"provider": "kimi"})
            client.assert_not_called()
