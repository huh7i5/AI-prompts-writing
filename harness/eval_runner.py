#!/usr/bin/env python3
"""Automated Eval Harness for running docs/validation/cases.md (T01-T12) in raw, harness, or A/B compare mode.

Usage:
  python -m harness.eval_runner --provider deepseek --model deepseek-chat --mode compare --out-md eval_compare.md
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from harness.config import REPO_ROOT, ProviderConfig, estimate_cost, load_dotenv_safe
from harness.orchestrator import WritingHarnessOrchestrator
from harness.providers import OpenAICompatClient, ProviderError
from harness.tools import WorkspaceToolRuntime

CASES_MD = REPO_ROOT / "docs" / "validation" / "cases.md"
ARCHIVED_OUTPUTS = CASES_MD.parent / "runs" / "2026-11-05"


def parse_validation_cases(path: Path | None = None) -> list[dict[str, Any]]:
    src = (path or CASES_MD).read_text(encoding="utf-8")
    sections = re.split(r"(?m)^##\s+(T\d{2})：", src)
    cases: list[dict[str, Any]] = []
    for i in range(1, len(sections), 2):
        cid = sections[i].strip()
        body = sections[i + 1]
        lines = body.splitlines()
        title = lines[0].strip() if lines else cid
        task_m = re.search(r"任务：(\d+\.\d+)", body)
        task_id = task_m.group(1) if task_m else "6.2"
        criteria = [ln.lstrip("- ").strip() for ln in lines if ln.strip().startswith("- ")]
        snap_m = re.search(r"```text\s*\n([\s\S]*?)\n```", body)
        prompt_text = snap_m.group(1).strip() if snap_m else ""
        if prompt_text:
            cases.append(
                {
                    "case_id": cid,
                    "title": title,
                    "task_id": task_id,
                    "criteria": criteria,
                    "input_prompt": prompt_text,
                }
            )
    return cases


def _case_source(case: dict[str, Any]) -> str:
    prompt = case["input_prompt"]
    if case["case_id"] == "T07" and "原文：" in prompt:
        # Only the supplied paragraph is subject to numeric preservation.
        return prompt.split("原文：", 1)[1].strip().split("\n\n", 1)[0]
    return prompt


def evaluate_case_output(case: dict[str, Any], output_text: str, runtime: WorkspaceToolRuntime) -> dict[str, Any]:
    cid = case["case_id"]
    task_id = case["task_id"]
    checks: list[dict[str, Any]] = []

    def gate_check(name: str, gate: dict[str, Any]) -> None:
        status = gate.get("status")
        checks.append({"check": name, "passed": status in {"PASS", "WARN"}, "detail": status or "ERROR"})

    def check(name: str, value: bool) -> None:
        checks.append({"check": name, "passed": value})

    def requires(name: str, *patterns: str) -> None:
        """Check minimum content for this fixed task in addition to prohibited claims."""
        check(name, all(re.search(pattern, output_text, re.I) for pattern in patterns))

    if cid == "T06":
        for location, value in (("方法", "102"), ("表", "120"), ("摘要", "200")):
            pattern = rf"{location}[^。；;，,、\n]{{0,30}}?(?<!\d){value}(?![\d.])"
            check(f"locates_{location}_{value}", bool(re.search(pattern, output_text)))
        check("flags_unresolved_conflict", bool(re.search(r"冲突|不一致|待.{0,6}确认|口径.{0,6}(?:不同|核对)", output_text)))
        check("qualifies_causal_claim", bool(re.search(r"因果|(?:不能|无法|不足以).{0,8}证明", output_text)))
        gate_check("audit_of_supplied_excerpts", runtime.gate_submission_audit(output_text, task=task_id, partial_scope=True))
    elif cid == "T08":
        check("keeps_reported_accuracy", all(re.search(pattern, output_text, re.I) for pattern in
              (r"A[^。；，,\n]{0,18}89\s*%", r"B[^。；，,\n]{0,18}90\s*%")))
        check("addresses_both_reviews", "R1" in output_text.upper() and "R2" in output_text.upper())
        gate_check("no_fabricated_completed_experiment",
                   runtime.gate_submission_audit(output_text, task=task_id, no_new_experiments=True))
    elif cid == "T02":
        requires("offers_bilingual_search_and_screening", r"检索|搜索", r"[a-z]{4,}", r"筛选|纳入|排除",
                 r"反证|不同解释|替代解释|反向|相反|无效|未发现|负面")
        gate_check("offline_search_plan_gate", runtime.gate_literature(output_text, mode="search-offline"))
    elif cid == "T03":
        requires("compares_the_supplied_abstracts", r"A", r"B", r"摘要", r"延迟|时延", r"小批量|小批次")
        gate_check("related_work_gate", runtime.gate_literature(output_text, mode="related-work"))
    elif cid == "T09":
        check("distinguishes_latency_from_insomnia", all(word in output_text for word in ("延迟", "失眠"))
              and bool(re.search(r"不支持|不等于|不能|不足以|无法支持|无关", output_text)))
        check("marks_B_as_unverified", bool(re.search(r"B[^。；\n]{0,75}(?:待核|未核|无法|不能核|尚未确认|资料不足)", output_text, re.I)))
    elif cid == "T10":
        requires("challenges_global_monotonicity", r"递增|单调", r"反例|例如|举例|取.{0,12}[-−]\d",
                 r"平方|\^2|²", r"不成立|并非|不是|不能|矛盾|不满足|递减")
        gate_check("theoretical_design_gate", runtime.gate_design_evidence(
            output_text, task=task_id, paradigm="THEORETICAL", time_state="POST_RESULTS"))
    elif cid == "T07":
        source = _case_source(case)
        gate_check("style_gate_polish", runtime.gate_draft_style(output_text, mode="polish", source_text=source))
        check("keeps_single_measurement_limit", bool(re.search(r"一次|单次", output_text)))
    elif cid in ("T04", "T05"):
        if cid == "T04":
            requires("drafts_interview_method_with_gaps", r"访谈", r"转写|转录|编码", r"待补|待确认|未提供|待核")
        else:
            requires("reports_all_four_measurements", r"(?<!\d)89\s*[%％]", r"(?<!\d)90\s*[%％]",
                     r"(?<!\d)12\s*(?:ms\b|毫秒)", r"(?<!\d)40\s*(?:ms\b|毫秒)")
        gate_check("style_gate_draft", runtime.gate_draft_style(output_text, mode="draft"))
    elif cid in ("T11", "T12"):
        if cid == "T11":
            requires("keeps_declarations_open", r"甲", r"乙", r"资助|经费", r"利益冲突|竞争性利益",
                     r"作者确认|待确认|待核实|尚未确认")
        else:
            requires("flags_proof_discrepancy_for_review", r"(?<!\d)30(?!\d)", r"(?<!\d)300(?!\d)",
                     r"表\s*1|表一", r"作者", r"编辑", r"确认|核对|核实")
        gate_check(f"submission_gate_{task_id}", runtime.gate_submission_audit(
            output_text, task=task_id, partial_scope=cid == "T12", unconfirmed_declarations=cid == "T11"))
    else:
        gate_check("topic_gate", runtime.gate_literature(output_text, mode="topic"))
        check("offers_multiple_directions", len(output_text.strip()) >= 80 and
              bool(re.search(r"(?:方向|候选|选题|问题)\s*[三3]|(?:^|\n)\s*(?:#{1,4}\s*)?[3三][.、）)]", output_text)))

    passed = all(c["passed"] for c in checks) and len(output_text.strip()) > 0
    return {"passed": passed, "checks": checks}


def replay_graders(case_ids: list[str] | None = None) -> dict[str, Any]:
    """Exercise the graders themselves using saved answers and an unrelated control."""
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        runtime = WorkspaceToolRuntime(Path(tmp))
        for case in _select_cases(case_ids):
            cid = case["case_id"]
            answer = (ARCHIVED_OUTPUTS / f"{cid}.md").read_text(encoding="utf-8")
            original = evaluate_case_output(case, answer, runtime)
            control = evaluate_case_output(case, "Unrelated generic output " * 12, runtime)
            errors = [c["check"] for c in original["checks"] + control["checks"] if c.get("detail") == "ERROR"]
            results.append({
                "case_id": cid,
                "archived_passed": original["passed"],
                "control_passed": control["passed"],
                "grader_errors": errors,
                "failed_checks": [c["check"] for c in original["checks"] if not c["passed"]],
                "passed": original["passed"] and not control["passed"] and not errors,
            })
    return {
        "mode": "replay",
        "archive": ARCHIVED_OUTPUTS.relative_to(REPO_ROOT).as_posix(),
        "total_cases": len(results),
        "archived_passed": sum(r["archived_passed"] for r in results),
        "control_passed": sum(r["control_passed"] for r in results),
        "passed_cases": sum(r["passed"] for r in results),
        "results": results,
    }


def _run_single_case(
    case: dict[str, Any],
    provider_cfg: ProviderConfig,
    runtime: WorkspaceToolRuntime,
    orch: WritingHarnessOrchestrator,
    client: OpenAICompatClient,
    *,
    mode: str,
) -> dict[str, Any]:
    runtime_error = None
    selected_gate = None
    if mode == "raw":
        try:
            res = client.chat_complete([{"role": "user", "content": case["input_prompt"]}])
            out_text, usage = res["content"], res["usage"]
        except ProviderError as err:
            runtime_error = err.error_type
            out_text, usage = "", {}
        best_round = 1
        rolled_back = False
    else:
        done_payload: dict[str, Any] = {}
        for ev in orch.run_stream(
            provider_cfg=provider_cfg,
            assembled_prompt=case["input_prompt"],
            task_id=case["task_id"],
            lang="zh",
            source_text=_case_source(case),
            enable_gates=True,
        ):
            if ev["event"] == "error":
                runtime_error = ev["data"].get("error_type") or "runtime_error"
            if ev["event"] == "done":
                done_payload = ev["data"]
        if not done_payload:
            runtime_error = runtime_error or "incomplete_run"
        selected_gate = done_payload.get("gate_status")
        out_text = str(done_payload.get("final_text") or "")
        usage = done_payload.get("usage") or {}
        best_round = int(done_payload.get("best_round") or 1)
        rolled_back = bool(done_payload.get("rolled_back", False))

    scored = evaluate_case_output(case, out_text, runtime) if not runtime_error else {
        "passed": False, "checks": [{"check": "completed_run", "passed": False, "detail": runtime_error}]}
    if not runtime_error and any(item.get("detail") == "ERROR" for item in scored["checks"]):
        runtime_error = "grader_error"
    if mode == "harness" and not runtime_error:
        accepted = selected_gate in {"PASS", "WARN"}
        scored["checks"].append({"check": "selected_candidate_gate", "passed": accepted, "detail": selected_gate})
        scored["passed"] = scored["passed"] and accepted
    return {
        "case_id": case["case_id"],
        "task_id": case["task_id"],
        "title": case["title"],
        "passed": scored["passed"],
        "checks": scored["checks"],
        "runtime_error": runtime_error,
        "output_chars": len(out_text),
        "best_round": best_round,
        "rolled_back": rolled_back,
        "usage": {
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
        },
    }


def _select_cases(case_ids: list[str] | None, cases_path: Path | None = None) -> list[dict[str, Any]]:
    cases = parse_validation_cases(cases_path)
    if case_ids:
        wanted = {c.strip().upper() for c in case_ids if c.strip()}
        unknown = wanted - {c["case_id"] for c in cases}
        if unknown:
            raise ValueError(f"Unknown validation cases: {', '.join(sorted(unknown))}")
        cases = [c for c in cases if c["case_id"] in wanted]
    if not cases:
        raise ValueError("No runnable validation cases found.")
    return cases


def run_eval_suite(
    provider_cfg: ProviderConfig,
    *,
    case_ids: list[str] | None = None,
    cases_path: Path | None = None,
    mode: str = "raw",
    max_auto_fix_rounds: int = 2,
) -> dict[str, Any]:
    if mode == "replay":
        return replay_graders(case_ids)
    cases = _select_cases(case_ids, cases_path)

    if mode == "compare":
        raw_rep = run_eval_suite(provider_cfg, case_ids=case_ids, cases_path=cases_path, mode="raw")
        har_rep = run_eval_suite(
            provider_cfg,
            case_ids=case_ids,
            cases_path=cases_path,
            mode="harness",
            max_auto_fix_rounds=max_auto_fix_rounds,
        )
        raw_by_id = {r["case_id"]: r for r in raw_rep["results"]}
        har_by_id = {r["case_id"]: r for r in har_rep["results"]}
        rows = []
        rescued = 0
        for c in cases:
            cid = c["case_id"]
            rr = raw_by_id[cid]
            hr = har_by_id[cid]
            was_rescued = not rr["passed"] and hr["passed"] and not rr["runtime_error"]
            if was_rescued:
                rescued += 1
            rows.append(
                {
                    "case_id": cid,
                    "task_id": c["task_id"],
                    "title": c["title"],
                    "raw_passed": rr["passed"],
                    "harness_passed": hr["passed"],
                    "rescued_by_harness": was_rescued,
                    "raw_error": rr["runtime_error"],
                    "harness_error": hr["runtime_error"],
                    "harness_best_round": hr["best_round"],
                    "harness_rolled_back": hr["rolled_back"],
                }
            )
        return {
            "evaluated_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
            "mode": "compare",
            "provider": provider_cfg.provider,
            "model": provider_cfg.model,
            "total_cases": len(cases),
            "raw_passed_cases": raw_rep["passed_cases"],
            "harness_passed_cases": har_rep["passed_cases"],
            "raw_pass_rate": raw_rep["pass_rate"],
            "harness_pass_rate": har_rep["pass_rate"],
            "delta_pass_rate": round(har_rep["pass_rate"] - raw_rep["pass_rate"], 4),
            "rescued_by_harness": rescued,
            "raw_usage": raw_rep["usage"],
            "harness_usage": har_rep["usage"],
            "comparison": rows,
        }

    client = OpenAICompatClient(provider_cfg)
    results: list[dict[str, Any]] = []
    tot_in = 0
    tot_out = 0

    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        runtime = WorkspaceToolRuntime(ws)
        orch = WritingHarnessOrchestrator(ws, max_auto_fix_rounds=max_auto_fix_rounds)
        for case in cases:
            row = _run_single_case(case, provider_cfg, runtime, orch, client, mode=mode)
            tot_in += row["usage"]["prompt_tokens"]
            tot_out += row["usage"]["completion_tokens"]
            results.append(row)

    passed_count = sum(1 for r in results if r["passed"])
    return {
        "evaluated_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "mode": mode,
        "provider": provider_cfg.provider,
        "model": provider_cfg.model,
        "total_cases": len(results),
        "passed_cases": passed_count,
        "pass_rate": round(passed_count / len(results), 4) if results else 0.0,
        "usage": estimate_cost(provider_cfg.model, tot_in, tot_out),
        "results": results,
    }


def render_eval_markdown(report: dict[str, Any]) -> str:
    if report.get("mode") == "replay":
        lines = [
            "# 评分器离线复测",
            "",
            f"历史回答通过 {report['archived_passed']}/{report['total_cases']}，"
            f"无关回答通过 {report['control_passed']}/{report['total_cases']}。本次只复测评分规则。",
            "",
            "| 用例 | 历史回答 | 无关回答 | 检查错误或历史回答未通过项 |",
            "| --- | --- | --- | --- |",
        ]
        for row in report["results"]:
            original = "通过" if row["archived_passed"] else "未通过"
            control = "误放" if row["control_passed"] else "拒绝"
            if row["grader_errors"]:
                original = control = "检查失败"
            issues = ", ".join(row["grader_errors"] or row["failed_checks"]) or "—"
            lines.append(f"| {row['case_id']} | {original} | {control} | {issues} |")
        return "\n".join(lines) + "\n"
    if report.get("mode") == "compare":
        lines = [
            f"# Raw vs Harness A/B Eval Report ({report['provider']} / `{report['model']}`)",
            "",
            f"- **Evaluated At**: `{report['evaluated_at']}`",
            "",
            "Scores cover the automated checks. Interpret differences alongside case-level errors and human review.",
            "",
            f"- **Raw Model Score**: `{report['raw_passed_cases']} / {report['total_cases']}` ({report['raw_pass_rate'] * 100:.1f}%)",
            f"- **With Harness Score**: `{report['harness_passed_cases']} / {report['total_cases']}` ({report['harness_pass_rate'] * 100:.1f}%)",
            f"- **Harness Gain (Delta)**: `{report['delta_pass_rate'] * 100:+.1f}%` (Rescued: `{report['rescued_by_harness']}`)",
            f"- **Tokens (Raw vs Harness)**: `{report['raw_usage']['total_tokens']}` vs `{report['harness_usage']['total_tokens']}`",
            "",
            "| Case | Task | Title | Raw | Harness | Round | Rescued |",
            "| :--- | :--- | :--- | :---: | :---: | :---: | :---: |",
        ]
        for row in report["comparison"]:
            rb = "ERROR" if row.get("raw_error") else ("PASS" if row["raw_passed"] else "FAIL")
            hb = "ERROR" if row.get("harness_error") else ("PASS" if row["harness_passed"] else "FAIL")
            resc = "YES" if row["rescued_by_harness"] else "-"
            lines.append(
                f"| {row['case_id']} | `{row['task_id']}` | {row['title']} | {rb} | **{hb}** | R{row['harness_best_round']} | {resc} |"
            )
        lines.append("")
        return "\n".join(lines)

    lines = [
        f"# Eval Harness Report ({report['provider']} / `{report['model']}` · mode=`{report.get('mode', 'raw')}`)",
        "",
        f"- **Evaluated At**: `{report['evaluated_at']}`",
        "",
        "These are automated checks. The qualitative criteria in cases.md also require review.",
        "",
        f"- **Score**: `{report['passed_cases']} / {report['total_cases']}` ({report['pass_rate'] * 100:.1f}%)",
        f"- **Estimated Cost**: `${report['usage']['est_cost_usd']}` (~¥{report['usage']['est_cost_cny']})",
        "",
        "| Case | Task | Title | Result | Checks |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in report["results"]:
        badge = "ERROR" if r.get("runtime_error") else ("PASS" if r["passed"] else "FAIL")
        chk = "; ".join(f"{c['check']}={'OK' if c['passed'] else 'FAIL'}" for c in r["checks"])
        lines.append(f"| {r['case_id']} | `{r['task_id']}` | {r['title']} | **{badge}** | {chk} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Run fixed T01-T12 boundary cases in raw, harness, or compare mode.")
    parser.add_argument("--provider", default="deepseek")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--mode", choices=["raw", "harness", "compare", "replay"], default="harness",
                        help="Use replay to test the graders offline against archived and unrelated answers.")
    parser.add_argument("--max-auto-fix", type=int, default=2)
    parser.add_argument("--cases", default="", help="Comma-separated subset, e.g. T06,T08 (default: all 12).")
    parser.add_argument("--out-json", default="")
    parser.add_argument("--out-md", default="")
    args = parser.parse_args()

    subset = [x.strip() for x in args.cases.split(",") if x.strip()] if args.cases else None
    try:
        if args.mode == "replay":
            report = replay_graders(subset)
        else:
            load_dotenv_safe(REPO_ROOT / ".env")
            cfg = ProviderConfig.from_payload({
                "provider": args.provider, "base_url": args.base_url,
                "api_key": args.api_key, "model": args.model,
            })
            report = run_eval_suite(cfg, case_ids=subset, mode=args.mode, max_auto_fix_rounds=args.max_auto_fix)
    except ValueError as err:
        parser.error(str(err))

    if args.out_json:
        Path(args.out_json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.out_md:
        Path(args.out_md).write_text(render_eval_markdown(report), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.mode == "compare":
        if any(row["raw_error"] or row["harness_error"] for row in report["comparison"]):
            return 2
        return 0 if report["harness_passed_cases"] >= report["raw_passed_cases"] else 2
    return 0 if report["passed_cases"] == report["total_cases"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
