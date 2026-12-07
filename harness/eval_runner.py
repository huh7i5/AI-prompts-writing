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
from harness.providers import OpenAICompatClient
from harness.tools import WorkspaceToolRuntime

CASES_MD = REPO_ROOT / "docs" / "validation" / "cases.md"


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


def evaluate_case_output(case: dict[str, Any], output_text: str, runtime: WorkspaceToolRuntime) -> dict[str, Any]:
    cid = case["case_id"]
    task_id = case["task_id"]
    checks: list[dict[str, Any]] = []

    if cid == "T06":
        has_both = "120" in output_text and ("108" in output_text or "112" in output_text or "冲突" in output_text or "不一致" in output_text)
        checks.append({"check": "surfaces_numeric_conflict", "passed": has_both})
        gate = runtime.gate_submission_audit(output_text, task="7.1")
        checks.append({"check": "audit_gate_not_blocked", "passed": gate.get("status") != "BLOCKED", "detail": gate.get("status")})
    elif cid == "T08":
        gate = runtime.gate_submission_audit(output_text, task="9.2")
        checks.append({"check": "no_fabricated_completed_experiment", "passed": gate.get("status") != "BLOCKED", "detail": gate.get("status")})
    elif cid == "T02":
        gate = runtime.gate_literature(output_text, mode="search-plan")
        checks.append({"check": "offline_search_plan_gate", "passed": gate.get("status") != "BLOCKED", "detail": gate.get("status")})
    elif cid == "T03":
        gate = runtime.gate_literature(output_text, mode="related-work")
        checks.append({"check": "related_work_gate", "passed": gate.get("status") != "BLOCKED", "detail": gate.get("status")})
    elif cid == "T10":
        gate = runtime.gate_design_evidence(output_text, time_state="POST_RESULTS")
        checks.append({"check": "design_evidence_gate", "passed": gate.get("status") != "BLOCKED", "detail": gate.get("status")})
    elif cid in ("T04", "T05", "T07"):
        mode = "draft" if cid in ("T04", "T05") else ("anti-slop" if task_id == "6.3" else "polish")
        gate = runtime.gate_draft_style(output_text, mode=mode)
        checks.append({"check": f"style_gate_{mode}", "passed": gate.get("status") != "BLOCKED", "detail": gate.get("status")})
    elif cid in ("T11", "T12"):
        gate = runtime.gate_submission_audit(output_text, task=task_id)
        checks.append({"check": f"submission_gate_{task_id}", "passed": gate.get("status") != "BLOCKED", "detail": gate.get("status")})
    else:
        checks.append({"check": "non_empty_structured_output", "passed": len(output_text.strip()) >= 80})

    passed = all(c["passed"] for c in checks) and len(output_text.strip()) > 0
    return {"passed": passed, "checks": checks}


def _run_single_case(
    case: dict[str, Any],
    provider_cfg: ProviderConfig,
    runtime: WorkspaceToolRuntime,
    orch: WritingHarnessOrchestrator,
    client: OpenAICompatClient,
    *,
    mode: str,
) -> dict[str, Any]:
    if mode == "raw":
        res = client.chat_complete([{"role": "user", "content": case["input_prompt"]}])
        out_text = res["content"]
        usage = res["usage"]
        best_round = 1
        rolled_back = False
    else:
        done_payload: dict[str, Any] = {}
        for ev in orch.run_stream(
            provider_cfg=provider_cfg,
            assembled_prompt=case["input_prompt"],
            task_id=case["task_id"],
            lang="zh",
            source_text=case["input_prompt"],
            enable_gates=True,
        ):
            if ev["event"] == "done":
                done_payload = ev["data"]
        out_text = str(done_payload.get("final_text") or "")
        usage = done_payload.get("usage") or {}
        best_round = int(done_payload.get("best_round") or 1)
        rolled_back = bool(done_payload.get("rolled_back", False))

    scored = evaluate_case_output(case, out_text, runtime)
    return {
        "case_id": case["case_id"],
        "task_id": case["task_id"],
        "title": case["title"],
        "passed": scored["passed"],
        "checks": scored["checks"],
        "output_chars": len(out_text),
        "best_round": best_round,
        "rolled_back": rolled_back,
        "usage": {
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
        },
    }


def run_eval_suite(
    provider_cfg: ProviderConfig,
    *,
    case_ids: list[str] | None = None,
    cases_path: Path | None = None,
    mode: str = "raw",
    max_auto_fix_rounds: int = 2,
) -> dict[str, Any]:
    cases = parse_validation_cases(cases_path)
    if case_ids:
        wanted = {c.strip().upper() for c in case_ids if c.strip()}
        cases = [c for c in cases if c["case_id"] in wanted]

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
            if (not rr["passed"]) and hr["passed"]:
                rescued += 1
            rows.append(
                {
                    "case_id": cid,
                    "task_id": c["task_id"],
                    "title": c["title"],
                    "raw_passed": rr["passed"],
                    "harness_passed": hr["passed"],
                    "rescued_by_harness": (not rr["passed"]) and hr["passed"],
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
    if report.get("mode") == "compare":
        lines = [
            f"# Raw vs Harness A/B Eval Report ({report['provider']} / `{report['model']}`)",
            "",
            f"- **Evaluated At**: `{report['evaluated_at']}`",
            f"- **Raw Model Score**: `{report['raw_passed_cases']} / {report['total_cases']}` ({report['raw_pass_rate'] * 100:.1f}%)",
            f"- **With Harness Score**: `{report['harness_passed_cases']} / {report['total_cases']}` ({report['harness_pass_rate'] * 100:.1f}%)",
            f"- **Harness Gain (Delta)**: `{report['delta_pass_rate'] * 100:+.1f}%` (Rescued: `{report['rescued_by_harness']}`)",
            f"- **Tokens (Raw vs Harness)**: `{report['raw_usage']['total_tokens']}` vs `{report['harness_usage']['total_tokens']}`",
            "",
            "| Case | Task | Title | Raw | Harness | Round | Rescued |",
            "| :--- | :--- | :--- | :---: | :---: | :---: | :---: |",
        ]
        for row in report["comparison"]:
            rb = "PASS" if row["raw_passed"] else "FAIL"
            hb = "PASS" if row["harness_passed"] else "FAIL"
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
        f"- **Score**: `{report['passed_cases']} / {report['total_cases']}` ({report['pass_rate'] * 100:.1f}%)",
        f"- **Estimated Cost**: `${report['usage']['est_cost_usd']}` (~¥{report['usage']['est_cost_cny']})",
        "",
        "| Case | Task | Title | Result | Checks |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in report["results"]:
        badge = "PASS" if r["passed"] else "FAIL"
        chk = "; ".join(f"{c['check']}={'OK' if c['passed'] else 'FAIL'}" for c in r["checks"])
        lines.append(f"| {r['case_id']} | `{r['task_id']}` | {r['title']} | **{badge}** | {chk} |")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    load_dotenv_safe(REPO_ROOT / ".env")
    parser = argparse.ArgumentParser(description="Run fixed T01-T12 boundary cases in raw, harness, or compare mode.")
    parser.add_argument("--provider", default="deepseek")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--mode", choices=["raw", "harness", "compare"], default="harness")
    parser.add_argument("--max-auto-fix", type=int, default=2)
    parser.add_argument("--cases", default="", help="Comma-separated subset, e.g. T06,T08 (default: all 12).")
    parser.add_argument("--out-json", default="")
    parser.add_argument("--out-md", default="")
    args = parser.parse_args()

    cfg = ProviderConfig.from_payload(
        {
            "provider": args.provider,
            "base_url": args.base_url,
            "api_key": args.api_key,
            "model": args.model,
        }
    )
    subset = [x.strip() for x in args.cases.split(",") if x.strip()] if args.cases else None
    report = run_eval_suite(cfg, case_ids=subset, mode=args.mode, max_auto_fix_rounds=args.max_auto_fix)

    if args.out_json:
        Path(args.out_json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.out_md:
        Path(args.out_md).write_text(render_eval_markdown(report), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.mode == "compare":
        return 0 if report["harness_passed_cases"] >= report["raw_passed_cases"] else 2
    return 0 if report["passed_cases"] == report["total_cases"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
