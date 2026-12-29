#!/usr/bin/env python3
"""Zero-token CLI for the AI-prompts-writing Logic X-Ray & Discourse Deviation Engine.

Examples:
  python -X utf8 scripts/xray_paper.py inspect --input draft.md
  python -X utf8 scripts/xray_paper.py inspect --input draft.docx --bib refs.bib --zoom h2 --json xray.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness import logic_xray


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect manuscript logical trajectory (y=x deviation) offline.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="Run 0-token local Logic X-Ray on a manuscript file")
    p_ins.add_argument("--input", required=True, help="Path to .md, .txt, or .docx manuscript")
    p_ins.add_argument("--bib", action="append", default=[], help="Optional .bib or .ris reference file(s) for term whitelist")
    p_ins.add_argument("--lang", choices=("zh", "en"), default="zh")
    p_ins.add_argument("--zoom", choices=("h1", "h2", "h3", "p"), default="h1")
    p_ins.add_argument("--json", dest="json_out", default="", help="Optional output path for structured JSON report")

    args = parser.parse_args(argv)
    if args.cmd == "inspect":
        report = logic_xray.inspect_path(
            Path(args.input),
            bib_paths=[Path(b) for b in args.bib],
            lang=args.lang,
        )
        if args.json_out:
            out_p = Path(args.json_out)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(logic_xray.format_markdown_report(report, zoom=args.zoom))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
