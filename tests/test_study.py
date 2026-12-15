"""Exercise the real project paths. A demo must stay offline, even on failure."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from harness.reading import parse, read, sha
from harness.study import (AUTHOR, REVIEWER, DEMO, Session, compute, finish, key_statements, local_checks,
                           numeric_correction, outcome, project_inputs, retrieve, run)


class StudyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.offline = Mock(side_effect=AssertionError("unexpected live request"))
        self.project, self.csv = project_inputs(DEMO / "project.json")

    def replay(self):
        return Session(self.root, self.project, self.csv, AUTHOR, REVIEWER, archive=DEMO, invoke=self.offline)

    def test_resume_saved_example_recomputes_the_table_and_rechecks_both_drafts(self):
        with patch("harness.study.discover", self.offline):
            plan = run(self.replay(), self.project, self.csv, plan_only=True)
            self.assertEqual(plan["status"], "DESIGN")
            self.assertFalse((self.root / "04_drafts/initial.md").exists())
            result = run(self.replay(), self.project, self.csv)
            self.assertEqual(run(self.replay(), self.project, self.csv), result)
        self.offline.assert_not_called()
        self.assertEqual(result["status"], "AUTHOR_REVIEW")
        self.assertNotEqual(result["initial_sha256"], result["revised_sha256"])
        for filename in ("04_drafts/initial.md", "05_audit/response.md"):
            self.assertEqual(read(self.root / filename), read(DEMO / filename))
        # The public revised.md now hosts the expanded study. Preserve the original replay.
        self.assertEqual(read(self.root / "04_drafts/revised.md"), read(DEMO / "04_drafts/short-revision.md"))
        self.assertEqual(sha(read(self.root / "04_drafts/paper.md")), result["selected_sha256"])
        self.assertEqual(outcome(result["revised"]), "BLOCKED")
        self.assertEqual(result["rechecked"]["checked"], result["revised"]["checked"] + 1)
        self.assertEqual(read(self.root / "04_drafts/paper.md"), read(DEMO / "04_drafts/corrected.md"))
        self.assertIn("224.406", read(self.root / "05_audit/correction.json"))
        self.assertIn("-410.751", read(self.root / "02_evidence/analysis.md"))
        self.assertGreater(result["revised"]["checked"], 0)
        self.assertIn("CCUS", read(self.root / "04_drafts/revised.md"))

    def test_empty_library_never_becomes_an_unsupported_paper(self):
        project = dict(idea="研究交通", materials={})
        answer = dict(question="公交出行如何变化？", query="公交", counter="自驾", search="bus",
                      alternative="driving", limits="无数据")
        def model(prompt, name):
            raw = json.dumps(answer)
            return raw, dict(prompt_sha256=sha(prompt), response_sha256=sha(raw), model=name)
        session = Session(self.root, project, None, AUTHOR, REVIEWER, invoke=model)
        self.assertEqual(run(session, project, None)["status"], "NEEDS_SOURCES")
        self.assertEqual(list(session.receipts), ["01-topic"])
        self.assertFalse((self.root / "04_drafts").exists())

    def test_remote_leads_cannot_enter_author_materials(self):
        session = Session(self.root, self.project, self.csv, AUTHOR, REVIEWER, online_search=True)
        with patch("harness.study.discover", return_value=dict(status="OK", candidates=["unread title"])):
            data, titles = retrieve(session, self.project, dict(query="中美排放", counter="贸易",
                                                               search="carbon", alternative="limits"))
        self.assertTrue(titles)
        self.assertNotIn("unread title", data)
        self.assertIn("unread title", read(self.root / "01_literature/leads.json"))

    def test_scope_and_conflicts(self):
        text = "## 摘要\n\n结果为正。\n\n## 方法\n\n记录天气。\n\n## 结论\n\n没有改善。"
        self.assertEqual([q["line"] for q in key_statements(text, "材料")], [3, 11])
        base = dict(local=[], reviewer=dict(findings=[], challenge="核对。"), meaning=[], checked=2)
        for item in [dict(local=[dict(severity="BLOCKER", code="bad")]),
                     dict(reviewer=dict(findings=[dict(kind="contradiction")])),
                     dict(meaning=[dict(relation="contradicts")])]:
            self.assertEqual(outcome({**base, **item}), "BLOCKED")
        after = dict(base, local=[dict(severity="BLOCKER", code="bad")])
        self.assertEqual(finish(self.replay(), "初稿", "返修稿", base, after)["status"], "BLOCKED")
        self.assertFalse((self.root / "04_drafts/paper.md").exists())

    def test_moved_number_and_unregistered_bibliography_are_local_blockers(self):
        s = self.replay()
        draft = read(DEMO / "04_drafts/initial.md")
        table = parse(read(self.root / "study.json"))
        self.assertEqual(table["mode"], "replay")
        compute(s, self.project, self.csv, "材料")
        titles = {k: m["title"] for k, m in self.project["materials"].items()}
        corrupted = draft.replace("-410.751", "410.751") + "\n[@invented] Invented."
        findings = local_checks(self.root, corrupted, titles)
        self.assertTrue({"REFERENCES", "VERIFIED_TABLE_VALUE"} <= {f["code"] for f in findings})

    def test_numeric_patch_rejects_rewriting_invention_or_an_ambiguous_source(self):
        original = "乙地的销售额为13元。"
        table = dict(key="地点", numeric=["销量", "金额"],
                     rows=[{"地点": "甲", "销量": "1", "金额": "13"},
                           {"地点": "乙", "销量": "2", "金额": "19"}])
        finding = dict(line=1, kind="contradiction", quote=original, reason="错行",
                       evidence="| 乙 | 2 | 19 |", revision="乙地的销售额为19元。")
        def patch_one(draft=original, **overrides):
            data = dict(local=[], meaning=[], reviewer=dict(findings=[dict(finding, **overrides)]))
            return numeric_correction(draft, data, dict(tables=[table]))
        self.assertEqual(patch_one()["after"], finding["revision"])
        self.assertIsNone(patch_one(original + original))
        for options in (dict(revision="乙地的销售额为2元。"), dict(revision="乙地销售额为19元。"),
                        dict(revision="乙地的销售额为20元。"), dict(evidence="19"),
                        dict(kind="interpretation")):
            self.assertIsNone(patch_one(**options))


if __name__ == "__main__":
    unittest.main()
