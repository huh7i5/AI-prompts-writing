"""Regression cases for the author-supplied reference tables, separate from the original trial."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from harness.chapters import ChapterFlow
from harness.config import ProviderConfig
from harness.orchestrator import WritingHarnessOrchestrator
from harness.paper_bench import ROOT, load, read, workspace
from harness.paper_controls import _samples
from harness.tools import WorkspaceToolRuntime
from harness.verified_tables import CONFIG

TABLE = "| 站点 | 增量 |\n| --- | --- |\n| 甲 | -2.00 |"
PAPER = "# 调查\n\n## 引言\n\n研究站点流量。\n\n## 结果\n\n"


class VerifiedTableFlowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / CONFIG).parent.mkdir()
        self.paper = self.root / "04_drafts/paper.md"
        self.paper.parent.mkdir()
        self.flow = ChapterFlow(self.root)

    def configure(self, amount="-2.00"):
        spec = dict(name="流量", key="站点", numeric=["增量"], required=True,
                    rows=[{"站点": "甲", "增量": amount}])
        (self.root / CONFIG).write_text(json.dumps(dict(schema_version=1, tables=[spec])), encoding="utf-8")

    def test_known_correct_values_change_only_the_two_previous_misses(self):
        for case in ("carbon", "speeches"):
            base = ROOT / "cases" / case
            truth = load(base / "truth.json")
            folder = self.root / case
            workspace(folder, case)
            header, *rows = truth["expected_table"]
            config = load(ROOT / "checks" / case / CONFIG)
            self.assertEqual(config["tables"][0]["rows"], [dict(zip(header, r)) for r in rows])
            (folder / CONFIG).parent.mkdir()
            (folder / CONFIG).write_text(json.dumps(config), encoding="utf-8")
            for variant, text in _samples(case, truth, read(base / "brief.md")).items():
                with self.subTest(case=case, variant=variant):
                    report = WorkspaceToolRuntime(folder).gate_draft_style(text, mode="draft")
                    expected = {"clean": [], "unknown_citation": ["UNREGISTERED_DRAFT_CITATION"],
                                "table_error": ["VERIFIED_TABLE_VALUE"]}[variant]
                    self.assertEqual(report["status"], "BLOCKED" if expected else "PASS")
                    self.assertEqual(report["blocker_count"], len(expected))
                    self.assertEqual([item["code"] for item in report["findings"]], expected)

    def test_a_private_value_never_enters_a_repair_prompt(self):
        self.configure("37941.53")
        client = Mock()
        client.stream_chat.return_value = [{"type": "content", "delta": TABLE}]
        engine = WritingHarnessOrchestrator(self.root, client_factory=lambda _: client)
        events = list(engine.run_stream(provider_cfg=ProviderConfig(provider="offline", model="unused"),
                                        task_id="5.1", source_text="", assembled_prompt="写研究结果。"))
        client.stream_chat.assert_called_once()
        self.assertNotIn("37941.53", str(client.stream_chat.call_args))
        gate, = [item["data"] for item in events if item["event"] == "gate_report"]
        self.assertEqual(gate["findings"][0]["expected"], "37941.53")
        self.assertFalse(gate["will_auto_fix"])
        self.assertEqual(events[-1]["data"]["gate_status"], "BLOCKED")

    def test_a_change_invalidates_only_the_table_chapter_and_stops_export(self):
        self.configure()
        self.paper.write_bytes((PAPER + TABLE + "\n").encode())
        view = self.flow.resume()
        self.assertTrue(view["can_export"], view)
        self.configure("2.00")
        changed = self.flow.status()
        self.assertEqual([c["status"] for c in changed["chapters"]], ["ready", "stale"])
        self.assertFalse(changed["can_export"])
        result = self.flow.resume()
        self.assertEqual(result["chapters"][1]["status"], "blocked")
        self.assertIn("核定", str(result["chapters"][1]["notes"]))
        with self.assertRaises(ValueError):
            self.flow.step("export", version=result["version"])

    def test_missing_required_table_is_checked_across_the_assembled_paper(self):
        self.configure()
        self.paper.write_bytes((PAPER + "仅描述站点。\n").encode())
        view = self.flow.resume()
        self.assertTrue(all(c["status"] == "ready" for c in view["chapters"]))
        self.assertFalse(view["can_export"])
        self.assertIn("未找到核定表", view["export_errors"][0])
        with self.assertRaisesRegex(ValueError, "未找到核定表"):
            self.flow.step("export", version=view["version"])


if __name__ == "__main__":
    unittest.main()
