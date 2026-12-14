"""Real chapter checkpoints and exports, with fixed local responses for model actions."""
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from harness.chapters import ChapterFlow
from scripts.build_evidence_example import prepare
from scripts.check_chapter_flow import OFFLINE, PAPER, PREVIEW, REPORT, exercise


class ChapterFlowAcceptanceTests(unittest.TestCase):
    def test_replay_the_two_agent_drafts_and_reproduce_review(self):
        saved = REPORT.parent / "agent"
        combined = (saved / "merged.md").read_text(encoding="utf-8")
        results, discussion = re.split(r"(?m)(?=^## )", combined)[1:]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare(root, "offline-fixture")
            (root / "03_backbone/04_outline.md").write_bytes((saved / "outline.md").read_bytes())
            flow = ChapterFlow(root)
            state = flow.status("outline")
            for row, draft in zip(state["chapters"], [results, discussion]):
                flow = ChapterFlow(root)
                req = flow.request(row["id"], mode="outline")
                self.assertEqual(req["version"], state["version"])
                self.assertEqual("lda2012survey" in req["context"], row["kind"] == "discussion")
                self.assertNotIn("根据 2011—2012 年华盛顿共享单车的逐日汇总表", req["context"])
                state = flow.step("submit", mode="outline", chapter_id=row["id"],
                                  version=req["version"], candidate=draft)
            first, second = state["chapters"]
            self.assertEqual(first["status"], "review")
            self.assertEqual(first["notes"], ["请核对新增数字 17, 205.2, 2113.5, 881.2"])
            self.assertEqual(second["status"], "ready")
            self.assertFalse(state["can_export"])
            approved = flow.step("accept", mode="outline", chapter_id=first["id"], version=state["version"])
            state = flow.step("export", mode="outline", version=approved["version"])
            self.assertEqual((root / state["export_path"]).read_text(encoding="utf-8").rstrip(), combined.rstrip())

    def test_resume_selective_recheck_and_public_preview(self):
        report, snapshots = exercise()
        self.assertEqual(report, json.loads(REPORT.read_bytes()))
        self.assertEqual(snapshots, json.loads(PREVIEW.read_bytes()))
        self.assertEqual([row["title"] for row in report["chapters"] if row["rechecked"]],
                         ["摘要", "3　结果", "4　讨论", "5　结论"])
        for state in snapshots.values():
            self.assertEqual(state["version"], "")
            for chapter in state["chapters"]:
                self.assertFalse(chapter["run_id"])
                self.assertTrue(0 < len(chapter["text"]) < 400)
        self.assertNotIn(OFFLINE["api_key"], json.dumps(snapshots))

    def test_two_replayed_revisions_use_their_own_context_and_survive_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            prepare(workspace, "offline-fixture")
            paper = workspace / PAPER
            original = paper.read_bytes()
            sections = re.split(r"(?m)(?=^## )", original.decode())[1:]
            changes = [
                (1, "本文关注同一套早期运营记录中三个相互关联的问题。", "本文用同一套早期记录回答三个相关问题。"),
                (5, "全期数据中，", "合并两年数据后，"),
            ]
            saved = {}
            for index, before, after in changes:
                # Re-open rather than carrying any in-memory state from the previous writer.
                flow = ChapterFlow(workspace)
                state = flow.status()
                chapter = state["chapters"][index]
                self.assertIn(before, sections[index])
                response = sections[index].replace(before, after)
                with patch("harness.orchestrator.OpenAICompatClient.stream_chat",
                           return_value=[{"type": "content", "delta": response}]) as model:
                    revised = flow.step("write", version=state["version"], chapter_id=chapter["id"],
                                        provider_config=OFFLINE)
                model.assert_called_once()
                prompt = model.call_args.args[0][-1]["content"]
                self.assertIn(sections[index].strip(), prompt)
                self.assertNotIn("早晚六个钟点均有记录的日期共 725 天", prompt)
                if index == 1:
                    self.assertIn("[@buck2013users]", prompt)
                    self.assertNotIn("1232.3", prompt)
                else:
                    self.assertIn("C04", prompt)
                    self.assertNotIn("[@buck2013users]", prompt)
                saved[index] = revised["chapters"][index]["run_id"]
                self.assertTrue(saved[index])
            latest = ChapterFlow(workspace).status()
            for index, _, replacement in changes:
                row = latest["chapters"][index]
                self.assertTrue(row["drafted"])
                self.assertIn(replacement, row["text"])
                self.assertEqual(row["run_id"], saved[index])
            self.assertEqual(paper.read_bytes(), original)
            self.assertFalse(latest["can_export"])  # Six chapters have not been reviewed yet.
