"""Exercise real chapter checkpoints against the published Bikeshare paper, offline."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from harness.chapters import ChapterFlow
from harness.evidence import fingerprint
from scripts.build_evidence_example import STUDY, prepare

REPORT = ROOT / "docs/validation/chapters/results.json"
PREVIEW = ROOT / "docs/builder/examples/chapters.json"
PAPER = "04_drafts/paper.md"
HOURLY = "02_evidence/hour-results.json"
POINTER = "/six_hour_days/periods/both_windows/registered/working_minus_nonworking"
AFFECTED = {"abstract", "results", "discussion", "conclusion"}
ABRUPT_EXIT = 73
OFFLINE = {"provider": "ollama", "model": "offline-replay", "api_key": "fixture-only"}
# Pick actual lines from the study, including the implications outside the two
# chapters that quote the numeric result directly.
MARKERS = ("早晚六个小时均有记录", "本文关注同一套", "小时分解选择",
           "两段合计多租", "早晚窗口内，工作日比非工作日", "六个钟点齐全的 725 天",
           "原始日表、压缩的原始小时表", "LDA Consulting. 2012.")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def _stop_mid_stream(*args, **kwargs):
    yield {"type": "content", "delta": "Unfinished partial response"}
    # Simulate losing the writer itself, without normal context manager cleanup.
    os._exit(ABRUPT_EXIT)


def _interrupt(folder):
    """Only called in a disposable child process."""
    flow = ChapterFlow(folder)
    state = flow.status()
    for chapter in state["chapters"][:2]:
        state = flow.step("check", version=state["version"], chapter_id=chapter["id"])
    print(json.dumps([row.get("run_id") for row in state["chapters"][:2]]), flush=True)
    with patch("harness.orchestrator.OpenAICompatClient.stream_chat", _stop_mid_stream):
        flow.step("write", version=state["version"], chapter_id=state["chapters"][2]["id"], provider_config=OFFLINE)


def preview(state):
    snapshot = {key: state[key] for key in ("mode", "path", "can_export", "export_path")}
    snapshot.update(version="", chapters=[])
    fields = ("id", "title", "kind", "status", "changed", "missing", "claims", "dependencies", "notes",
              "drafted", "check")
    require(len(state["chapters"]) == len(MARKERS), "The paper no longer has the expected eight sections")
    for chapter, marker in zip(state["chapters"], MARKERS):
        line, = [line for line in chapter["text"].splitlines() if marker in line]
        sentence = next(fragment for fragment in re.split("(?<=。)", line) if marker in fragment)
        card = {key: chapter[key] for key in fields}
        card.update(run_id="", text=sentence)
        snapshot["chapters"].append(card)
    return snapshot


def _resume(folder):
    child = subprocess.run(
        [sys.executable, "-X", "utf8", "-c",
         "from scripts.check_chapter_flow import _interrupt, Path, sys; _interrupt(Path(sys.argv[1]))", str(folder)],
        capture_output=True, cwd=ROOT, timeout=60, encoding="utf-8",
    )
    require(child.returncode == ABRUPT_EXIT, "Failed to interrupt the third chapter\n" + child.stderr)
    completed = json.loads(child.stdout.splitlines()[-1])
    flow = ChapterFlow(folder)
    paused = flow.status()
    rows = paused["chapters"]
    require(all(completed) and completed == [row["run_id"] for row in rows[:2]], "Lost previous chapter runs")
    require([row["status"] for row in rows] == ["ready"] * 2 + ["todo"] * 6, "Unexpected paused state")
    require("Unfinished partial response" not in rows[2]["text"], "A partial answer became a draft")
    state = paused
    for item in rows[2:]:
        state = flow.step("check", version=state["version"], chapter_id=item["id"])
    require(completed == [row["run_id"] for row in state["chapters"][:2]], "Repeated earlier checks")
    require(state["can_export"] and all(row["status"] == "ready" for row in state["chapters"]),
            "Initial checks did not pass: " + repr([(r["title"], r["notes"]) for r in state["chapters"]]))
    return flow, paused, state


def _export(folder, flow, state):
    first = flow.step("export", version=state["version"])
    target = folder / first["export_path"]
    require(target.is_file() and target.resolve().is_relative_to((folder / "06_submission").resolve()),
            "Expected a workspace-local Markdown export")
    original = fingerprint(target)
    original_time = target.stat().st_mtime_ns
    second = flow.step("export", version=first["version"])
    require(second["export_path"] == first["export_path"] and fingerprint(target) == original
            and target.stat().st_mtime_ns == original_time, "Repeated export regenerated the paper")
    # Check actual table contents against raw daily and hourly rows independently.
    subprocess.run([sys.executable, "-X", "utf8", str(STUDY / "check_paper.py"), "--paper", str(target)],
                   check=True, stdout=subprocess.PIPE, timeout=30)
    merged = target.read_text(encoding="utf-8")
    source = (folder / PAPER).read_text(encoding="utf-8")
    require(re.findall(r"^#+ .+$", merged, re.M) == re.findall(r"^#+ .+$", source, re.M),
            "A section was lost, repeated or reordered")
    assets = re.findall(r"!\[[^\]]+\]\(([^)]+)\)", merged)
    require(len(assets) == 2 and all((target.parent / name).is_file() for name in assets),
            "Both figures must open relative to the exported paper")
    return target, original


def _change_one_field(folder):
    path = folder / HOURLY
    original = path.read_bytes()
    results = json.loads(original)
    field = results["six_hour_days"]["periods"]["both_windows"]["registered"]
    before = field["working_minus_nonworking"]
    require(round(before, 1) == 1232.3, "Check the public study before changing its test copy")
    # Flip exactly this sign and keep JSON formatting and every other byte unchanged.
    marker = str(before).encode()
    require(original.count(marker) == 1, "Ambiguous numeric field")
    path.write_bytes(original.replace(marker, b"-" + marker))
    field["working_minus_nonworking"] = -before
    require(json.loads(path.read_bytes()) == results, "An unrelated field changed")
    return before


def _recheck(flow, prior):
    changed = flow.status()
    affected = [row for row in changed["chapters"] if row["status"] == "stale"]
    require(len(affected) == 4 and {row["kind"] for row in affected} == AFFECTED,
            "Unexpected chapter impact: " + repr([(r["title"], r["status"]) for r in changed["chapters"]]))
    require(all("C04" in row["claims"] and row["changed"] for row in affected), "Missing reason or claim")
    require(not changed["can_export"], "Stale chapters must prevent export")
    try:
        flow.step("export", version=changed["version"])
    except ValueError:
        pass
    else:
        raise AssertionError("Export accepted unreviewed changes")
    checked = flow.step("recheck", version=changed["version"])
    require(not checked["can_export"], "Rechecking cannot approve a conflicting result")
    entries = []
    before = {row["id"]: row for row in prior["chapters"]}
    for row in checked["chapters"]:
        expected = row["kind"] in AFFECTED
        previous = before[row["id"]]
        reran = previous["run_id"] != row["run_id"]
        require(expected == reran and row["run_id"], "Incorrect run reuse for " + row["title"])
        require(row["status"] in (("blocked", "review") if expected else ("ready",)),
                "Incorrect review status for " + row["title"])
        entries.append(dict(title=row["title"], claims=row["claims"], rechecked=reran,
                            status=row["status"], check=row["check"]))
    return changed, entries


def exercise():
    with tempfile.TemporaryDirectory(prefix="chapter-acceptance-") as tmp:
        folder = Path(tmp).resolve()
        prepare(folder, "offline-fixture")
        source = fingerprint(STUDY / "paper.md")
        flow, paused, finished = _resume(folder)
        export, exported = _export(folder, flow, finished)
        original = _change_one_field(folder)
        changed, rows = _recheck(flow, finished)
        require(fingerprint(folder / PAPER) == source, "The author's draft was altered")
        require(fingerprint(export) == exported, "An invalid correction replaced the last good export")
        result = dict(paper_sha256=source, model_api_calls=0, interrupted_on=paused["chapters"][2]["title"],
                      resumed_checks=len(rows) - 2, preserved_checks=2, export_sha256=exported,
                      export_requests_before_change=2, verified_figures=2, verified_table_rows=13,
                      changed_field=HOURLY + "#" + POINTER, original=original, test_value=-original,
                      export_blocked_after_change=True, chapters=rows)
        sample = {"paused": preview(paused), "finished": preview(finished), "changed": preview(changed)}
        require(str(folder) not in repr(sample) and folder.name not in repr(sample), "Private path in public preview")
        return result, sample


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare the report and preview with the checked-in files")
    parser.add_argument("--record", action="store_true", help="Update the report in docs/validation/chapters")
    parser.add_argument("--preview", type=Path, help="Write three read-only workbench snapshots")
    args = parser.parse_args()
    if args.check and (args.record or args.preview):
        parser.error("--check does not write files")
    result, sample = exercise()
    if args.check:
        for path, record in ((REPORT, result), (PREVIEW, sample)):
            require(json.loads(path.read_bytes()) == record, "Inspect changed results for " + path.name)
    for path, record in ((REPORT if args.record else None, result), (args.preview, sample)):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode())
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
