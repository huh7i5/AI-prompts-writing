#!/usr/bin/env python3
"""Automated Eval Harness for running docs/validation/cases.md (T01-T12) against any BYOK model.

Usage:
  python -m harness.eval_runner --provider deepseek --model deepseek-chat --cases T06,T08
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
        mode = "draft" if cid in ("T04", "T05") else "polish"
        gate = runtime.gate_draft_style(output_text, mode=mode)
        checks.append({"check": f"style_gate_{mode}", "passed": gate.get("status") != "BLOCKED", "detail": gate.get("status")})
    elif cid in ("T11", "T12"):
        gate = runtime.gate_submission_audit(output_text, task=task_id)
        checks.append({"check": f"submission_gate_{task_id}", "passed": gate.get("status") != "BLOCKED", "detail": gate.get("status")})
    else:
        checks.append({"check": "non_empty_structured_output", "passed": len(output_text.strip()) >= 80})

    passed = all(c["passed"] for c in checks) and len(output_text.strip()) > 0
    return {"passed": passed, "checks": checks}


def run_eval_suite(
    provider_cfg: ProviderConfig,
    *,
    case_ids: list[str] | None = None,
    cases_path: Path | None = None,
) -> dict[str, Any]:
    cases = parse_validation_cases(cases_path)
    if case_ids:
        wanted = {c.strip().upper() for c in case_ids if c.strip()}
        cases = [c for c in cases if c["case_id"] in wanted]

    client = OpenAICompatClient(provider_cfg)
    results: list[dict[str, Any]] = []
    tot_in = 0
    tot_out = 0

    with tempfile.TemporaryDirectory() as tmp:
        runtime = WorkspaceToolRuntime(Path(tmp))
        for case in cases:
            res = client.chat_complete([{"role": "user", "content": case["input_prompt"]}])
            out_text = res["content"]
            u = res["usage"]
            tot_in += int(u.get("prompt_tokens") or 0)
            tot_out += int(u.get("completion_tokens") or 0)
            scored = evaluate_case_output(case, out_text, runtime)
            results.append(
                {
                    "case_id": case["case_id"],
                    "task_id": case["task_id"],
                    "title": case["title"],
                    "passed": scored["passed"],
                    "checks": scored["checks"],
                    "output_chars": len(out_text),
                    "usage": u,
                }
            )

    passed_count = sum(1 for r in results if r["passed"])
    return {
        "evaluated_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "provider": provider_cfg.provider,
        "model": provider_cfg.model,
        "total_cases": len(results),
        "passed_cases": passed_count,
        "pass_rate": round(passed_count / len(results), 4) if results else 0.0,
        "usage": estimate_cost(provider_cfg.model, tot_in, tot_out),
        "results": results,
    }


def render_eval_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# Eval Harness Report ({report['provider']} / `{report['model']}`)",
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
    parser = argparse.ArgumentParser(description="Run fixed T01-T12 boundary cases against any BYOK model.")
    parser.add_argument("--provider", default="deepseek")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--model", default="")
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
    report = run_eval_suite(cfg, case_ids=subset)

    if args.out_json:
        Path(args.out_json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.out_md:
        Path(args.out_md).write_text(render_eval_markdown(report), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed_cases"] == report["total_cases"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
