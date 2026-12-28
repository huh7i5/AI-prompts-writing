#!/usr/bin/env python3
"""Friendly CLI for taking over a mid-flight paper project (offline triage + workspace bootstrap).

Usage:
  python scripts/takeover_paper.py inspect --input ./my_half_paper
  python scripts/takeover_paper.py init --input ./my_half_paper --workspace .scratch/my_paper --mode hitl --gap-policy narrow_to_existing
  python scripts/takeover_paper.py init --input ./my_half_paper --workspace .scratch/my_fast --mode fast --gap-policy narrow_to_existing
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness.takeover import (
    EXECUTION_MODES,
    GAP_POLICIES,
    bootstrap_workspace,
    inspect_path,
    render_triage_markdown,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inspect a mid-flight academic paper folder and bootstrap a HITL or Fast-Track workspace."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="Offline triage of a half-finished paper folder or file (0 tokens).")
    p_inspect.add_argument("--input", required=True, type=Path, help="Path to existing draft file or project directory.")
    p_inspect.add_argument("--lang", default="zh", choices=("zh", "en"))
    p_inspect.add_argument("--json", action="store_true", help="Print raw JSON report instead of Markdown.")

    p_init = sub.add_parser("init", help="Ingest a half-finished paper read-only into a structured workspace.")
    p_init.add_argument("--input", required=True, type=Path, help="Path to existing draft file or project directory.")
    p_init.add_argument("--workspace", required=True, type=Path, help="Target workspace directory to initialize.")
    p_init.add_argument("--mode", default="hitl", choices=EXECUTION_MODES, help="hitl (checkpointed) or fast (one-click).")
    p_init.add_argument(
        "--gap-policy",
        default="narrow_to_existing",
        choices=GAP_POLICIES,
        help="How to handle evidence/data gaps: expand_experiment | narrow_to_existing | placeholder_draft.",
    )
    p_init.add_argument(
        "--preset",
        default="general",
        choices=("general", "journal_zh", "journal_en", "thesis_zh", "review"),
        help="Paper style preset.",
    )
    p_init.add_argument("--title", default="", help="Optional working title override.")
    p_init.add_argument("--lang", default="zh", choices=("zh", "en"))

    args = parser.parse_args()
    if args.command == "inspect":
        report = inspect_path(args.input, lang=args.lang)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(render_triage_markdown(report, lang=args.lang))
        return 0

    res = bootstrap_workspace(
        args.input,
        args.workspace,
        mode=args.mode,
        gap_policy=args.gap_policy,
        paper_preset=args.preset,
        title=args.title,
        lang=args.lang,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
