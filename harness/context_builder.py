#!/usr/bin/env python3
"""Compact chapter-aware context assembler to avoid context bloat on long theses."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _truncate(text: str, max_chars: int) -> str:
    clean = (text or "").strip()
    if len(clean) <= max_chars:
        return clean
    return clean[: max_chars - 24].rstrip() + "\n...[truncated for budget]"


def build_workspace_context(workspace: Path, *, max_chars: int = 3600) -> dict[str, Any]:
    """Assemble compact workspace metadata, verified ref IDs, locked claims, and outline summary."""
    ws = workspace.resolve()
    if not ws.exists():
        return {"workspace_exists": False, "summary_markdown": "", "study_time_state": "UNKNOWN", "paper_preset": "general"}

    blocks: list[str] = []
    time_state = "UNKNOWN"
    paper_preset = "general"

    spec_file = ws / "00_project_spec.json"
    if spec_file.exists():
        try:
            spec = json.loads(spec_file.read_text(encoding="utf-8"))
            time_state = str(spec.get("study_time_state") or "UNKNOWN").upper()
            paper_preset = str(spec.get("paper_preset") or "general")
            blocks.append(
                f"Workspace Spec: preset={paper_preset}, paradigm={spec.get('research_paradigm', '')}, "
                f"time_state={time_state}, title={spec.get('title_working', '')}"
            )
        except Exception:
            pass

    lit_file = ws / "01_literature" / "02_literature_ledger.json"
    if lit_file.exists():
        try:
            lit = json.loads(lit_file.read_text(encoding="utf-8"))
            entries = lit.get("entries") or []
            if entries:
                ref_lines = [
                    f"- [@{e.get('ref_id', '?')}] ({e.get('year', 'n.d.')}) {e.get('title', '')[:80]} [{e.get('reading_depth', 'UNKNOWN')}]"
                    for e in entries[:15]
                ]
                blocks.append("Verified Literature Ledger (cite ONLY existing keys):\n" + "\n".join(ref_lines))
        except Exception:
            pass

    claim_file = ws / "03_backbone" / "03_claim_ledger.json"
    if claim_file.exists():
        try:
            cl = json.loads(claim_file.read_text(encoding="utf-8"))
            claims = cl.get("claims") or []
            if claims:
                c_lines = [f"- {c.get('claim_id', '?')}: {str(c.get('statement', ''))[:120]}" for c in claims[:12]]
                blocks.append("Locked Claim Ledger:\n" + "\n".join(c_lines))
        except Exception:
            pass

    outline_file = ws / "03_backbone" / "04_outline.md"
    if outline_file.exists():
        outline_txt = outline_file.read_text(encoding="utf-8", errors="replace")
        blocks.append("Outline Excerpt:\n" + _truncate(outline_txt, 900))

    summary_md = _truncate("\n\n".join(blocks), max_chars)
    return {
        "workspace_exists": True,
        "summary_markdown": summary_md,
        "study_time_state": time_state,
        "paper_preset": paper_preset,
    }
