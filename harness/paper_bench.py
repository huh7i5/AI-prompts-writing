"""Two matched paper tasks. Explicit live commands use Codex. Checking stored outputs is offline."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from harness.config import ProviderConfig, REPO_ROOT
from harness.orchestrator import WritingHarnessOrchestrator
from harness.providers import ProviderError

ROOT = REPO_ROOT / "docs/validation/paper-bench"
MODEL = "gpt-6.3-astra"
EFFORT = "medium"
CASES = ("carbon", "speeches")
PREFIX = ("这是一次只读的学术写作任务。仅使用本消息提供的材料，不读文件、不调用工具、不联网。"
          "只返回所要求的最终内容。\n\n")


def load(path):
    return json.loads(path.read_bytes())


def read(path):
    return path.read_text(encoding="utf-8").strip()


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    with path.open("xb") as stream:
        stream.write((value.rstrip() + "\n").encode())


def schedule():
    for trial in range(1, 4):
        for index, case in enumerate(CASES):
            arms = ["direct", "harness"]
            if (trial + index) % 2 == 0:
                arms.reverse()
            for arm in arms:
                yield f"{case}-{trial}-{arm}", case, arm, trial


def common_request(case):
    brief = read(ROOT / "cases" / case / "brief.md")
    return read(ROOT / "assignment.md") + "\n\n" + brief, brief


def stage_request(case):
    common, brief = common_request(case)
    builder = read(REPO_ROOT / "docs/builder/index.html")
    data, _ = json.JSONDecoder().raw_decode(builder.split("const PROMPT_DATA = ", 1)[1])
    return data["zh"]["extra"] + "\n\n" + common, brief


def workspace(folder, case):
    # No expected table or judge notes enter the writer's workspace.
    _, brief = common_request(case)
    refs = re.findall(r"(?m)^- \[@([\w.-]+)\]\s+(.+)$", brief)
    if not refs:
        raise ValueError("The brief has no source list.")
    save(folder / "01_literature/02_literature_ledger.json", {"entries": [
        {"ref_id": key, "title": title, "verification_status": "PRIMARY_SOURCE_VERIFIED"}
        for key, title in refs]})


def compose(messages):
    return PREFIX + "\n\n".join(
        ("【项目写作规则】\n" if item["role"] == "system" else "") + item["content"]
        for item in messages)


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


class Writer:
    def __init__(self, folder, call):
        self.folder, self.call, self.turns = folder, call, []

    def stream_chat(self, messages, *, model, abort_event=None):
        prompt = compose(messages)
        start = time.monotonic()
        try:
            text, usage = self.call(prompt, model)
            usage = metering(usage)
            if not isinstance(text, str) or not text.strip():
                raise ValueError("incomplete_turn")
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            code = str(exc) if str(exc) in ("usage_limit", "unexpected_tool", "cli_failure", "cli_unavailable",
                                            "provider_failure", "incomplete_turn") else type(exc).__name__
            raise ProviderError(code) from exc
        elapsed = round(time.monotonic() - start, 2)
        filename = f"round-{len(self.turns)+1}.md"
        save(self.folder / filename, text)
        self.turns.append(dict(file=filename, prompt_sha256=sha(prompt), output_sha256=sha(text),
                               usage=usage, seconds=elapsed))
        yield {"type": "content", "delta": text}
        yield {"type": "usage", "prompt_tokens": usage["input_tokens"], "completion_tokens": usage["output_tokens"]}


def write_paper(job, out, model=MODEL, call=call_codex):
    name, case, arm, trial = job
    folder = out / name
    folder.mkdir(parents=True, exist_ok=False)
    common, _ = common_request(case)
    client = Writer(folder, call)
    record = dict(case=case, arm=arm, trial=trial, model=model, effort=EFFORT,
                  started=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  common_sha256=sha(common), turns=client.turns, gates=[], needs_confirmation=False)
    start = time.monotonic()
    try:
        if arm == "direct":
            list(client.stream_chat([dict(role="user", content=common)], model=model))
            record.update(best_round=1, rolled_back=False)
        else:
            prompt, brief = stage_request(case)
            with tempfile.TemporaryDirectory() as tmp:
                workspace(Path(tmp), case)
                orch = WritingHarnessOrchestrator(Path(tmp), max_auto_fix_rounds=1, client_factory=lambda _: client)
                config = ProviderConfig(provider="codex", model=model, tool_model=model)
                for event in orch.run_stream(provider_cfg=config, assembled_prompt=prompt,
                                             source_text=brief, task_id="5.1", enable_gates=True):
                    data = event["data"]
                    if event["event"] == "error":
                        raise ProviderError(data["message"] if data["error_type"] == "provider_error"
                                            else data["error_type"])
                    if event["event"] == "gate_report":
                        record["gates"].append(data)
                    if event["event"] == "needs_confirmation":
                        record["needs_confirmation"] = True
                    if event["event"] == "done":
                        record.update(best_round=data["best_round"], rolled_back=data["rolled_back"])
                        if sha(data["final_text"]) != client.turns[data["best_round"]-1]["output_sha256"]:
                            raise ValueError("Unexpected selected draft")
        if "best_round" not in record:
            raise ValueError("Missing result")
    except ProviderError as exc:
        record["failure"] = str(exc)
    finally:
        record["seconds"] = round(time.monotonic() - start, 2)
        save(folder / "record.json", record)
    print(name, record.get("failure", "complete"), len(client.turns), record["seconds"], flush=True)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New directory for the live run")
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--live", action="store_true", help="Uses your signed-in Codex quota")
    args = parser.parse_args()
    if not args.live:
        parser.error("Use --live only to generate new papers. Use harness.paper_report for offline checks.")
    args.out.mkdir(parents=True, exist_ok=False)
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for i in range(0, 12, args.jobs):
            batch = list(schedule())[i:i+args.jobs]
            results = list(pool.map(lambda job: write_paper(job, args.out, args.model), batch))
            if any(r.get("failure") for r in results):
                raise SystemExit("A call failed. Partial results retained. No automatic quality retries.")


if __name__ == "__main__":
    main()
