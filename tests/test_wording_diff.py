#!/usr/bin/env python3
"""Unit tests for Python Quantified Wording Diff & Exemplar Style Corpus Engine."""

from __future__ import annotations

import json
import unittest

from harness import wording_diff


class TestWordingDiff(unittest.TestCase):
    def test_exemplar_profile_and_precision_scoring(self) -> None:
        doc = {
            "name": "top_econ.pdf",
            "text": (
                "# 制度约束与企业效率\n\n"
                "本文利用双重差分模型与工具变量法识别强制性信息披露对企业资本配置效率的因果效应。\n\n"
                "机制检验表明，强制性信息披露显著缓解信息不对称并抑制管理层机会主义（p=0.005）。\n\n"
                "替换核心变量并开展安慰剂检验后，双重差分基准回归结论保持稳健。"
            ),
        }
        prof = wording_diff.build_exemplar_profile([doc], lang="zh")
        self.assertTrue(prof["isCustom"])
        self.assertEqual(prof["docCount"], 1)
        self.assertTrue(any("双重差分" in t or "信息披露" in t for t in prof["terms"]))

        s_good = wording_diff.score_wording_candidate(
            "我们想看看信息披露对效率的影响。",
            "本文利用双重差分模型识别强制性信息披露对企业资本配置效率的因果效应。",
            exemplar_profile=prof,
            lang="zh",
        )
        s_vague = wording_diff.score_wording_candidate(
            "我们想看看信息披露对效率的影响。",
            "我们想看看信息披露大概对公司效率有一点影响。",
            exemplar_profile=prof,
            lang="zh",
        )
        self.assertGreater(s_good["precision"], s_vague["precision"])
        self.assertGreater(s_good["total"], s_vague["total"])

    def test_paginate_scan_ranking_and_reconstruction(self) -> None:
        md = (
            "# 论文测试\n\n"
            "## 1 引言\n"
            "很多学者进行了系统的分析，想看看约束提示或许可能在一定程度上降低 18.4% 的误改率 [1]。\n\n"
            "## 参考文献\n"
            "[1] Wang (2025)."
        )
        units = wording_diff.paginate_manuscript(md, mode="chapter")
        self.assertEqual(len(units), 1)

        hunks = wording_diff.scan_unit_wording_hunks(units[0], lang="zh")
        self.assertGreaterEqual(len(hunks), 3)
        for h in hunks:
            self.assertEqual(h["selectedIndex"], 0)
            self.assertEqual(len(h["candidates"]), 3)
            self.assertGreaterEqual(h["candidates"][0]["score"]["total"], h["candidates"][1]["score"]["total"])
            self.assertGreaterEqual(h["candidates"][1]["score"]["total"], h["candidates"][2]["score"]["total"])
            self.assertTrue(h["candidates"][0]["score"]["lockOk"])

        base = units[0]["paragraphs"][0]["text"]
        for h in hunks:
            h["status"] = "accepted"
        rebuilt = wording_diff.reconstruct_paragraph_from_hunks(base, hunks)
        self.assertNotIn("想看看", rebuilt)
        self.assertIn("18.4%", rebuilt)
        self.assertIn("[1]", rebuilt)

    def test_merge_byok_demotes_number_drift(self) -> None:
        md = "## 1 结果\n\n实验组均分 81.7（SD=7.9），非常明显优于对照组 [1]。"
        unit = wording_diff.paginate_manuscript(md, mode="chapter")[0]
        raw = json.dumps(
            {
                "hunks": [
                    {
                        "paragraph_id": "p_1",
                        "before": "实验组均分 81.7（SD=7.9），非常明显优于对照组 [1]",
                        "category": "范文直陈",
                        "candidates": [
                            {"text": "实验组均分 95.2（SD=7.9），显著优于对照组", "style": "失真项"},
                            {"text": "实验组均分为 81.7（SD=7.9），显著优于对照组 [1]", "style": "范文直陈"},
                            {"text": "实验组均分 81.7（SD=7.9），表现优于对照组 [1]", "style": "保守微调"},
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        )
        merged = wording_diff.merge_byok_wording_json(unit, raw, [], lang="zh")
        self.assertTrue(merged["ok"])
        cands = merged["hunks"][0]["candidates"]
        self.assertTrue(cands[0]["score"]["lockOk"])
        self.assertFalse(cands[-1]["score"]["lockOk"])
        self.assertLessEqual(cands[-1]["score"]["total"], 54)


if __name__ == "__main__":
    unittest.main()
