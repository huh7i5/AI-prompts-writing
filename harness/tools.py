#!/usr/bin/env python3
"""Sandboxed wrapper around the 11 verified zero-dependency Python scripts under .agents/skills/."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from harness.config import REPO_ROOT
from harness.verified_tables import check_verified_tables

SKILLS_ROOT = REPO_ROOT / ".agents" / "skills"

SCRIPT_PATHS: dict[str, Path] = {
    "pipeline_doctor": SKILLS_ROOT / "ai-prompt-writing" / "scripts" / "pipeline_doctor.py",
    "lit_search_verify": SKILLS_ROOT / "paper-topic-literature" / "scripts" / "lit_search_verify.py",
    "fulltext_indexer": SKILLS_ROOT / "paper-topic-literature" / "scripts" / "fulltext_indexer.py",
    "lit_gate_check": SKILLS_ROOT / "paper-topic-literature" / "scripts" / "lit_gate_check.py",
    "init_workspace": SKILLS_ROOT / "paper-design-evidence" / "scripts" / "init_workspace.py",
    "design_evidence_gate": SKILLS_ROOT / "paper-design-evidence" / "scripts" / "design_evidence_gate.py",
    "stats_and_plot": SKILLS_ROOT / "paper-design-evidence" / "scripts" / "stats_and_plot.py",
    "style_and_draft_gate": SKILLS_ROOT / "paper-draft-polish" / "scripts" / "style_and_draft_gate.py",
    "check_numbers": SKILLS_ROOT / "paper-audit-submission" / "scripts" / "check_numbers.py",
    "audit_submission_gate": SKILLS_ROOT / "paper-audit-submission" / "scripts" / "audit_submission_gate.py",
    "export_manuscript": SKILLS_ROOT / "paper-audit-submission" / "scripts" / "export_manuscript.py",
}


class WorkspaceSandboxError(PermissionError):
    """Raised when a requested path attempts to escape the active paper workspace."""


class WorkspaceToolRuntime:
    """Safe, workspace-jailed executor for all 1+4 station scripts."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def safe_path(self, rel_or_path: str | Path) -> Path:
        raw = Path(rel_or_path)
        candidate = (self.workspace / raw).resolve() if not raw.is_absolute() else raw.resolve()
        try:
            candidate.relative_to(self.workspace)
        except ValueError as exc:
            raise WorkspaceSandboxError(f"Path '{rel_or_path}' escapes workspace '{self.workspace}'.") from exc
        return candidate

    def available_tools(self) -> list[str]:
        return [name for name, p in SCRIPT_PATHS.items() if p.exists()]

    def _run_py(self, script_key: str, args: list[str], timeout: int = 60) -> dict[str, Any]:
        script = SCRIPT_PATHS[script_key]
        if not script.exists():
            return {"ok": False, "exit_code": 127, "error": f"Script missing: {script}"}
        try:
            proc = subprocess.run(
                [sys.executable, "-B", str(script), *args],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"{script.name} timed out after {timeout} seconds"}
        except OSError as exc:
            return {"ok": False, "error": f"Cannot start {script.name}: {exc}"}
        parsed: Any = None
        stdout = (proc.stdout or "").strip()
        if stdout:
            try:
                parsed = json.loads(stdout)
            except json.JSONDecodeError:
                parsed = None
        return {
            "ok": proc.returncode == 0,
            "exit_code": proc.returncode,
            "data": parsed,
            "stdout": stdout,
            "stderr": (proc.stderr or "").strip(),
        }

    def _tool_failure(self, name: str, result: dict[str, Any]) -> dict[str, Any]:
        detail = result.get("error") or result.get("stderr") or "Invalid or incomplete JSON report"
        return {"status": "ERROR", "tool": name, "exit_code": result.get("exit_code"), "error": str(detail)[-600:]}

    def _run_gate(self, name: str, args: list[str]) -> dict[str, Any]:
        result = self._run_py(name, args)
        data = result.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
            return self._tool_failure(name, result)
        findings = data["findings"]
        if not all(isinstance(f, dict) and "severity" in f for f in findings):
            return self._tool_failure(name, result)
        blockers = sum(f["severity"] == "BLOCKER" for f in findings)
        warnings = sum(f["severity"] == "WARN" for f in findings)
        status = "BLOCKED" if blockers else ("WARN" if warnings else "PASS")
        # argparse also exits with 2; only accept a matching, complete assessment report.
        if (data.get("status"), data.get("blocker_count"), data.get("warn_count"), result.get("exit_code")) == (
            status, blockers, warnings, 2 if blockers else 0
        ):
            return data
        return self._tool_failure(name, result)

    def diagnose(self) -> dict[str, Any]:
        res = self._run_py("pipeline_doctor", ["diagnose", "--workspace", str(self.workspace)])
        data = res.get("data")
        if res.get("ok") and isinstance(data, dict) and "workspace_exists" in data:
            return data
        return self._tool_failure("pipeline_doctor", res)

    def init_workspace(
        self,
        *,
        preset: str = "general",
        paradigm: str = "",
        time_state: str = "PRE_STUDY",
        discipline: str = "",
        title: str = "",
        overwrite: bool = False,
    ) -> dict[str, Any]:
        args = ["init", "--workspace", str(self.workspace), "--preset", preset, "--time-state", time_state]
        if paradigm:
            args.extend(["--paradigm", paradigm])
        if discipline:
            args.extend(["--discipline", discipline])
        if title:
            args.extend(["--title", title])
        if overwrite:
            args.append("--overwrite")
        res = self._run_py("init_workspace", args)
        return res["data"] if isinstance(res.get("data"), dict) else res

    def list_workspace_files(self) -> dict[str, list[str]]:
        if not self.workspace.exists():
            return {}
        out: dict[str, list[str]] = {}
        for sub in ("01_literature", "02_evidence", "03_backbone", "04_drafts", "05_audit", "06_submission"):
            d = self.workspace / sub
            if d.exists():
                out[sub] = sorted(p.name for p in d.iterdir() if p.is_file())
        return out

    def save_draft_file(self, filename: str, content: str) -> Path:
        clean_name = Path(filename).name
        if not clean_name.endswith(".md"):
            clean_name += ".md"
        dst = self.safe_path(Path("04_drafts") / clean_name)
        dst.parent.mkdir(parents=True, exist_ok=True)
        # Concurrent runs may all update this latest-draft alias. Expose only complete files.
        with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            tmp_path.write_bytes(content.encode("utf-8"))
            tmp_path.replace(dst)
        finally:
            tmp_path.unlink(missing_ok=True)
        return dst

    def scan_numbers_inline(self, texts: list[str]) -> dict[str, Any]:
        non_empty = [t for t in texts if t and t.strip()]
        if not non_empty:
            return {"total_blocks_scanned": 0, "alerts": [], "distinct_sample_sizes": []}
        with tempfile.TemporaryDirectory() as tmp:
            paths: list[str] = []
            for idx, txt in enumerate(non_empty, start=1):
                p = Path(tmp) / f"part_{idx}.md"
                p.write_text(txt, encoding="utf-8")
                paths.append(str(p))
            res = self._run_py("check_numbers", ["--inputs", *paths])
            data = res.get("data")
            if res.get("ok") and isinstance(data, dict) and isinstance(data.get("alerts"), list):
                return data
            return self._tool_failure("check_numbers", res)

    def gate_draft_style(self, draft_text: str, *, mode: str = "polish", source_text: str = "",
                         section: str = "general", partial: bool = False) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as tmp:
            draft_file = Path(tmp) / "draft.md"
            draft_file.write_text(draft_text, encoding="utf-8")
            args = ["--draft", str(draft_file), "--mode", mode, "--section", section]
            if source_text.strip():
                src_file = Path(tmp) / "source.md"
                src_file.write_text(source_text, encoding="utf-8")
                args.extend(["--source-text", str(src_file)])
            claim_ledger = self.workspace / "03_backbone" / "03_claim_ledger.json"
            lit_ledger = self.workspace / "01_literature" / "02_literature_ledger.json"
            if claim_ledger.exists():
                args.extend(["--claim-ledger", str(claim_ledger)])
            if lit_ledger.exists():
                args.extend(["--lit-ledger", str(lit_ledger)])
            report = self._run_gate("style_and_draft_gate", args)
            if report["status"] != "ERROR" and mode in {"draft", "polish"}:
                errors = check_verified_tables(self.workspace, draft_text, partial=partial)
                if errors:
                    report["status"] = "BLOCKED"
                    report["blocker_count"] += len(errors)
                    report["findings"] = errors + report["findings"]
            return report

    def gate_literature(self, draft_text: str, *, mode: str = "related-work") -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as tmp:
            draft_file = Path(tmp) / "lit_draft.md"
            draft_file.write_text(draft_text, encoding="utf-8")
            # Preserve older programmatic clients that used the harness spelling.
            args = ["--draft", str(draft_file), "--mode", "search-offline" if mode == "search-plan" else mode]
            lit_ledger = self.workspace / "01_literature" / "02_literature_ledger.json"
            if lit_ledger.exists():
                args.extend(["--ledger", str(lit_ledger)])
            return self._run_gate("lit_gate_check", args)

    def gate_design_evidence(self, draft_text: str, *, task: str = "4.2", time_state: str = "POST_RESULTS",
                             paradigm: str = "QUANTITATIVE") -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as tmp:
            draft_file = Path(tmp) / "design_draft.md"
            draft_file.write_text(draft_text, encoding="utf-8")
            args = ["--draft", str(draft_file), "--task", task, "--time-state", time_state, "--paradigm", paradigm]
            claim_ledger = self.workspace / "03_backbone" / "03_claim_ledger.json"
            if claim_ledger.exists():
                args.extend(["--claim-ledger", str(claim_ledger)])
            return self._run_gate("design_evidence_gate", args)

    def gate_submission_audit(self, draft_text: str, *, task: str = "7.1", partial_scope: bool = False,
                              no_new_experiments: bool = False, unconfirmed_declarations: bool = False) -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as tmp:
            draft_file = Path(tmp) / "audit_draft.md"
            draft_file.write_text(draft_text, encoding="utf-8")
            args = ["--draft", str(draft_file), "--task", task]
            if partial_scope:
                args.append("--partial-scope")
            if no_new_experiments:
                args.append("--no-new-experiments")
            if unconfirmed_declarations:
                args.append("--unconfirmed-declarations")
            claim_ledger = self.workspace / "03_backbone" / "03_claim_ledger.json"
            if claim_ledger.exists():
                args.extend(["--claim-ledger", str(claim_ledger)])
            return self._run_gate("audit_submission_gate", args)

    def search_fulltext(self, query: str, top_k: int = 4) -> dict[str, Any]:
        idx_file = self.safe_path("01_literature/fulltext_chunks.jsonl")
        if not idx_file.exists():
            return {"status": "MISSING_INDEX", "total_hits": 0, "top_hits": []}
        res = self._run_py("fulltext_indexer", ["search", "--index", str(idx_file), "--query", query, "--top-k", str(top_k)])
        data = res.get("data")
        if isinstance(data, dict) and data.get("status") in ("OK", "NO_MATCH", "MISSING_INDEX", "ERROR"):
            return data
        return {**self._tool_failure("fulltext_indexer", res), "total_hits": 0, "top_hits": []}

    def export_manuscript(
        self,
        *,
        tex_template: str = "ctexart",
        title: str = "",
        authors: str = "",
        draft_markdown: str = "",
    ) -> dict[str, Any]:
        out_dir = self.safe_path("06_submission")
        out_dir.mkdir(parents=True, exist_ok=True)
        out_docx = out_dir / "manuscript.docx"
        out_tex = out_dir / ("main.tex" if tex_template in ("ctexbook", "thuthesis", "pkuthss", "sjtuthesis", "ustcthesis") else "manuscript.tex")

        if draft_markdown.strip():
            self.save_draft_file("01_harness_output.md", draft_markdown)

        args = [
            "--workspace",
            str(self.workspace),
            "--out-docx",
            str(out_docx),
            "--out-tex",
            str(out_tex),
        ]
        if tex_template and tex_template != "default":
            args.extend(["--tex-template", tex_template])
        if title:
            args.extend(["--title", title])
        if authors:
            args.extend(["--authors", authors])

        res = self._run_py("export_manuscript", args, timeout=90)
        if isinstance(res.get("data"), dict):
            data = dict(res["data"])
            data["docx_rel"] = "06_submission/manuscript.docx" if out_docx.exists() else None
            data["tex_rel"] = f"06_submission/{out_tex.name}" if out_tex.exists() else None
            return data
        return {"status": "ERROR", "error": res.get("stderr") or res.get("stdout")}
