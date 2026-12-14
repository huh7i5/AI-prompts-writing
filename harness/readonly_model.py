"""Isolated, read-only Codex text transport shared by trials and local research tools."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile

EFFORT = "medium"


def metering(usage):
    if not isinstance(usage, dict) or not {"input_tokens", "output_tokens"} <= usage.keys():
        raise ValueError("incomplete_turn")
    tokens = {key: value for key, value in usage.items() if key.endswith("_tokens")}
    if any(type(value) is not int or value < 0 for value in tokens.values()):
        raise ValueError("incomplete_turn")
    return tokens


def parse_turn(stdout):
    """Keep only the final response and metering. Never archive CLI logs or private reasoning."""
    final, usage = [], None
    for line in stdout.splitlines():
        event = json.loads(line)
        item = event.get("item", {})
        kind = item.get("type")
        if kind and kind not in ("agent_message", "reasoning"):
            raise ValueError("unexpected_tool")
        if event["type"] in ("turn.failed", "error"):
            raise ValueError("provider_failure")
        if event["type"] == "item.completed" and kind == "agent_message" and item.get("phase") != "commentary":
            final.append(item.get("text"))
        if event["type"] == "turn.completed":
            usage = metering(event.get("usage"))
    if not usage or len(final) != 1 or not isinstance(final[0], str) or not final[0].strip():
        raise ValueError("incomplete_turn")
    return final[0].strip(), usage


def call_codex(prompt, model):
    executable = shutil.which("codex")
    if not executable:
        raise ValueError("cli_unavailable")
    args = [executable, "exec", "--ignore-user-config", "--ephemeral", "--sandbox", "read-only",
            "--skip-git-repo-check", "-m", model, "-c", 'web_search="disabled"',
            "-c", f'model_reasoning_effort="{EFFORT}"', "--json", "-"]
    with tempfile.TemporaryDirectory() as cwd:
        proc = subprocess.run(args, cwd=cwd, input=prompt.encode(), capture_output=True, timeout=420)
    if proc.returncode:
        logs = (proc.stderr + proc.stdout).lower()
        code = "usage_limit" if b"usage limit" in logs or b"rate_limit" in logs else "cli_failure"
        raise ValueError(code)
    return parse_turn(proc.stdout)
