"""Changing one fact must leave chapters with unrelated sources untouched."""
import json
import tempfile
import unittest
from pathlib import Path

from harness.chapter_inputs import plan, rebind, split_markdown
from harness.evidence import CLAIMS, LITERATURE, MAP
from harness.tools import WorkspaceSandboxError, WorkspaceToolRuntime
from scripts.build_evidence_example import prepare


class ChapterInputTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.rt = WorkspaceToolRuntime(self.root)

    def write(self, path, content):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
        target.write_bytes(content.encode())
        return target

    def chapters(self):
        return plan(self.rt)["chapters"]

    def test_native_outline_presets_select_real_chapters_and_exclude_checklists(self):
        for preset, kinds in {
            "journal_zh": "abstract intro methods results discussion",
            "journal_en": "abstract intro general methods results discussion",
            "thesis_zh": "abstract intro general methods results conclusion",
            "review": "methods results discussion conclusion",
        }.items():
            with self.subTest(preset=preset):
                rt = WorkspaceToolRuntime(self.root / preset)
                rt.init_workspace(preset=preset, title="研究题目")
                doc = plan(rt, outline=True)
                self.assertEqual(doc["preamble"], "# 研究题目\n\n")
                self.assertEqual([ch["kind"] for ch in doc["chapters"]], kinds.split())
                for ch in doc["chapters"]:
                    self.assertTrue(ch["heading"].startswith("## "))
                    self.assertNotIn("清单", ch["heading"])
                    self.assertNotIn("## 待补齐", ch["raw"])
                    self.assertNotIn("专项自查清单", ch["raw"])

    def test_lossless_boundaries_ignore_fences_and_title_numbers(self):
        preamble = "\ufeff# 标题\r\n\r\n"
        intro = "## 第1章 绪论（研究问题）\r\n\r\n````md\r\n## not a chapter\r\n```\r\n## also code\r\n````\r\n"
        methods = "## 二、数据与方法\r\n### 样本来源\r\n方法说明。\r\n\r\n"
        results = "## III. Results\r\n英文。"
        text = preamble + intro + methods + results
        self.write("04_drafts/paper.md", text)
        p = plan(self.rt)
        self.assertEqual(p["preamble"], preamble)
        self.assertEqual(p["preamble"] + "".join(ch["raw"] for ch in p["chapters"]), text)
        self.assertEqual([ch["kind"] for ch in p["chapters"]], ["intro", "methods", "results"])
        self.assertEqual(p["chapters"][1]["raw"], methods)
        self.assertEqual(p["chapters"][1]["heading"], "## 二、数据与方法")
        self.write("04_drafts/paper.md", preamble + methods + intro.replace("第1章", "第2章") + results)
        self.assertEqual(p["chapters"][0]["id"], self.chapters()[1]["id"])

    def test_duplicate_titles_do_not_swap_after_reordering(self):
        left, right = "## 结果\n甲。\n\n", "## 结果\n乙。\n\n"
        self.write("04_drafts/paper.md", left + right)
        first, second = self.chapters()
        self.assertNotEqual(first["id"], second["id"])
        self.write("04_drafts/paper.md", right + left)
        self.assertEqual(self.chapters(), [second, first])
        self.write("04_drafts/paper.md", left + left)
        with self.assertRaises(ValueError):
            self.chapters()

    def test_combined_sections_and_single_chapter_validation(self):
        self.write(CLAIMS, {"claims": [
            {"claim_id": "A", "target_sections": ["结果"]},
            {"claim_id": "B", "target_sections": ["discussion"]}]})
        for title in ("## 3　结果与讨论", "## Results and Discussion", "## Results & Discussion"):
            self.write("04_drafts/paper.md", title + "\n~~~\n## Section\n[@unknown]\n~~~\n")
            row, = self.chapters()
            self.assertEqual(row["claims"], ["A", "B"])
            self.assertEqual(row["kind"], "results")
            self.assertFalse(row["missing"])
            self.assertEqual(len(split_markdown(row["raw"], level=2)[1]), 1)
        with self.assertRaises(ValueError):
            split_markdown("## Methods\n# Other", level=2)
        _, parts = split_markdown("# Methods\n## Nested\nDetail", level=1)
        self.assertEqual(len(parts), 1)

    def test_missing_or_malformed_outline(self):
        with self.assertRaises(FileNotFoundError):
            plan(self.rt, outline=True)
        self.write("03_backbone/04_outline.md", "# 大纲\n无章节标题")
        with self.assertRaises(ValueError):
            plan(self.rt, outline=True)
        self.write("03_backbone/04_outline.md", "# 1 Introduction\nNotes\n# 2 Discussion\nNotes")
        data = plan(self.rt, outline=True)
        self.assertEqual(data["path"], "03_backbone/04_outline.md")
        self.assertEqual([ch["kind"] for ch in data["chapters"]], ["intro", "discussion"])

    def test_real_study_targets_and_only_affected_sections(self):
        prepare(self.root, "test")
        before = self.chapters()
        self.assertEqual([ch["kind"] for ch in before],
                         ["abstract", "intro", "methods", "results", "discussion", "conclusion", "appendix", "appendix"])
        self.assertTrue(all(not ch["missing"] for ch in before))
        self.assertEqual(before[2]["claims"], ["C03"])
        self.assertEqual(before[3]["claims"], ["C01", "C02", "C03", "C04"])
        self.assertIn("1232.297", before[0]["context"])
        self.assertNotIn("1232.297", before[2]["context"])
        self.assertIn("lda2012survey", before[4]["evidence_ids"])
        original = "02_evidence/hour-results.json"
        data = json.loads((self.root / original).read_bytes())
        data["six_hour_days"]["periods"]["both_windows"]["registered"]["working_minus_nonworking"] *= -1
        self.write(original, data)
        changed = [ch["kind"] for old, ch in zip(before, self.chapters()) if old["dependencies"] != ch["dependencies"]]
        self.assertEqual(changed, ["abstract", "results", "discussion", "conclusion"])

    def test_json_fields_and_ledger_updates_are_scoped(self):
        self.write("04_drafts/paper.md", "## 第1章 结果\n甲。\n## 第2章 讨论\n乙。")
        claims = [{"claim_id": "C1", "target_sections": ["results_1.1"], "claim_text": "First fact.",
                   "bound_evidence_ids": ["E1"], "scope_and_limitations": "Limit A"},
                  {"claim_id": "C2", "target_sections": ["第2章"], "claim_text": "Other fact.",
                   "bound_evidence_ids": ["E2"]}]
        items = [{"evidence_id": "E1", "source_location": "02_evidence/results.json#/a~1b/1"},
                 {"evidence_id": "E2", "source_location": "results.json: separate.value"}]
        self.write(CLAIMS, {"claims": claims, "evidence_items": items})
        self.write("02_evidence/results.json", {"a/b": [4, 7], "separate": {"value": 17}})
        first, second = self.chapters()
        self.assertIn("Limit A", first["context"])
        self.assertNotIn("Other fact", first["context"])
        self.assertIn(" = 7", first["context"])
        self.assertEqual(second["claims"], ["C2"])
        self.write("02_evidence/results.json", {"a/b": [4, 8], "separate": {"value": 17}})
        after = self.chapters()
        self.assertNotEqual(first["dependencies"], after[0]["dependencies"])
        self.assertEqual(second, after[1])
        claims[1]["scope_and_limitations"] = "Limit B"
        self.write(CLAIMS, {"claims": claims, "evidence_items": items})
        self.assertEqual(after[0], self.chapters()[0])
        self.assertNotEqual(after[1]["dependencies"], self.chapters()[1]["dependencies"])
        self.write("02_evidence/results.json", {"a/b": [], "separate": {"value": 17}})
        self.assertIn("Missing field: 02_evidence/results.json#/a~1b/1", self.chapters()[0]["missing"])

    def test_rebind_preserves_original_and_adds_new_citations_and_evidence(self):
        self.write("04_drafts/paper.md", "## Introduction\nPrior text [@first].\n## Results\nData.")
        self.write(LITERATURE, {"entries": [{"ref_id": "first", "title": "Original"},
                                            {"ref_id": "other", "title": "Second",
                                             "fulltext_index": {"file_path": "texts/second.md"}}]})
        self.write("01_literature/texts/second.md", "A finding.")
        self.write(CLAIMS, {"claims": [{"claim_id": "C1", "target_sections": ["results"],
                                        "bound_evidence_ids": ["T1"]}],
                            "evidence_items": [{"evidence_id": "T1", "source_location": "table.csv"}]})
        self.write("02_evidence/table.csv", "value\n1\n")
        original = self.chapters()[0]
        candidate = "Added result C1 [@other]."
        rebound = rebind(self.rt, original, candidate)
        self.assertIn("Reference first", rebound["dependencies"])
        self.assertIn("Reference other", rebound["dependencies"])
        self.assertIn("02_evidence/table.csv", rebound["dependencies"])
        self.assertIn("01_literature/texts/second.md", rebound["dependencies"])
        self.assertEqual(original, self.chapters()[0])
        self.assertNotIn("Second", original["context"])
        self.write("01_literature/texts/second.md", "Updated.")
        self.assertNotEqual(rebound, rebind(self.rt, original, candidate))
        self.assertEqual(original, self.chapters()[0])
        self.assertIn("Missing reference: unknown", rebind(self.rt, original, "[@unknown]")["missing"])

    def test_unregistered_claims_can_use_a_mapped_result(self):
        self.write("04_drafts/paper.md", "## 结果\n完成了 20 次。\n## 讨论\n本研究范围有限。")
        self.write(MAP, {"bindings": [{"claim_id": "C1", "sentence": "完成了 20 次。",
                                       "sources": [{"id": "T1", "path": "02_evidence/result.json",
                                                    "pointer": "/count", "inputs": [{"path": "02_evidence/count.csv"}]}]}]})
        self.write("02_evidence/result.json", {"count": 20})
        first, second = self.chapters()
        self.assertEqual(first["missing"], ["Missing file: 02_evidence/count.csv"])
        self.assertFalse(second["missing"])
        self.assertEqual(first["evidence_ids"], ["T1"])
        self.assertIn(" = 20", first["context"])
        self.write("02_evidence/count.csv", "count\n20\n")
        self.assertEqual(self.chapters()[0]["missing"], [])

    def test_outside_files_and_duplicate_ids_are_rejected(self):
        self.write("04_drafts/paper.md", "## Results\nEvidence C1.")
        claim = {"claim_id": "C1", "bound_evidence_ids": ["E1"]}
        for path in ["../secret.csv", "02_evidence/../../secret.json#/x", r"C:\outside\private.csv"]:
            with self.subTest(path=path):
                self.write(CLAIMS, {"claims": [claim], "evidence_items": [{"evidence_id": "E1", "source_location": path}]})
                with self.assertRaises(WorkspaceSandboxError):
                    self.chapters()
        self.write(CLAIMS, {"claims": [claim, claim]})
        with self.assertRaises(ValueError):
            self.chapters()
        self.write(CLAIMS, {"claims": [claim]})
        self.assertEqual(self.chapters()[0]["missing"], ["Missing evidence: E1"])

    def test_outline_can_select_mapped_data_before_a_sentence_is_drafted(self):
        self.write("03_backbone/04_outline.md", "## 1. Introduction\nNotes\n## 2. Results\nNotes")
        binding = {"claim_id": "C1", "sentence": "Twenty respondents participated.",
                   "target_sections": ["结果"], "sources": [
                       {"id": "T1", "path": "02_evidence/study.json", "pointer": "/n"}]}
        self.write(MAP, {"bindings": [binding]})
        self.write("02_evidence/study.json", {"n": 20})
        intro, results = plan(self.rt, outline=True)["chapters"]
        self.assertEqual(intro["evidence_ids"], [])
        self.assertEqual(results["evidence_ids"], ["T1"])
        self.assertIn("study.json#/n = 20", results["context"])

    def test_pointer_changes_are_local_but_repinning_a_source_requires_review(self):
        self.write("04_drafts/paper.md", "## 结果\n甲。\n## 讨论\n乙。")
        bindings = [
            {"claim_id": name, "sentence": sentence,
             "sources": [{"id": name, "path": "02_evidence/study.json", "pointer": "/" + name, "sha256": "old"}]}
            for name, sentence in (("a", "甲。"), ("b", "乙。"))]
        self.write(MAP, {"bindings": bindings})
        self.write("02_evidence/study.json", {"a": 1, "b": 2})
        before = self.chapters()
        self.write("02_evidence/study.json", {"a": 3, "b": 2})
        changed = self.chapters()
        self.assertNotEqual(before[0]["dependencies"], changed[0]["dependencies"])
        self.assertEqual(before[1], changed[1])
        for entry in bindings:
            entry["sources"][0]["sha256"] = "new"
        self.write(MAP, {"bindings": bindings})
        for prior, after in zip(changed, self.chapters()):
            self.assertNotEqual(prior["dependencies"], after["dependencies"])
