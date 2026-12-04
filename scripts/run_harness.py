#!/usr/bin/env python3
"""Launch the zero-dependency local BYOK Academic Writing Harness.

Usage:
  python scripts/run_harness.py
  python scripts/run_harness.py --workspace ./my_paper --preset thesis_zh --port 8765
"""

from __future__ import annotations

import argparse
import os
import sys
import webbrowser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from harness import __version__
from harness.config import PROVIDER_PRESETS, load_dotenv_safe
from harness.server import HarnessHTTPServer
from harness.tools import WorkspaceToolRuntime

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    parser = argparse.ArgumentParser(description="Start the AI-prompts-writing BYOK local academic writing harness.")
    parser.add_argument("--workspace", default="./paper_workspace", help="Local paper workspace directory.")
    parser.add_argument("--preset", default="", help="Optional preset to auto-initialize if workspace does not exist (general|journal_en|journal_zh|thesis_zh|review).")
    parser.add_argument("--port", type=int, default=8765, help="Localhost port on 127.0.0.1 (default: 8765).")
    parser.add_argument("--max-auto-fix", type=int, default=2, help="Max bounded auto-fix rounds when a quality gate blocks (default: 2).")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open the browser.")
    args = parser.parse_args()

    load_dotenv_safe(REPO_ROOT / ".env")
    ws = Path(args.workspace).expanduser().resolve()
    if args.preset and not (ws / "00_project_spec.json").exists():
        WorkspaceToolRuntime(ws).init_workspace(preset=args.preset)

    server = HarnessHTTPServer(
        ("127.0.0.1", args.port),
        workspace=ws,
        max_auto_fix_rounds=args.max_auto_fix,
    )
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/builder/"

    detected = [pid for pid, meta in PROVIDER_PRESETS.items() if meta.get("env_key") and os.environ.get(str(meta["env_key"]))]
    print("=" * 64)
    print(f" AI-prompts-writing BYOK Harness v{__version__}")
    print(f" Workbench URL : {url}")
    print(f" Workspace     : {ws}")
    print(f" Env Keys Found: {', '.join(detected) if detected else 'None (enter API key in Workbench UI)'}")
    print(" Security      : Bound to 127.0.0.1 only + per-session CSRF token")
    print(" Press Ctrl+C to stop.")
    print("=" * 64)

    if not args.no_browser:
        webbrowser.open(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping BYOK Harness...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
