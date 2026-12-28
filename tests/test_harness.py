#!/usr/bin/env python3
"""Offline end-to-end test suite for AI-prompts-writing BYOK Harness.

Uses an in-process Mock OpenAI-compatible SSE HTTP server so every test runs
deterministically offline with zero network calls and zero API spend.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.config import ProviderConfig, estimate_cost, is_reasoner_model, load_dotenv_safe
from harness.eval_runner import parse_validation_cases, render_eval_markdown, run_eval_suite
from harness.orchestrator import WritingHarnessOrchestrator, build_stage_system_prompt
from harness.providers import OpenAICompatClient
from harness.server import HarnessHTTPServer
from harness.tools import WorkspaceSandboxError, WorkspaceToolRuntime


class _MockOpenAIState:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.scripted_replies: list[dict[str, Any]] = []
        self.default_reply = (
            "在 4 所高校 288 份有效样本中，实验组得分从 75% 提升至 82%，均值差为 6.5 个百分点（p=0.008）。"
        )

    def next_reply(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(payload)
        if self.scripted_replies:
            return self.scripted_replies.pop(0)
        return {
            "reasoning": "先核对样本量 288、75%、82% 与 6.5 个百分点，去除套话。",
            "content": self.default_reply,
            "prompt_tokens": 120,
            "completion_tokens": 60,
        }


class _MockOpenAIHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        payload = json.loads(raw)
        state: _MockOpenAIState = self.server.mock_state  # type: ignore[attr-defined]
        reply = state.next_reply(payload)

        if payload.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            chunks: list[dict[str, Any]] = []
            if reply.get("reasoning"):
                chunks.append({"choices": [{"delta": {"reasoning_content": reply["reasoning"]}}]})
            text = str(reply.get("content", ""))
            mid = max(1, len(text) // 2)
            chunks.append({"choices": [{"delta": {"content": text[:mid]}}]})
            if text[mid:]:
                chunks.append({"choices": [{"delta": {"content": text[mid:]}}]})
            chunks.append(
                {
                    "choices": [],
                    "usage": {
                        "prompt_tokens": reply.get("prompt_tokens", 100),
                        "completion_tokens": reply.get("completion_tokens", 50),
                    },
                }
            )
            for ch in chunks:
                line = f"data: {json.dumps(ch, ensure_ascii=False)}\n\n"
                self.wfile.write(line.encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
            return

        resp = {
            "id": "chatcmpl-mock",
            "choices": [{"message": {"role": "assistant", "content": reply.get("content", "OK")}}],
            "usage": {
                "prompt_tokens": reply.get("prompt_tokens", 80),
                "completion_tokens": reply.get("completion_tokens", 40),
            },
        }
        body = json.dumps(resp, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _start_mock_openai() -> tuple[ThreadingHTTPServer, _MockOpenAIState, str]:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _MockOpenAIHandler)
    srv.mock_state = _MockOpenAIState()  # type: ignore[attr-defined]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    port = srv.server_address[1]
    return srv, srv.mock_state, f"http://127.0.0.1:{port}/v1"  # type: ignore[attr-defined]


class TestByokHarness(unittest.TestCase):
    def setUp(self) -> None:
        self.mock_srv, self.mock_state, self.mock_base_url = _start_mock_openai()
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.tmp_dir.name) / "paper_ws"

    def tearDown(self) -> None:
        self.mock_srv.shutdown()
        self.mock_srv.server_close()
        self.tmp_dir.cleanup()

    def _cfg(self, model: str = "deepseek-chat", provider: str = "deepseek") -> ProviderConfig:
        return ProviderConfig(
            provider=provider,
            base_url=self.mock_base_url,
            api_key="sk-mock-test",
            model=model,
            temperature=0.3,
        )

    def test_config_presets_reasoner_routing_and_dotenv(self) -> None:
        self.assertTrue(is_reasoner_model("deepseek-reasoner"))
        self.assertFalse(is_reasoner_model("deepseek-chat"))
        r1 = ProviderConfig(provider="deepseek", base_url=self.mock_base_url, api_key="k", model="deepseek-reasoner")
        self.assertEqual(r1.resolved_tool_model(), "deepseek-chat")
        cost = estimate_cost("deepseek-chat", 1000, 500)
        self.assertEqual(cost["total_tokens"], 1500)
        self.assertGreater(cost["est_cost_usd"], 0.0)
        self.assertGreater(cost["est_cost_cny"], 0.0)

        env_file = Path(self.tmp_dir.name) / ".env"
        env_file.write_text("# comment\nAPW_TEST_DUMMY_KEY='hello-123'\n", encoding="utf-8")
        os.environ.pop("APW_TEST_DUMMY_KEY", None)
        loaded = load_dotenv_safe(env_file)
        self.assertEqual(loaded.get("APW_TEST_DUMMY_KEY"), "hello-123")
        self.assertEqual(os.environ.get("APW_TEST_DUMMY_KEY"), "hello-123")
        os.environ.pop("APW_TEST_DUMMY_KEY", None)

    def test_provider_sse_streaming_and_connection_test(self) -> None:
        client = OpenAICompatClient(self._cfg(model="deepseek-reasoner"))
        events = list(client.stream_chat([{"role": "user", "content": "test"}]))
        types = [e["type"] for e in events]
        self.assertIn("reasoning", types)
        self.assertIn("content", types)
        self.assertIn("usage", types)
        # Reasoner model must omit temperature parameter
        self.assertNotIn("temperature", self.mock_state.calls[0])

        conn = client.test_connection()
        self.assertTrue(conn["ok"])
        self.assertEqual(conn["model"], "deepseek-reasoner")

    def test_workspace_sandbox_jail_and_11_tools(self) -> None:
        rt = WorkspaceToolRuntime(self.workspace)
        tools = rt.available_tools()
        self.assertEqual(len(tools), 11, f"Expected all 11 station scripts, got: {tools}")

        with self.assertRaises(WorkspaceSandboxError):
            rt.safe_path("../outside_escape.txt")

        init_res = rt.init_workspace(preset="journal_zh", time_state="PRE_STUDY", title="测试论文")
        self.assertTrue(self.workspace.exists())
        self.assertIsInstance(init_res, dict)

        diag = rt.diagnose()
        self.assertEqual(diag.get("study_time_state"), "PRE_STUDY")

        scan = rt.scan_numbers_inline(["摘要样本量 N=320，回收率 85%。\n方法章节剔除缺失后主样本 n=288。"])
        codes = [a.get("code") for a in scan.get("alerts") or []]
        self.assertIn("POTENTIAL_SAMPLE_SIZE_DISCREPANCY", codes)

        exp = rt.export_manuscript(title="测试论文", draft_markdown="# 第一章 引言\n\n本研究共纳入 288 份样本。")
        self.assertEqual(exp.get("docx_rel"), "06_submission/manuscript.docx")
        self.assertTrue((self.workspace / "06_submission" / "manuscript.docx").exists())

    def test_orchestrator_autofix_loop_and_conflict_pause(self) -> None:
        rt = WorkspaceToolRuntime(self.workspace)
        rt.init_workspace(preset="general", time_state="POST_RESULTS", title="润色测试")

        # Round 1 returns AI clichés that style_and_draft_gate.py strictly BLOCKS;
        # Round 2 returns a clean, number-preserving revision that PASSES.
        self.mock_state.scripted_replies = [
            {
                "content": "本研究是一次粗浅的尝试，构建了多维协同框架，在所有任务上全面领先，实现了质的飞跃，实验组为 82%。",
                "prompt_tokens": 110,
                "completion_tokens": 45,
            },
            {
                "content": "在样本量 N=320（初筛）与 n=288（主回归）存在口径差异待作者确认的前提下，实验组平均分从 75% 提高至 82%。",
                "prompt_tokens": 180,
                "completion_tokens": 55,
            },
        ]

        orch = WritingHarnessOrchestrator(self.workspace, max_auto_fix_rounds=2)
        src = "摘要写 N=320，正文写 n=288，实验组平均分从 75% 提高至 82%。"
        evs = list(
            orch.run_stream(
                provider_cfg=self._cfg(model="deepseek-reasoner"),
                assembled_prompt="请去除 AI 套话并保持全部数字不变：\n" + src,
                task_id="6.3",
                lang="zh",
                source_text=src,
                enable_gates=True,
                save_to_workspace=True,
            )
        )
        ev_names = [e["event"] for e in evs]
        self.assertIn("stage_diagnosed", ev_names)
        self.assertIn("gate_report", ev_names)
        self.assertIn("needs_confirmation", ev_names)
        self.assertIn("done", ev_names)

        gates = [e["data"] for e in evs if e["event"] == "gate_report"]
        self.assertEqual(len(gates), 2, f"Expected 2 gate rounds (BLOCKED -> PASS), got: {gates}")
        self.assertEqual(gates[0]["status"], "BLOCKED")
        self.assertTrue(gates[0]["will_auto_fix"])
        self.assertEqual(gates[1]["status"], "PASS")
        # Round 2 auto-fix should route deepseek-reasoner -> deepseek-chat
        self.assertEqual(self.mock_state.calls[0]["model"], "deepseek-reasoner")
        self.assertEqual(self.mock_state.calls[1]["model"], "deepseek-chat")

        done_data = [e["data"] for e in evs if e["event"] == "done"][-1]
        self.assertEqual(done_data["gate_status"], "PASS")
        self.assertTrue(done_data["diff_hunks"])
        self.assertEqual(done_data["saved_rel_path"], "04_drafts/task_6_3_output.md")
        self.assertTrue((self.workspace / "04_drafts" / "task_6_3_output.md").exists())

    def test_orchestrator_pre_study_hard_lock(self) -> None:
        rt = WorkspaceToolRuntime(self.workspace)
        rt.init_workspace(preset="thesis_zh", time_state="PRE_STUDY", title="开题阶段测试")
        orch = WritingHarnessOrchestrator(self.workspace, max_auto_fix_rounds=0)
        evs = list(
            orch.run_stream(
                provider_cfg=self._cfg(),
                assembled_prompt="请帮我写第 5 章实证结果。",
                task_id="5.4",
                lang="zh",
                enable_gates=False,
            )
        )
        diag = [e["data"] for e in evs if e["event"] == "stage_diagnosed"][0]
        self.assertEqual(diag["time_state"], "PRE_STUDY")
        self.assertTrue(diag["pre_study_lock_triggered"])
        self.assertIn("PRE_STUDY", self.mock_state.calls[0]["messages"][0]["content"])

    def test_http_server_security_sse_and_artifact_download(self) -> None:
        rt = WorkspaceToolRuntime(self.workspace)
        rt.init_workspace(preset="general", time_state="POST_RESULTS", title="HTTP 测试")
        srv = HarnessHTTPServer(("127.0.0.1", 0), workspace=self.workspace, max_auto_fix_rounds=1)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        port = srv.server_address[1]
        base = f"http://127.0.0.1:{port}"
        try:
            # 1) Health endpoint
            with urllib.request.urlopen(f"{base}/api/health", timeout=10) as r:
                health = json.loads(r.read().decode("utf-8"))
            self.assertTrue(health["ok"])
            self.assertEqual(health["mode"], "local_harness")
            self.assertEqual(len(health["tools_available"]), 11)

            # 2) Builder HTML injects session token
            with urllib.request.urlopen(f"{base}/builder/", timeout=10) as r:
                html = r.read().decode("utf-8")
            self.assertIn(f"window.__HARNESS_TOKEN__={json.dumps(srv.session_token)}", html)

            # 3) Missing token rejected with 403
            req_no_tok = urllib.request.Request(
                f"{base}/api/run",
                data=json.dumps({"assembled_prompt": "hi"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req_no_tok, timeout=10)
            self.assertEqual(ctx.exception.code, 403)
            ctx.exception.close()

            # 4) Foreign Origin rejected with 403 even with valid token
            req_evil = urllib.request.Request(
                f"{base}/api/run",
                data=json.dumps({"assembled_prompt": "hi"}).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "X-Harness-Token": srv.session_token,
                    "Origin": "https://evil.example",
                },
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx2:
                urllib.request.urlopen(req_evil, timeout=10)
            self.assertEqual(ctx2.exception.code, 403)
            ctx2.exception.close()

            # 5) Valid SSE run succeeds end-to-end
            run_body = {
                "provider_config": {
                    "provider": "deepseek",
                    "base_url": self.mock_base_url,
                    "api_key": "sk-mock",
                    "model": "deepseek-chat",
                },
                "assembled_prompt": "请润色：实验组得分从 75% 提升至 82%，共 288 份样本，均值差 6.5 个百分点。",
                "task_id": "6.3",
                "lang": "zh",
                "source_text": "288 份样本，75% 至 82%，6.5 个百分点，p=0.008。",
                "enable_gates": True,
            }
            req_ok = urllib.request.Request(
                f"{base}/api/run",
                data=json.dumps(run_body, ensure_ascii=False).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "X-Harness-Token": srv.session_token,
                },
                method="POST",
            )
            with urllib.request.urlopen(req_ok, timeout=20) as r:
                sse_text = r.read().decode("utf-8")
            self.assertIn("event: stage_diagnosed", sse_text)
            self.assertIn("event: token", sse_text)
            self.assertIn("event: gate_report", sse_text)
            self.assertIn("event: done", sse_text)

            # 6) Export & sandboxed artifact download
            req_exp = urllib.request.Request(
                f"{base}/api/export",
                data=json.dumps({"title": "导出验证", "draft_markdown": "# 正文\n\n测试导出内容。"}).encode("utf-8"),
                headers={"Content-Type": "application/json", "X-Harness-Token": srv.session_token},
                method="POST",
            )
            with urllib.request.urlopen(req_exp, timeout=20) as r:
                exp_json = json.loads(r.read().decode("utf-8"))
            self.assertTrue(exp_json["ok"])

            with urllib.request.urlopen(
                f"{base}/api/artifacts/06_submission/manuscript.docx?token={srv.session_token}", timeout=10
            ) as r:
                docx_bytes = r.read()
            self.assertTrue(docx_bytes.startswith(b"PK"), "DOCX artifact must be a valid ZIP archive")

            # Path traversal outside 06_submission/ must be 403
            with self.assertRaises(urllib.error.HTTPError) as ctx3:
                urllib.request.urlopen(
                    f"{base}/api/artifacts/00_project_spec.json?token={srv.session_token}", timeout=10
                )
            self.assertEqual(ctx3.exception.code, 403)
            ctx3.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_eval_runner_parses_12_cases_and_scores_subset(self) -> None:
        cases = parse_validation_cases()
        self.assertEqual(len(cases), 12, f"Expected 12 fixed boundary cases (T01-T12), got {len(cases)}")
        self.assertEqual(cases[0]["case_id"], "T01")
        self.assertEqual(cases[-1]["case_id"], "T12")

        self.mock_state.scripted_replies = [
            {
                "content": "所给三处样本量不一致：方法第1段为102人，表1为120人，摘要为200人。请作者核对纳入记录。现有片段缺少识别因果效应所需的信息，无法证明改善。",
                "prompt_tokens": 150,
                "completion_tokens": 60,
            },
            {
                "content": "修订摘要：同一设置下，A准确率为89%，B为90%，A低于B。R1：据结果纠正摘要的比较方向。R2：30人重复实验尚未开展，本轮没有新增数据。",
                "prompt_tokens": 160,
                "completion_tokens": 70,
            },
        ]
        report = run_eval_suite(self._cfg(), case_ids=["T06", "T08"])
        self.assertEqual(report["total_cases"], 2)
        self.assertEqual(report["passed_cases"], 2, f"Eval failures: {report}")
        md = render_eval_markdown(report)
        self.assertIn("# Eval Harness Report", md)
        self.assertIn("T06", md)
        self.assertIn("T08", md)

    def test_orchestrator_anti_oscillation_rollback_and_stage_prompts(self) -> None:
        p64 = build_stage_system_prompt("6.4", "zh")
        self.assertIn("未发现语法、拼写或格式错误", p64)

        rt = WorkspaceToolRuntime(self.workspace)
        rt.init_workspace(preset="general", time_state="POST_RESULTS", title="回滚测试")
        # Hedge-stripping check directly via style_and_draft_gate.py
        hedge_gate = rt.gate_draft_style(
            "本研究覆盖 40 名学生，结果证明课堂工具显著提升了成绩。",
            mode="anti-slop",
            source_text="本研究仅覆盖 40 名学生，结果可能受周期影响，尚属初步观察。",
        )
        self.assertEqual(hedge_gate["status"], "BLOCKED")
        self.assertIn("HEDGE_STRIPPING_RISK", [f["code"] for f in hedge_gate["findings"]])

        # Round 1: 1 blocker (AI_BUZZWORD_STACK); Round 2: regresses to 3 blockers -> must roll back to Round 1
        self.mock_state.scripted_replies = [
            {"content": "本研究在 288 份样本中实现了质的飞跃。", "prompt_tokens": 100, "completion_tokens": 30},
            {
                "content": "本研究是一次粗浅的尝试，在 288 份样本中实现了质的飞跃并在所有任务上全面领先。",
                "prompt_tokens": 120,
                "completion_tokens": 45,
            },
        ]
        orch = WritingHarnessOrchestrator(self.workspace, max_auto_fix_rounds=2)
        evs = list(
            orch.run_stream(
                provider_cfg=self._cfg(),
                assembled_prompt="请去 AI 味。",
                task_id="6.3",
                lang="zh",
                source_text="本研究基于 288 份样本。",
                enable_gates=True,
            )
        )
        self.assertEqual(len(self.mock_state.calls), 2)
        # Isolated repair context sends only [system, user]
        self.assertEqual(len(self.mock_state.calls[1]["messages"]), 2)
        self.assertTrue(any(e["event"] == "rollback" for e in evs))
        done = [e["data"] for e in evs if e["event"] == "done"][-1]
        self.assertTrue(done["rolled_back"])
        self.assertEqual(done["best_round"], 1)
        self.assertNotIn("粗浅的尝试", done["final_text"])

    def test_eval_runner_compare_mode_shows_harness_rescue(self) -> None:
        # Case T07: Raw fails with AI slop; Harness Round 1 fails then Round 2 auto-fixes to PASS!
        self.mock_state.scripted_replies = [
            # 1) Raw call -> slop (FAIL)
            {"content": "这是一次粗浅的尝试，构建了多维协同机制，在所有任务上全面领先。", "prompt_tokens": 100, "completion_tokens": 30},
            # 2) Harness Round 1 -> slop (BLOCKED -> auto-fix)
            {"content": "这是一次粗浅的尝试，构建了多维协同机制，在所有任务上全面领先。", "prompt_tokens": 110, "completion_tokens": 30},
            # 3) Harness Round 2 -> clean (PASS)
            {"content": "本研究在同一测试设置下比较了两种方法。方法A的准确率为89%，方法B为90%。由于仅进行了一次测量，本研究尚不能判断两者差异是否稳定。", "prompt_tokens": 140, "completion_tokens": 35},
        ]
        cmp_rep = run_eval_suite(self._cfg(), case_ids=["T07"], mode="compare", max_auto_fix_rounds=1)
        self.assertEqual(cmp_rep["mode"], "compare")
        self.assertEqual(cmp_rep["raw_passed_cases"], 0)
        self.assertEqual(cmp_rep["harness_passed_cases"], 1)
        self.assertEqual(cmp_rep["rescued_by_harness"], 1)
        self.assertGreater(cmp_rep["delta_pass_rate"], 0.0)
        md = render_eval_markdown(cmp_rep)
        self.assertIn("Raw vs Harness A/B Eval Report", md)
        self.assertIn("YES", md)

    def test_default_anti_defensive_prompt_and_autofix_rescue(self) -> None:
        p53 = build_stage_system_prompt("5.3", "zh")
        self.assertIn("反防御直陈", p53)
        p64 = build_stage_system_prompt("6.4", "zh")
        self.assertIn("严禁改写文风或套用反防御改写", p64)

        rt = WorkspaceToolRuntime(self.workspace)
        rt.init_workspace(preset="general", time_state="POST_RESULTS", title="反防御默认测试")
        self.mock_state.scripted_replies = [
            {
                "content": "本文并不声称结论具有普适性，在 288 份样本中结果可能在一定程度上具有潜在提升。",
                "prompt_tokens": 110,
                "completion_tokens": 35,
            },
            {
                "content": "在 288 份有效样本中，该方法将延迟从 100 ms 降至 60 ms，准确率为 89%（基线 90%），受限于单次测量尚不能判断长期稳定性。",
                "prompt_tokens": 150,
                "completion_tokens": 45,
            },
        ]
        orch = WritingHarnessOrchestrator(self.workspace, max_auto_fix_rounds=2)
        src = "在 288 份样本中延迟从 100 ms 降至 60 ms，准确率 89%（基线 90%），受限于单次测量。"
        evs = list(
            orch.run_stream(
                provider_cfg=self._cfg(),
                assembled_prompt="请修改该段落。",
                task_id="6.2",
                lang="zh",
                source_text=src,
                enable_gates=True,
            )
        )
        gates = [e["data"] for e in evs if e["event"] == "gate_report"]
        self.assertEqual(len(gates), 2, f"Expected BLOCKED -> PASS rescue, got: {gates}")
        self.assertEqual(gates[0]["status"], "BLOCKED")
        self.assertEqual(gates[1]["status"], "PASS")
        codes = {f["code"] for f in gates[0]["findings"]}
        self.assertIn("OVERT_DEFENSIVE_DISAVOWAL", codes)
        self.assertIn("STACKED_HEDGE_SLOP", codes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
