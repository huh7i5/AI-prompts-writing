#!/usr/bin/env python3
"""Unit & integration tests for Python Logic X-Ray engine, CLI, and HTTP endpoint."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from harness import logic_xray
from harness.server import HarnessHTTPServer

REPO_ROOT = Path(__file__).resolve().parent.parent

SAMPLE_ZH = """# 面向高校写作课堂的分段式提示约束效果研究

## 1 引言
高校本科生在使用大语言模型改写论文时，常出现关键数字漂移。综上所述，本文彻底解决了所有学术写作中的幻觉问题并全面领先。

本研究引入了一套“全息生态协同赋能范式”与自研的 ZQXF 协议。

## 2 研究方法
### 2.1 样本与实验流程
我们招募了 4 所高校共 n=288 名本科生，随机均分为实验组（144 人）与对照组（144 人）。两组完成相同改写任务并记录误差率。

食堂早餐窗口在秋季学期新增了两种全麦面包套餐，使排队时长出现季节性波动。

### 2.2 关键因素
- 一是由于学生缺乏系统核对训练，导致直接复制模型输出；
- 二是实验组平均分为 81.7 分（SD=7.9），数字误改率降至 3.1%（p=0.008）；
- 三是学校应当立即完善课程大纲并部署自动化查重接口。

## 3 研究结果
### 3.1 写作思路与前文衔接
本文并不声称能解决所有学术写作问题，这只是一次粗浅的尝试，具体稳健性数据 [待补：CSV]。
"""


class TestLogicXrayEngine(unittest.TestCase):
    def test_four_axes_and_bib_whitelist(self) -> None:
        report = logic_xray.analyze_logic_local(SAMPLE_ZH, lang="zh")
        codes = {f["code"] for f in report["findings"]}
        self.assertIn("STAGE_JUMP", codes)
        self.assertIn("UNGROUNDED_TERM", codes)
        self.assertIn("UNGROUNDED_AIRDROP_TERM", codes)
        self.assertIn("TRANSITION_GAP", codes)
        self.assertIn("LEVEL_MISMATCH", codes)
        self.assertIn("HEADING_PROCESS_META", codes)
        self.assertIn("EVIDENCE_HOLLOW", codes)
        self.assertLess(report["alignmentScore"], 85)

        bib_text = """
@article{wang2025,
  title = {Empirical Evaluation of the {ZQXF} Protocol and {全息生态协同赋能范式}},
  author = {Wang, Jun},
  year = {2025},
  keywords = {ZQXF, writing constraints},
  doi = {10.1234/test.2025.01}
}
"""
        parsed = logic_xray.parse_bibliography(bib_text, "refs.bib")
        self.assertEqual(parsed["count"], 1)
        self.assertIn("zqxf", parsed["whitelist_terms"])

        grounded = logic_xray.analyze_logic_local(SAMPLE_ZH, lang="zh", whitelist_terms=parsed["whitelist_terms"])
        self.assertFalse(any(f.get("term") == "ZQXF" for f in grounded["findings"]))

    def test_ris_parser_and_clean_manuscript_invariants(self) -> None:
        ris = "TY  - JOUR\nTI  - Study on QWER Framework\nAU  - Lin, Y.\nPY  - 2024\nKW  - QWER\nER  - \n"
        parsed = logic_xray.parse_bibliography(ris, "lib.ris")
        self.assertEqual(parsed["format"], "ris")
        self.assertEqual(parsed["count"], 1)
        self.assertIn("qwer", parsed["whitelist_terms"])

        clean = (
            "# 干净示例\n\n## 1 引言\n本研究考察显式提示对本科生改写保真度的影响。\n\n"
            "## 2 研究方法\n样本包含 n=288 名本科生（实验组 144 人、对照组 144 人）。\n\n"
            "## 3 研究结果\n实验组误改率为 3.1%，对照组为 18.4%（p=0.008）。\n"
        )
        rep = logic_xray.analyze_logic_local(clean, lang="zh")
        self.assertEqual(rep["findings"], [])
        self.assertEqual(rep["alignmentScore"], 100)
        for pt in rep["series"]["h1"]["points"]:
            self.assertEqual(pt["delta"], 0.0)
            self.assertEqual(pt["y"], pt["x"])

    def test_numeric_and_citation_lock(self) -> None:
        old = "实验组均分 81.7（SD=7.9），误改率 3.1%[1]。"
        ok = logic_xray.verify_numeric_and_citation_lock(old, "实验组均分为 81.7（SD=7.9），误改率为 3.1%[1]。")
        self.assertTrue(ok["locked"])

        bad = logic_xray.verify_numeric_and_citation_lock(old, "实验组均分为 85.0（SD=7.9），误改率为 3.1%。")
        self.assertFalse(bad["locked"])
        self.assertIn("81.7", bad["missingNumbers"])
        self.assertIn("85.0", bad["addedNumbers"])
        self.assertIn("[1]", bad["missingCitations"])

    def test_long_thesis_non_body_isolation_and_docx_headings(self) -> None:
        import zipfile

        # 1) Verify .docx Heading 1/2/3 style restoration in _read_docx_text
        styles_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:style w:type="paragraph" w:styleId="a1"><w:name w:val="heading 1"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="a2"><w:name w:val="heading 2"/><w:pPr><w:outlineLvl w:val="1"/></w:pPr></w:style>'
            "</w:styles>"
        )
        doc_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            '<w:p><w:pPr><w:pStyle w:val="a1"/></w:pPr><w:r><w:t>第一章 绪论</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="a2"/></w:pPr><w:r><w:t>1.1 研究背景</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>正文采用 KQXZ 指标分析 n=288 份样本。</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="a1"/></w:pPr><w:r><w:t>参考文献</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>[1] Wang J. Empirical Study of KQXZ Metrics (2025).</w:t></w:r></w:p>'
            '<w:p><w:pPr><w:pStyle w:val="a1"/></w:pPr><w:r><w:t>致谢</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>衷心感谢导师的指导。</w:t></w:r></w:p>'
            "</w:body></w:document>"
        )
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "thesis.docx"
            with zipfile.ZipFile(docx_path, "w") as zf:
                zf.writestr("word/styles.xml", styles_xml)
                zf.writestr("word/document.xml", doc_xml)
            rep = logic_xray.inspect_path(docx_path, lang="zh")

        self.assertEqual(rep["summary"]["h1Count"], 1)
        self.assertEqual(rep["summary"]["skippedNonBodyCount"], 2)
        self.assertGreater(rep["summary"]["selfRefTermsCount"], 0)
        self.assertFalse(any(f.get("term") == "KQXZ" for f in rep["findings"]))

    def test_cli_inspect_and_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp) / "draft.md"
            bib = Path(tmp) / "refs.bib"
            out_json = Path(tmp) / "xray.json"
            draft.write_text(SAMPLE_ZH, encoding="utf-8")
            bib.write_text("@article{k2025, title={ZQXF}, year={2025}}", encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "scripts" / "xray_paper.py"),
                    "inspect",
                    "--input",
                    str(draft),
                    "--bib",
                    str(bib),
                    "--zoom",
                    "h1",
                    "--json",
                    str(out_json),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("y = x Curve Deviation Table", proc.stdout)
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["summary"]["h1Count"], 3)
            self.assertFalse(any(f.get("term") == "ZQXF" for f in data["findings"]))

    def test_http_xray_endpoint_csrf_and_response(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            srv = HarnessHTTPServer(("127.0.0.1", 0), workspace=Path(tmp))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                url = f"http://127.0.0.1:{port}/api/xray/inspect"
                payload = json.dumps({"text": SAMPLE_ZH, "bib_text": "@article{a,title={ZQXF},year={2025}}"}).encode("utf-8")

                # Missing token must be rejected with 403
                small_probe = json.dumps({"text": "## 引言\n测试。"}).encode("utf-8")
                req_no_tok = urllib.request.Request(url, data=small_probe, headers={"Content-Type": "application/json"}, method="POST")
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req_no_tok, timeout=5)
                self.assertEqual(ctx.exception.code, 403)
                ctx.exception.close()

                # Valid token returns structured xray JSON with ZQXF whitelisted
                req_ok = urllib.request.Request(
                    url,
                    data=payload,
                    headers={"Content-Type": "application/json", "X-Harness-Token": srv.session_token},
                    method="POST",
                )
                with urllib.request.urlopen(req_ok, timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    body = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(body["ok"])
                self.assertIn("series", body["xray"])
                self.assertFalse(any(f.get("term") == "ZQXF" for f in body["xray"]["findings"]))
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
