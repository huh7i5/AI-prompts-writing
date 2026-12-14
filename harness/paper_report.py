"""Offline replay and reporting for the paired paper trial. No model credentials required."""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from harness.paper_bench import (CASES, EFFORT, MODEL, ROOT, common_request, load, metering,
                                 read, save, schedule, sha, workspace, write_paper)
from harness.paper_controls import run_controls
from harness.paper_review import DIMENSIONS, review_prompt, validate
from harness.paper_score import score
from harness.tools import WorkspaceToolRuntime

LABELS = {"direct": "直接写", "harness": "工作台", "carbon": "排放", "speeches": "演说"}
USAGE = ("input_tokens", "cached_input_tokens", "output_tokens")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def prompt_file(job, index):
    name, case, arm, _ = job
    return f"{case}-{arm}.md" if index == 1 else f"{name}-{index}.md"


def replay(job, runs, prompts):
    """Recreate the original prompts and selection with a local recording as the only transport."""
    name = job[0]
    folder = runs / name
    stored = load(folder / "record.json")
    turns = iter(enumerate(stored["turns"], 1))

    def recorded(prompt, model):
        index, turn = next(turns)
        require(sha(prompt) == turn["prompt_sha256"] and model == stored["model"], name + ": prompt drift")
        path = prompts / prompt_file(job, index)
        if not path.exists():
            save(path, prompt)
        require(read(path) == prompt, name + ": different prompt across trials")
        return read(folder / f"round-{index}.md"), turn["usage"]

    with tempfile.TemporaryDirectory() as tmp:
        result = write_paper(job, Path(tmp), model=stored["model"], call=recorded)
    require(next(turns, None) is None, name + ": unused turn")
    for key in ("gates", "best_round", "rolled_back", "needs_confirmation"):
        require(result[key] == stored[key], name + ": selection drift in " + key)


def total(records):
    return {key: sum(metering(r["usage"]).get(key, 0) for r in records) for key in USAGE}


def inspect(job, runs, prompts):
    name, case, arm, trial = job
    folder = runs / name
    record, review = (load(folder / file) for file in ("record.json", "review.json"))
    for key, value in {"case": case, "arm": arm, "trial": trial, "model": MODEL, "effort": EFFORT}.items():
        require(record[key] == value, name + ": wrong " + key)
    common, brief = common_request(case)
    require(sha(common) == record["common_sha256"], name + ": assignment drift")
    turns = record["turns"]
    require("failure" not in record and 1 <= record["best_round"] <= len(turns) <= (1 if arm == "direct" else 2),
            name + ": invalid selection")
    require(len(record["gates"]) == (0 if arm == "direct" else len(turns)), name + ": missing gate")
    for i, turn in enumerate(turns, 1):
        require(turn["file"] == f"round-{i}.md" and sha(read(folder / turn["file"])) == turn["output_sha256"],
                name + ": draft changed")
        prompt = read(prompts / prompt_file(job, i))
        require(sha(prompt) == turn["prompt_sha256"] and common in prompt, name + ": input changed")
    chosen = turns[record["best_round"] - 1]
    draft = read(folder / chosen["file"])
    require(review["model"] == MODEL and review["effort"] == EFFORT
            and review["draft_sha256"] == sha(draft)
            and review["prompt_sha256"] == sha(review_prompt(case, draft)), name + ": review drift")
    judge = validate(review["review"])
    with tempfile.TemporaryDirectory() as tmp:
        workspace(Path(tmp), case)
        gate = WorkspaceToolRuntime(Path(tmp)).gate_draft_style(draft, mode="draft", source_text=brief)
    require(gate["status"] in ("PASS", "WARN", "BLOCKED"), name + ": draft gate failed")
    if record["gates"]:
        selected = record["gates"][record["best_round"] - 1]
        require(gate["status"] == selected["status"] and gate["findings"][:10] == selected["findings"],
                name + ": gate drift")
    checks = score(case, draft, load(ROOT / "cases" / case / "truth.json"))
    return dict(name=name, case=case, arm=arm, trial=trial, selected=chosen["file"], score=checks,
                gate=gate["status"], codes=[f["code"] for f in gate["findings"]],
                repairs=len(turns)-1, rolled_back=record["rolled_back"], seconds=record["seconds"],
                usage=total(turns), ratings={k: judge[k] for k in DIMENSIONS},
                error_quotes_found=[e["quote"] in draft for e in judge["errors"]],
                review_usage=total([review]), review_seconds=review["seconds"],
                record_sha256=sha(read(folder / "record.json")), review_sha256=sha(read(folder / "review.json")))


def aggregate(rows):
    def count(key):
        return sum(row["score"][key] for row in rows)

    return dict(papers=len(rows), **{k: count(k) for k in (
        "table_correct", "table_total", "references_correct", "references_total", "structure_ok",
        "table_ok", "references_ok", "placeholder_count", "boilerplate_count")},
        in_length_range=sum(2200 <= r["score"]["han_chars"] <= 3000 for r in rows),
        repairs=sum(r["repairs"] for r in rows), passes=sum(r["gate"] == "PASS" for r in rows),
        errors_flagged=sum(len(r["error_quotes_found"]) for r in rows),
        ratings={k: [r["ratings"][k] for r in rows] for k in DIMENSIONS},
        usage=total(rows), seconds=round(sum(r["seconds"] for r in rows), 2))


def build_report(runs, prompts):
    subprocess.run([sys.executable, str(ROOT / "cases/carbon/recompute.py"), "--check"], check=True)
    rows = [inspect(job, runs, prompts) for job in schedule()]
    summary = {case: {arm: aggregate([r for r in rows if r["case"] == case and r["arm"] == arm])
                      for arm in ("direct", "harness")} for case in CASES}
    reviews = dict(usage=total([{"usage": r["review_usage"]} for r in rows]),
                   seconds=round(sum(r["review_seconds"] for r in rows), 2))
    return dict(summary=summary, reviews=reviews, papers=rows, controls=run_controls())


def markdown(report):
    lines = ["# 逐篇核对记录", "", "[读结果和局限](README.md) · [判据](protocol.md) · [完整计数](results.json)",
             "", "每行对应一篇入选稿。主表按指定数值或语料组计，引用按正文出现且书目标题匹配的出处计。"
             "四项评审依次为引用支持、论证、研究贡献、行文，每项 0 至 2 分。点击分项看评语。"
             "表中耗时为单篇写作用时，含检查与返修。", "",
             "| 题目 | 写法 | 轮次 | 主表 | 引用 | 正文汉字 | 初稿检查 | 四项评审 | 写作用量与时间 |",
             "| --- | --- | ---: | ---: | ---: | ---: | --- | --- | ---: |"]
    notes = []
    for row in sorted(report["papers"], key=lambda r: (r["case"], r["trial"], r["arm"])):
        s, path = row["score"], "runs/" + row["name"]
        grades = " / ".join(str(row["ratings"][k]) for k in DIMENSIONS)
        lines.append(f'| [{LABELS[row["case"]]}]({path}/{row["selected"]}) | {LABELS[row["arm"]]} | '
                     f'{row["trial"]} | {s["table_correct"]}/{s["table_total"]} | '
                     f'{s["references_correct"]}/{s["references_total"]} | {s["han_chars"]} | {row["gate"]} | '
                     f'[{grades}]({path}/review.json) | [{row["seconds"]:.2f} 秒]({path}/record.json) |')
        title = f'{LABELS[row["case"]]} · {LABELS[row["arm"]]} · 第 {row["trial"]} 次'
        issues = list(s["issues"])
        if not 2200 <= s["han_chars"] <= 3000:
            issues.append(f'正文 {s["han_chars"]} 字，未落在 2200 至 3000 字的目标范围内')
        for problem in issues:
            notes.append(f'- [{title}]({path}/{row["selected"]})　{problem}')
        for found in row["error_quotes_found"]:
            locate = "已定位原句" if found else "未精确匹配原句"
            notes.append(f'- [{title}]({path}/review.json)　模型评审指出一处疑点，{locate}，需对照原稿确认。')
    lines.extend(["", "## 需要回看的位置", "", *(notes or ["未标出问题。"]), ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=ROOT / "runs")
    parser.add_argument("--capture", type=Path, help="Reconstruct inputs and write a new offline report here")
    parser.add_argument("--check", action="store_true", help="Verify the published results, the default")
    args = parser.parse_args()
    if args.capture and args.check:
        parser.error("Choose --check or --capture")
    output = args.capture or ROOT
    if args.capture:
        for job in schedule():
            replay(job, args.runs, output / "prompts")
    report = build_report(args.runs, output / "prompts")
    for filename, value in (("results.json", report), ("papers.md", markdown(report))):
        if args.capture:
            save(output / filename, value)
        else:
            expected = value.strip() if isinstance(value, str) else value
            actual = (read if isinstance(value, str) else load)(output / filename)
            require(actual == expected, filename + ": report drift")
    print("OK: 12 papers, 12 separate reviews, 6 controls")


if __name__ == "__main__":
    main()
