#!/usr/bin/env python3
"""Offline test suite for Mid-Flight Paper Takeover Engine, study.py gap policies, and takeover HTTP API."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness import study
from harness.reading import parse, read
from harness.server import HarnessHTTPServer
from harness.takeover import (
    bootstrap_workspace,
    build_3min_checklist,
    build_policy_directive,
    inspect_path,
    render_triage_markdown,
)


def _write_minimal_docx(path: Path, paragraphs: list[str]) -> None:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml)


class TestTakeoverEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _make_messy_folder(self) -> Path:
        src = self.root / "messy_half_paper"
        src.mkdir()
        (src / "draft_intro.md").write_text(
            "# 写作脚手架实证研究\n\n"
            "## 1 引言\n"
            "本文并不声称解决所有问题，这只是一次粗浅的尝试，只能提供有限参考。"
            "本次共调研 N=320 名本科生，结果或许可能在一定程度上改善保真度。\n",
            encoding="utf-8",
        )
        _write_minimal_docx(
            src / "methods_notes.docx",
            [
                "## 2 材料与方法",
                "剔除缺失后有效样本 n=288（实验组 144，对照组 144），稳健性检验尚未运行，DOI: 10.48550/arXiv.1706.03762。",
            ],
        )
        (src / "scores.csv").write_text(
            "group,score,time_min\ncontrol,75.2,10\ntreat,81.7,16\n",
            encoding="utf-8",
        )
        return src

    def test_inspect_messy_folder_detects_sections_conflicts_and_slop(self) -> None:
        src = self._make_messy_folder()
        report = inspect_path(src, lang="zh")

        present_keys = {s["key"] for s in report["sections_present"]}
        missing_keys = {s["key"] for s in report["sections_missing"]}
        self.assertIn("introduction", present_keys)
        self.assertIn("methods", present_keys)
        self.assertIn("results", missing_keys)
        self.assertIn("conclusion", missing_keys)
        self.assertTrue(report["has_sample_conflict"])
        self.assertEqual(report["sample_sizes"], ["288", "320"])
        self.assertTrue(report["has_unrun_experiment"])
        self.assertIn("10.48550/arXiv.1706.03762", report["dois_detected"])
        self.assertEqual(len(report["csv_summaries"]), 1)
        self.assertEqual(report["csv_summaries"][0]["row_count"], 2)
        self.assertGreaterEqual(len(report["defensive_or_slop_hits"]), 2)
        self.assertGreaterEqual(len(report["recommended_steps"]), 4)
        self.assertEqual([o["id"] for o in report["gap_policy_options"]], ["expand_experiment", "narrow_to_existing", "placeholder_draft"])

        md = render_triage_markdown(report, lang="zh")
        self.assertIn("# 半成品论文接手体检报告", md)
        self.assertIn("SAMPLE_SIZE_CONFLICT", md)

    def test_bootstrap_workspace_read_only_for_both_hitl_and_fast_modes(self) -> None:
        src = self._make_messy_folder()
        before_files = sorted(p.name for p in src.iterdir())

        ws_hitl = self.root / "ws_hitl"
        res_hitl = bootstrap_workspace(src, ws_hitl, mode="hitl", gap_policy="expand_experiment")
        self.assertTrue(res_hitl["ok"])
        self.assertEqual(res_hitl["supplemental_plan_rel"], "02_evidence/supplemental_experiment_plan.md")
        self.assertTrue((ws_hitl / "02_evidence/supplemental_experiment_plan.md").is_file())
        self.assertTrue((ws_hitl / "04_drafts/paper.md").is_file())
        self.assertTrue((ws_hitl / "02_evidence/intake_data/scores.csv").is_file())
        self.assertTrue((ws_hitl / ".harness/takeover.json").is_file())

        ws_fast = self.root / "ws_fast"
        res_fast = bootstrap_workspace(src, ws_fast, mode="fast", gap_policy="narrow_to_existing", paper_preset="journal_zh")
        self.assertTrue(res_fast["ok"])
        self.assertEqual(res_fast["mode"], "fast")
        self.assertEqual(res_fast["gap_policy"], "narrow_to_existing")
        self.assertTrue((ws_fast / "05_audit/3min_checklist.md").is_file())
        self.assertIn("仅据现有材料收窄完稿", build_policy_directive("narrow_to_existing", "fast"))
        # Source directory must remain untouched
        self.assertEqual(sorted(p.name for p in src.iterdir()), before_files)

        chk = build_3min_checklist(
            res_fast["triage"],
            final_text="样本量 N=320 与 n=288 详见表 1，[待补：稳健性检验]。",
            gap_policy="placeholder_draft",
            mode="fast",
        )
        self.assertIn("[待补：稳健性检验]", chk)
        self.assertIn("288 vs 320", chk)

    def test_study_gap_policy_branches_without_breaking_require_evidence(self) -> None:
        project = {
            "idea": "站点客流变化分析",
            "materials": {"record": {"title": "站点年度调查", "text": "2024 年甲站客流同比上升，未提供票价分项。"}},
            "questions": [
                {"id": "Q1", "question": "客流如何变化？", "queries": ["客流"]},
                {"id": "Q2", "question": "票价如何影响？", "queries": ["票价弹性"], "requires": ["sources"]},
            ],
        }
        paper_narrow = (
            "# 站点客流变化分析\n## 摘要\n甲站客流上升。\n## 引言\n依据调查 [@record]。\n"
            "## 材料与方法\n整理调查记录。\n## 结果\n甲站客流同比上升。\n"
            "## 讨论\n受限于缺少票价弹性数据，本研究仅限于客流描述。\n## 结论\n甲站客流上升。\n"
            "## 参考文献\n[@record] 站点年度调查"
        )
        paper_slot = paper_narrow.replace("受限于缺少票价弹性数据，本研究仅限于客流描述。", "票价弹性影响待补：[待补：票价弹性检验]。")

        def make_fake_call(paper_text: str):
            def _fake(name: str, prompt: str, model: str):
                if name == "01-topic":
                    return json.dumps({k: "客流" for k in ("question", "query", "counter", "search", "alternative", "limits")}), {}
                if name == "02-design":
                    return "研究方案提纲。", {}
                if name == "03-draft":
                    return paper_text, {}
                if name == "05-revision":
                    return paper_text + "\n<!-- RESPONSE -->\n已按所选缺口策略完成收窄修订。", {}
                if name.endswith("-reader"):
                    return json.dumps(dict(findings=[], challenge="核对数据边界。", strength="范围清晰。")), {}
                data = parse(prompt.split(study.meaning.INSTRUCTION)[1])
                return json.dumps([dict(id=q["id"], relation="other", quote="", reason="ok") for q in data["sentences"]]), {}
            return _fake

        # 1) Default require_evidence stops cleanly with gap_policy_choices
        ws_req = self.root / "study_req"
        s_req = study.Session(ws_req, project, None, study.AUTHOR, study.REVIEWER, short=True)
        with patch.object(study.Session, "call", side_effect=make_fake_call(paper_narrow)):
            r_req = study.run(s_req, project, None, mode="hitl", gap_policy="require_evidence")
        self.assertEqual(r_req["status"], "NEEDS_EVIDENCE")
        self.assertIn("narrow_to_existing", r_req["gap_policy_choices"])

        # 2) narrow_to_existing + fast completes end-to-end and generates 3-min checklist
        ws_nar = self.root / "study_narrow"
        s_nar = study.Session(ws_nar, project, None, study.AUTHOR, study.REVIEWER, short=True)
        with patch.object(study.Session, "call", side_effect=make_fake_call(paper_narrow)):
            r_nar = study.run(s_nar, project, None, mode="fast", gap_policy="narrow_to_existing")
        self.assertEqual(r_nar["status"], "AUTHOR_REVIEW")
        self.assertTrue((ws_nar / "02_evidence/scope_policy.json").is_file())
        self.assertTrue((ws_nar / "05_audit/3min_checklist.md").is_file())

        # 3) placeholder_draft allows [待补] as WARN (not BLOCKER) and lists it in 3-min checklist
        ws_ph = self.root / "study_ph"
        s_ph = study.Session(ws_ph, project, None, study.AUTHOR, study.REVIEWER, short=True)
        with patch.object(study.Session, "call", side_effect=make_fake_call(paper_slot)):
            r_ph = study.run(s_ph, project, None, mode="fast", gap_policy="placeholder_draft")
        self.assertEqual(r_ph["status"], "AUTHOR_REVIEW")
        self.assertIn("[待补：票价弹性检验]", read(ws_ph / "05_audit/3min_checklist.md"))

    def test_http_server_takeover_endpoints_csrf_and_roundtrip(self) -> None:
        ws = self.root / "http_ws"
        ws.mkdir()
        srv = HarnessHTTPServer(("127.0.0.1", 0), workspace=ws, max_auto_fix_rounds=1)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            # Missing CSRF token -> 403
            req_bad = urllib.request.Request(
                f"{base}/api/takeover/inspect",
                data=json.dumps({"pasted_text": "## 引言\n测试。"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_bad, timeout=10)
            self.assertEqual(ctx.exception.code, 403)
            ctx.exception.close()

            # Valid inspect request
            req_ok = urllib.request.Request(
                f"{base}/api/takeover/inspect",
                data=json.dumps({"pasted_text": "## 引言\n调研 N=320 人。\n## 方法\n有效样本 n=288。"}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Harness-Token": srv.session_token},
                method="POST",
            )
            with urllib.request.urlopen(req_ok, timeout=10) as r:
                body = json.loads(r.read().decode("utf-8"))
            self.assertTrue(body["ok"])
            self.assertTrue(body["triage"]["has_sample_conflict"])

            # Save & load takeover state checkpoint
            req_save = urllib.request.Request(
                f"{base}/api/takeover/state",
                data=json.dumps({"state": {"mode": "fast", "gap_policy": "narrow_to_existing"}}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Harness-Token": srv.session_token},
                method="POST",
            )
            with urllib.request.urlopen(req_save, timeout=10) as r:
                self.assertTrue(json.loads(r.read().decode("utf-8"))["ok"])

            req_get = urllib.request.Request(
                f"{base}/api/takeover/state",
                headers={"X-Harness-Token": srv.session_token},
                method="GET",
            )
            with urllib.request.urlopen(req_get, timeout=10) as r:
                loaded = json.loads(r.read().decode("utf-8"))
            self.assertEqual(loaded["state"]["mode"], "fast")
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
