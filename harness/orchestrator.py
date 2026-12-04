#!/usr/bin/env python3
"""Deterministic academic writing orchestrator: Diagnose -> Draft -> Gate -> Auto-Fix / Pause."""

from __future__ import annotations

import difflib
import json
import threading
import time
from pathlib import Path
from typing import Any, Iterator

from harness.config import ProviderConfig, estimate_cost
from harness.context_builder import build_workspace_context
from harness.providers import OpenAICompatClient, ProviderError
from harness.tools import WorkspaceToolRuntime

SYSTEM_GUARDRAIL_ZH = (
    "你是 AI-prompts-writing 学术写作 Harness 的核心写作与审校引擎。"
    "严格遵守以下硬底线：\n"
    "1. 只依据用户提供的材料和已核实账本落笔，绝不编造数据、参考文献、DOI、统计显著性或未执行的实验。\n"
    "2. 保留原始数字、单位、样本量与必要限定条件；发现多处样本量或数字冲突时，并列列出各版本和位置，绝不私自平均或挑选其中一个。\n"
    "3. 未出结果（PRE_STUDY）阶段绝不把研究计划写成已完成发现，缺失参数保留 [待补]。\n"
    "4. 语言直白准确，去掉空泛套话与空洞自谦，输出结构清晰可直接用于论文正文。"
)

SYSTEM_GUARDRAIL_EN = (
    "You are the core drafting and editorial engine of the AI-prompts-writing academic harness. "
    "Follow these hard guardrails strictly:\n"
    "1. Base every claim strictly on supplied materials and verified ledgers; never invent data, citations, DOIs, p-values, or unrun experiments.\n"
    "2. Preserve exact numbers, units, sample sizes, and scope caveats; when conflicting numbers appear, list each version and location side-by-side without averaging or picking silently.\n"
    "3. In PRE_STUDY state, never write planned analyses as completed results; mark missing items as [TBD].\n"
    "4. Write directly and accurately, removing AI clichés and hollow apologies while preserving academic precision."
)


def compute_line_diff(source_text: str, revised_text: str) -> list[dict[str, str]]:
    """Compute concise line-by-line diff records between source and revised text."""
    if not source_text.strip() or not revised_text.strip():
        return []
    src_lines = source_text.strip().splitlines()
    rev_lines = revised_text.strip().splitlines()
    sm = difflib.SequenceMatcher(a=src_lines, b=rev_lines)
    hunks: list[dict[str, str]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for ln in src_lines[i1:i2]:
                hunks.append({"type": "equal", "text": ln})
        elif tag == "delete":
            for ln in src_lines[i1:i2]:
                hunks.append({"type": "del", "text": ln})
        elif tag == "insert":
            for ln in rev_lines[j1:j2]:
                hunks.append({"type": "add", "text": ln})
        elif tag == "replace":
            for ln in src_lines[i1:i2]:
                hunks.append({"type": "del", "text": ln})
            for ln in rev_lines[j1:j2]:
                hunks.append({"type": "add", "text": ln})
    return hunks[:160]


def _pick_gate_for_task(task_id: str) -> tuple[str, str]:
    stage = (task_id or "6.3").split(".", 1)[0]
    if stage == "2":
        return ("lit_gate", "related-work" if task_id == "2.3" else "search-plan")
    if stage in ("3", "4"):
        return ("design_gate", task_id)
    if stage in ("5", "6"):
        if task_id == "6.3":
            return ("style_gate", "anti-slop")
        if task_id == "6.5":
            return ("style_gate", "anti-defensive")
        if stage == "5":
            return ("style_gate", "draft")
        return ("style_gate", "polish")
    if stage in ("7", "8", "9", "10"):
        return ("audit_gate", task_id)
    return ("style_gate", "polish")


class WritingHarnessOrchestrator:
    """Runs deterministic pre-checks, streamed LLM execution, gate verification, and bounded auto-fix."""

    def __init__(self, workspace: Path, *, max_auto_fix_rounds: int = 2) -> None:
        self.workspace = workspace.resolve()
        self.runtime = WorkspaceToolRuntime(self.workspace)
        self.max_auto_fix_rounds = max(0, min(3, max_auto_fix_rounds))

    def run_stream(
        self,
        *,
        provider_cfg: ProviderConfig,
        assembled_prompt: str,
        task_id: str = "6.3",
        lang: str = "zh",
        paper_preset: str = "general",
        source_text: str = "",
        enable_gates: bool = True,
        confirmed_conflicts: bool = False,
        save_to_workspace: bool = False,
        abort_event: threading.Event | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Yield shared-protocol SSE events: {'event': ..., 'data': {...}}."""
        client = OpenAICompatClient(provider_cfg)

        # 1) Stage diagnosis & workspace context assembly
        ctx = build_workspace_context(self.workspace)
        diag = self.runtime.diagnose() if self.workspace.exists() else {"workspace_exists": False}
        time_state = ctx.get("study_time_state", "UNKNOWN")
        stage = (task_id or "6.3").split(".", 1)[0]

        pre_study_blocked = time_state == "PRE_STUDY" and task_id in ("5.4", "5.6")
        yield {
            "event": "stage_diagnosed",
            "data": {
                "task_id": task_id,
                "stage": stage,
                "time_state": time_state,
                "paper_preset": paper_preset or ctx.get("paper_preset", "general"),
                "workspace_exists": bool(ctx.get("workspace_exists")),
                "pre_study_lock_triggered": pre_study_blocked,
                "recommended_station": diag.get("recommended_station", ""),
            },
        }

        # 2) Pre-generation deterministic numeric conflict scan on source materials
        conflict_alerts: list[dict[str, Any]] = []
        if enable_gates and source_text.strip():
            t0 = time.perf_counter()
            yield {"event": "tool_start", "data": {"tool": "check_numbers.py", "summary": "扫描输入材料中的样本量与数字口径冲突"}}
            scan = self.runtime.scan_numbers_inline([source_text])
            ms = int((time.perf_counter() - t0) * 1000)
            alerts = scan.get("alerts") or []
            conflict_alerts = [a for a in alerts if a.get("code") == "POTENTIAL_SAMPLE_SIZE_DISCREPANCY"]
            yield {
                "event": "tool_result",
                "data": {
                    "tool": "check_numbers.py",
                    "duration_ms": ms,
                    "status": "WARN" if conflict_alerts else "PASS",
                    "distinct_sample_sizes": scan.get("distinct_sample_sizes", []),
                    "alert_count": len(alerts),
                },
            }

        # 3) Build system + user messages with workspace context & hard guardrails
        sys_prompt = SYSTEM_GUARDRAIL_ZH if lang == "zh" else SYSTEM_GUARDRAIL_EN
        if pre_study_blocked:
            sys_prompt += (
                "\n【硬锁触发 PRE_STUDY】当前工作区尚无实证结果，严禁撰写已完成的结果或结论数字；只能输出结构化大纲与 [待补] 槽位。"
                if lang == "zh"
                else "\n[PRE_STUDY HARD LOCK] No empirical results exist yet; output ONLY structured outline slots with [TBD], never completed findings."
            )
        if conflict_alerts and not confirmed_conflicts:
            vals = conflict_alerts[0].get("distinct_values", [])
            sys_prompt += (
                f"\n【检测到原始材料样本量冲突 {vals}】严禁自行平均或择一覆盖，必须在输出中明确列出各处版本并标明 [待作者确认]。"
                if lang == "zh"
                else f"\n[SOURCE SAMPLE-SIZE CONFLICT {vals}] Never average or silently choose one value; list every conflicting figure and mark [AUTHOR CONFIRMATION REQUIRED]."
            )

        user_content = assembled_prompt.strip()
        if ctx.get("summary_markdown"):
            user_content = f"=== Active Workspace Context ===\n{ctx['summary_markdown']}\n\n=== Task Prompt ===\n{user_content}"

        messages: list[dict[str, str]] = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_content},
        ]

        total_prompt_tokens = 0
        total_completion_tokens = 0
        latest_output = ""
        latest_gate: dict[str, Any] = {"status": "SKIPPED", "findings": []}
        max_rounds = 1 + (self.max_auto_fix_rounds if enable_gates else 0)

        for round_idx in range(1, max_rounds + 1):
            if abort_event and abort_event.is_set():
                break

            round_chunks: list[str] = []
            try:
                use_model = provider_cfg.model if round_idx == 1 else provider_cfg.resolved_tool_model()
                for ev in client.stream_chat(messages, model=use_model, abort_event=abort_event):
                    etype = ev["type"]
                    if etype == "reasoning":
                        yield {"event": "reasoning_token", "data": {"delta": ev["delta"], "round": round_idx}}
                    elif etype == "content":
                        round_chunks.append(ev["delta"])
                        yield {"event": "token", "data": {"delta": ev["delta"], "round": round_idx}}
                    elif etype == "usage":
                        total_prompt_tokens += int(ev.get("prompt_tokens") or 0)
                        total_completion_tokens += int(ev.get("completion_tokens") or 0)
                    elif etype == "aborted":
                        yield {"event": "error", "data": {"error_type": "aborted", "message": "已停止生成。"}}
                        return
            except ProviderError as pe:
                yield {
                    "event": "error",
                    "data": {"error_type": pe.error_type, "status_code": pe.status_code, "message": str(pe)},
                }
                return

            latest_output = "".join(round_chunks).strip()
            if not enable_gates or not latest_output:
                break

            # 4) Run deterministic post-generation gate script
            gate_kind, gate_arg = _pick_gate_for_task(task_id)
            t_gate = time.perf_counter()
            yield {"event": "tool_start", "data": {"tool": gate_kind, "summary": f"第 {round_idx} 轮确定性质量门禁检验 ({gate_arg})"}}
            if gate_kind == "lit_gate":
                gate_res = self.runtime.gate_literature(latest_output, mode=gate_arg)
            elif gate_kind == "design_gate":
                gate_res = self.runtime.gate_design_evidence(latest_output, time_state=time_state if time_state != "UNKNOWN" else "POST_RESULTS")
            elif gate_kind == "audit_gate":
                gate_res = self.runtime.gate_submission_audit(latest_output, task=gate_arg)
            else:
                gate_res = self.runtime.gate_draft_style(latest_output, mode=gate_arg, source_text=source_text)
            gate_ms = int((time.perf_counter() - t_gate) * 1000)
            latest_gate = gate_res

            gate_status = str(gate_res.get("status") or "PASS").upper()
            findings = gate_res.get("findings") or []
            yield {
                "event": "tool_result",
                "data": {"tool": gate_kind, "duration_ms": gate_ms, "status": gate_status, "findings_count": len(findings)},
            }
            yield {
                "event": "gate_report",
                "data": {
                    "gate": gate_kind,
                    "status": gate_status,
                    "blocker_count": int(gate_res.get("blocker_count") or 0),
                    "findings": findings[:10],
                    "round": round_idx,
                    "will_auto_fix": gate_status == "BLOCKED" and round_idx < max_rounds,
                },
            }

            if gate_status != "BLOCKED" or round_idx >= max_rounds:
                break

            # Feed structured blocker findings back for bounded auto-repair
            messages.append({"role": "assistant", "content": latest_output})
            fix_prompt = (
                "本地质检脚本拦截了以下硬性问题，请仅针对这些阻断项进行最小修补并重新输出完整正文，不得改动任何未提及的正确数字与事实：\n"
                + json.dumps(findings[:8], ensure_ascii=False, indent=2)
                if lang == "zh"
                else "The deterministic quality gate blocked the draft due to these findings. Fix ONLY these blockers and output the revised text without altering valid numbers or facts:\n"
                + json.dumps(findings[:8], ensure_ascii=False, indent=2)
            )
            messages.append({"role": "user", "content": fix_prompt})
            yield {"event": "token", "data": {"delta": "\n\n---\n\n", "round": round_idx + 1, "reset": True}}

        # 5) Emit explicit author confirmation event when unresolved input numeric conflict exists
        if conflict_alerts and not confirmed_conflicts:
            yield {
                "event": "needs_confirmation",
                "data": {
                    "conflict_code": "POTENTIAL_SAMPLE_SIZE_DISCREPANCY",
                    "distinct_values": conflict_alerts[0].get("distinct_values", []),
                    "message": conflict_alerts[0].get("message", "检测到多处不同样本量，需作者确认口径后再同步修订。"),
                },
            }

        saved_rel: str | None = None
        if save_to_workspace and latest_output:
            saved_path = self.runtime.save_draft_file(f"task_{task_id.replace('.', '_')}_output.md", latest_output)
            saved_rel = str(saved_path.relative_to(self.workspace)).replace("\\", "/")

        usage_summary = estimate_cost(provider_cfg.model, total_prompt_tokens, total_completion_tokens)
        diff_hunks = compute_line_diff(source_text, latest_output)

        yield {
            "event": "done",
            "data": {
                "final_text": latest_output,
                "gate_status": latest_gate.get("status", "SKIPPED"),
                "diff_hunks": diff_hunks,
                "usage": usage_summary,
                "saved_rel_path": saved_rel,
            },
        }
