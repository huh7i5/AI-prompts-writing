"""Question-specific evidence and readiness checks run entirely offline."""
import copy
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.study_readiness import assess, markdown, validate_questions
from harness.study_search import rank_sources


def project(text, **extra):
    return dict(idea="站点调查", materials={"a": dict(title="日记", text=text)}, **extra)


class ReadinessTests(unittest.TestCase):
    def test_tags_are_not_an_answer_to_an_explicit_question(self):
        p = project("煤炭 石油", questions=[
            dict(id="q", question="排放有哪些来源？", queries=["煤炭 石油"])])
        self.assertEqual(assess(p, {}, [])["status"], "NEEDS_EVIDENCE")
        p["materials"]["a"]["text"] = "两项来源分别为煤炭和石油。"
        self.assertEqual(assess(p, {}, [])["status"], "READY")

    def test_carbon_study_removing_a_required_source_only_blocks_its_question(self):
        path = Path(__file__).resolve().parents[1] / "docs/validation/study/research/project.json"
        p = json.loads(path.read_text(encoding="utf-8"))
        data = dict(comparison=True, components=True, versions=True)
        self.assertEqual(assess(p, {}, [], data=data)["status"], "READY")
        for name, qid in (("gcp", "Q1"), ("owid", "Q2"), ("editions", "Q3")):
            with self.subTest(source=name):
                partial = copy.deepcopy(p)
                partial["materials"].pop(name)
                texts = {key: m["text"] for key, m in partial["materials"].items()}
                hits = rank_sources(texts, ["排放", "历史版本", "工业过程"])
                self.assertTrue(hits)
                report = assess(partial, {}, hits, data=data)
                self.assertEqual(report["status"], "NEEDS_EVIDENCE")
                self.assertEqual([q["id"] for q in report["questions"] if q["gaps"]], [qid])

    def test_default_questions_preserve_original_hit_and_separate_counter_query(self):
        text = "# 站点调查\r\n\r\n甲站客流上升。\r\n两次复查一致。\r\n\r\n停运另有记录。"
        p = project(text)
        plan = dict(question="站点调查结果如何？", query="客流", counter="停运")
        original = rank_sources({"a": text}, ["停运", "客流"])
        with patch("harness.study_search.subprocess.run") as external:
            report = assess(p, plan, original)
            external.assert_not_called()
        self.assertEqual(report["status"], "READY")
        self.assertEqual(report["hits"], original)
        self.assertEqual(report["questions"][0]["matches"], [dict(ref_id="a", line=3)])
        self.assertEqual(report["questions"][0]["alternatives"], [dict(ref_id="a", line=6)])
        rendered = markdown(report)
        for fragment in ("第 3 行", "第 6 行", "核对原文", "原创性", "因果"):
            self.assertIn(fragment, rendered)

    def test_each_question_searches_local_text_beyond_the_shared_hit_limit(self):
        terms = ["sun", "moon", "wind", "earth", "metal", "wood", "water", "fire"]
        p = project("\n\n".join(f"A remark on {word}." for word in terms),
                    questions=[dict(id=word, question=word) for word in terms])
        before = copy.deepcopy(p)
        report = assess(p, {}, [])
        self.assertEqual(p, before)
        self.assertEqual(report["status"], "READY")
        self.assertEqual([r["line"] for r in report["hits"]], list(range(1, 17, 2)))
        self.assertEqual(len(report["warnings"]), len(terms))

    def test_unrelated_material_or_counter_only_cannot_fill_a_gap(self):
        p = project("雪灾期间停运。", questions=[
            dict(id="q1", question="停运"),
            dict(id="q2", question="客流情况", queries=["票价"], counter=["停运"])])
        report = assess(p, {}, [dict(ref_id="a", line=1, quote="雪灾期间停运。")])
        self.assertEqual(report["status"], "NEEDS_EVIDENCE")
        first, second = report["questions"]
        self.assertEqual(first["status"], "READY")
        self.assertEqual(second["status"], "NEEDS_EVIDENCE")
        self.assertEqual(second["matches"], [])
        self.assertTrue(second["alternatives"])
        self.assertIn("q2", report["gaps"][0])
        self.assertEqual(len(report["hits"]), 1)

    def test_repetition_does_not_supply_independent_counterevidence(self):
        p = project("电价在冬季上升。", questions=[dict(
            id="q", question="电价", queries=["电价", "电价"], counter=["电价", "电价 进口"])])
        report = assess(p, {}, [])
        self.assertEqual(report["questions"][0]["alternatives"], [])
        self.assertEqual(len(report["hits"]), 1)
        p["questions"][0]["counter"] = ["冬季"]
        report = assess(p, {}, [])
        self.assertIn("重合", markdown(report))
        self.assertFalse(report["gaps"])

    def test_lexical_matches_disclose_keyword_repetition_and_partial_intersection(self):
        p = project("雨量", questions=[dict(id="q", question="雨量")])
        self.assertIn("重复了检索词", markdown(assess(p, {}, [])))
        p["questions"][0]["question"] = "雨量 蒸发"
        p["materials"]["a"]["text"] = "雨量增加一倍。"
        self.assertIn("只匹配部分", markdown(assess(p, {}, [])))

    def test_explicit_query_groups_require_more_than_one_broad_shared_term(self):
        p = project("历史版本仅供参考。\n\n只列出修订内容。", questions=[dict(
            id="q", question="有何变化", queries=["历史版本 修订", "数据更新"])])
        missing = assess(p, {}, [])
        self.assertEqual(missing["status"], "NEEDS_EVIDENCE")
        self.assertIn("同一段", markdown(missing))
        p["materials"]["a"]["text"] += "\n\n数据更新于去年。"
        ready = assess(p, {}, [])
        self.assertEqual(ready["status"], "READY")
        self.assertEqual(ready["questions"][0]["matches"], [dict(ref_id="a", line=5)])

    def test_analysis_requirements_check_actual_capabilities_and_keep_next_steps(self):
        p = project("", questions=[dict(id="q", question="分项",
                                        requires=["comparison", "components", "versions"])])
        incomplete = assess(p, {}, [], data=dict(comparison=True, components=False, versions="yes"))
        self.assertEqual(incomplete["status"], "NEEDS_EVIDENCE")
        self.assertEqual(len(incomplete["gaps"]), 2)
        self.assertIn("核对加总", markdown(incomplete))
        self.assertIn("另一个数据版本", markdown(incomplete))
        done = assess(p, {}, [], data=dict(comparison=True, components=True, versions=True))
        self.assertEqual(done["status"], "READY")
        self.assertIn("独立数据验证", markdown(done))
        p["questions"][0]["requires"].append("sources")
        no_text = assess(p, {}, [], data=dict(comparison=True, components=True, versions=True))
        self.assertEqual(no_text["status"], "NEEDS_EVIDENCE")

    def test_source_locators_must_match_original_content_not_metadata_or_leads(self):
        p = project("# 站点调查\n\n未公布结果。")
        p["materials"]["a"]["title"] = "站点调查"
        self.assertEqual(assess(p, {}, [])["status"], "NEEDS_EVIDENCE")
        for bad in (dict(ref_id="a", line=1, quote="站点调查"),
                    dict(ref_id="a", line=3, quote="编造结果。"),
                    dict(ref_id="external", line=3, quote="未公布结果。")):
            with self.subTest(hit=bad), self.assertRaises(ValueError):
                assess(p, {}, [bad])

    def test_invalid_question_specs_fail_before_search(self):
        q = dict(id="A", question="是否有遗漏？")
        for value in (None, [], [None], ["bad"], [q, dict(q, id="Ａ")],
                      [dict(q, extra=[])], [dict(q, id="")], [dict(q, question="   ")],
                      [dict(q, queries=[])], [dict(q, counter="words")],
                      [dict(q, requires=[])], [dict(q, requires=["anything"])],
                      [dict(q, requires=[["versions"]])]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_questions(value)

    def test_source_text_stays_out_of_rendered_markdown(self):
        p = project("站点调查 <img src=x>", questions=[
            dict(id="Q1", question="站点调查 [link](bad)<b>")])
        text = markdown(assess(p, {}, []))
        self.assertNotIn("<b>", text)
        self.assertNotIn("[link]", text)
        self.assertNotIn("src=x", text)


if __name__ == "__main__":
    unittest.main()
