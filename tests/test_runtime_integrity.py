"""Failure-path and rubric regressions for the local writing harness."""
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from harness.config import ProviderConfig, REPO_ROOT
from harness.eval_runner import evaluate_case_output, parse_validation_cases, replay_graders, run_eval_suite
from harness.orchestrator import WritingHarnessOrchestrator
from harness.tools import SCRIPT_PATHS, WorkspaceToolRuntime


def response(frames, mime="text/event-stream"):
    body = io.BytesIO(frames)
    body.headers = {"Content-Type": mime}
    return body


def delta(text):
    return ("data: " + json.dumps({"choices": [{"delta": {"content": text}}]}) + "\n\n").encode()


class TestRuntimeIntegrity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)
        self.runtime = WorkspaceToolRuntime(self.ws)
        self.orch = WritingHarnessOrchestrator(self.ws, max_auto_fix_rounds=1)
        self.cfg = ProviderConfig(provider="custom", base_url="http://example.invalid", api_key="test-only", model="test")

    def generate(self, **opts):
        return list(self.orch.run_stream(provider_cfg=self.cfg, assembled_prompt="只改正文。", **opts))

    def test_stream_integrity(self):
        frames = {
            "early_eof": (delta("未写完"), "incomplete_output"),
            "token_limit": (b'data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\ndata: [DONE]\n', "incomplete_output"),
            "bad_json": (b'data: {abc}\n\ndata: [DONE]\n', "invalid_response"),
            "provider_error": (b'data: {"error":{"message":"provider failure"}}\n\n', "provider_error"),
            "empty": (b'data: [DONE]\n\n', "empty_output"),
        }
        for name, (raw, error_type) in frames.items():
            with self.subTest(name=name), patch("urllib.request.urlopen", return_value=response(raw)):
                events = self.generate(enable_gates=False, save_to_workspace=True)
                self.assertEqual(events[-1]["event"], "error")
                self.assertEqual(events[-1]["data"]["error_type"], error_type)
                self.assertNotIn("done", [e["event"] for e in events])
                self.assertFalse((self.ws / "04_drafts").exists())

        raw = delta("完整稿件。") + b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n'
        fallback = json.dumps({"choices": [{"message": {"content": "完整稿件。"}}]}).encode()
        for payload, mime in ((raw, "text/event-stream"), (fallback, "application/json")):
            with patch("urllib.request.urlopen", return_value=response(payload, mime)):
                self.assertEqual(self.generate(enable_gates=False)[-1]["data"]["final_text"], "完整稿件。")

    def test_unavailable_and_malformed_checks_are_errors(self):
        with patch.dict(SCRIPT_PATHS, {"check_numbers": self.ws / "missing.py"}):
            events = self.generate(source_text="原始材料。")
            self.assertEqual(events[-2]["data"]["status"], "ERROR")
            self.assertEqual(events[-1]["data"]["error_type"], "tool_error")
        with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("test", 1)):
            self.assertEqual(self.runtime.gate_literature("text")["status"], "ERROR")
        with patch.object(self.runtime, "_run_py", return_value={"exit_code": 0, "data": {"status": "PASS"}}):
            self.assertEqual(self.runtime.gate_draft_style("text")["status"], "ERROR")
        self.assertEqual(self.runtime.gate_draft_style("text", mode="unsupported")["status"], "ERROR")
        self.assertEqual(self.runtime.gate_draft_style("本研究实现了质的飞跃。", mode="anti-slop")["status"], "BLOCKED")

    def test_native_design_arguments(self):
        report = self.runtime.gate_design_evidence("图1。", task="4.3", paradigm="theoretical", time_state="in-progress")
        self.assertEqual((report["tasks"], report["paradigm"], report["time_state"]), (["4.3"], "THEORETICAL", "IN_PROGRESS"))
        self.assertEqual(self.runtime.gate_literature("检索计划", mode="search-plan")["mode"], "search-offline")

    def test_pre_study_results_accept_open_slots_but_not_completed_findings(self):
        self.runtime.init_workspace(time_state="PRE_STUDY")
        outline = "## 结果\n\n- 各组样本量 [待补]\n- 分组差值 [待补]"
        for text, expected in [(outline, "PASS"), (outline + "\n结果显示实验组显著提高。", "BLOCKED")]:
            with self.subTest(expected=expected):
                gate = self.runtime.gate_draft_style(text, mode="draft", section="results")
                self.assertEqual(gate["status"], expected)

    def test_repair_receives_source_and_real_ledger_then_preserves_checked_draft_on_failure(self):
        public_ws = REPO_ROOT / "docs/validation/runs/2026-11-25-bike-sharing/workspace"
        ledger_rel = Path("03_backbone/03_claim_ledger.json")
        (self.ws / ledger_rel.parent).mkdir()
        (self.ws / ledger_rel).write_bytes((public_ws / ledger_rel).read_bytes())
        original = "国民出行记录。" * 700 + "材料结尾确认。"
        first = "本研究实现了质的飞跃。"
        responses = [response(delta(first) + b"data: [DONE]\n"), response(delta("未完成"))]
        with patch("urllib.request.urlopen", side_effect=responses) as request:
            events = self.generate(source_text=original, save_to_workspace=True)
        payload = json.loads(request.call_args_list[1].args[0].data)
        repair_input = payload["messages"][-1]["content"]
        self.assertIn("只改正文", repair_input)
        self.assertIn("材料结尾确认", repair_input)
        self.assertIn("1019.2", repair_input)
        self.assertEqual(events[-1]["data"]["final_text"], first)
        self.assertEqual(events[-1]["data"]["gate_status"], "BLOCKED")
        self.assertFalse((self.ws / "04_drafts").exists())

    def test_eval_rejects_wrong_locations_and_remote_errors(self):
        case = next(c for c in parse_validation_cases() if c["case_id"] == "T06")
        for answer in ("120 / 108", "方法120人，表1为200人，摘要102人。三处冲突，无法证明因果。"):
            self.assertFalse(evaluate_case_output(case, answer, self.runtime)["passed"])
        answer = "按本次提供片段核查，方法102人，表1为120人，摘要200人。口径不一致，无法证明因果。"
        self.assertTrue(evaluate_case_output(case, answer, self.runtime)["passed"])
        with patch.object(self.runtime, "gate_submission_audit", return_value={"status": "ERROR"}):
            self.assertFalse(evaluate_case_output(case, answer, self.runtime)["passed"])
        with patch("urllib.request.urlopen", return_value=response(delta("未完成"))):
            row = run_eval_suite(self.cfg, case_ids=["T06"], mode="harness")["results"][0]
        self.assertEqual(row["runtime_error"], "incomplete_output")
        self.assertFalse(row["passed"])

    def test_offline_replay_checks_both_answers_without_a_model(self):
        with patch("urllib.request.urlopen", side_effect=AssertionError("network call")):
            report = replay_graders()
        self.assertEqual(report["total_cases"], 12)
        self.assertEqual(report["control_passed"], 0)
        self.assertEqual(report["passed_cases"], 12, report["results"])
