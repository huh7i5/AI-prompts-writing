"""A fresh second reader. Only the manuscript and reference material enter the review request."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from harness.reading import GUARD, ask, parse, read, sha, text_field, write

KINDS = {"contradiction": "材料冲突", "unsupported": "证据不足", "interpretation": "解释需斟酌"}
RULES = """独立审读一篇匿名稿。先复算关键比较，再审读表外解释、例外、引文归属、分母和推断范围。
特别注意作者对量的定义是否与后文的问题一致，是否把政策目标当作已实现的结果，或在转述中自行扩大人群。
尽量推翻你自己的第一印象。没有依据时不判错。不要猜作者、不要给总分、不要做笼统语言润色。
只返回 JSON 对象，字段如下。
findings 为数组，保留最值得处理的 0 到 6 项。同一处问题合并。没有可定位的问题就返回空数组。
每项只含 quote、evidence、kind、reason、revision。
quote 逐字复制稿中只出现一次的连续原文，至少 5 个字符。evidence 逐字复制材料中一段短而连续的原文。
保留数字、符号、空格和标点。两处都不要拼接或用省略号代替原文。公式可直接摘取。
kind 选 contradiction（直接冲突或可复算的错误）、unsupported（缺证据，找不到对应原文时 evidence 可为空串）、
interpretation（有其他合理读法）。reason 用一句话给出可核对的理由或算式。revision 给出可直接采用的修改建议。
challenge 是一句有实质内容的不同解释或最值得补证的问题。strength 是一句应保留的具体发现。
"""


def review_prompt(draft, material):
    if not draft.strip() or not material.strip():
        raise ValueError("稿件和材料不能为空。")
    return GUARD + RULES + json.dumps(dict(material=material, manuscript=draft), ensure_ascii=False)


def validate(draft, material, answers):
    if not isinstance(answers, dict) or set(answers) != {"findings", "challenge", "strength"}:
        raise ValueError("审稿结果必须包括 findings、challenge、strength。")
    items = answers["findings"]
    if not isinstance(items, list) or len(items) > 6:
        raise ValueError("请保留至多六条可定位的问题。")
    seen, findings = set(), []
    for item in items:
        if not isinstance(item, dict) or set(item) != {"quote", "evidence", "kind", "reason", "revision"}:
            raise ValueError("条目字段不符。")
        quote, evidence = item["quote"], item["evidence"]
        kind = text_field(item, "kind")
        if (not isinstance(quote, str) or len(quote.strip()) < 5 or quote in seen
                or draft.find(quote) < 0 or draft.find(quote) != draft.rfind(quote)):
            raise ValueError("原句必须逐字出现在稿件中且能唯一定位。")
        if (kind not in KINDS or not isinstance(evidence, str) or evidence not in material
                or (not evidence.strip() and (kind != "unsupported" or evidence))):
            raise ValueError("问题类别不符，或证据不是材料中的连续原文。")
        seen.add(quote)
        findings.append(dict(quote=quote, evidence=evidence, kind=kind,
                             reason=text_field(item, "reason"), revision=text_field(item, "revision"),
                             line=draft.count("\n", 0, draft.index(quote)) + 1))
    return dict(findings=findings, challenge=text_field(answers, "challenge"), strength=text_field(answers, "strength"))


def distinct(author, reviewer):
    if (not all(isinstance(x, str) and x.strip() for x in (author, reviewer))
            or author.strip().casefold() == reviewer.strip().casefold()):
        raise ValueError("请指定不同的写作和审稿模型。")


def review(draft, material, author_model, reviewer_model, *, invoke=ask):
    distinct(author_model, reviewer_model)
    raw, receipt = invoke(review_prompt(draft, material), reviewer_model.strip())
    result = validate(draft, material, parse(raw))
    return dict(author_model=author_model.strip(), reviewer_model=reviewer_model.strip(),
                draft_sha256=sha(draft), evidence_sha256=sha(material), receipt=receipt, review=result)


def summary(result):
    report = result["review"]
    lines = ["# 独立审稿意见", "", "## 需要核对的地方", ""]
    for f in report["findings"]:
        lines.extend([f'### 第 {f["line"]} 行 · {KINDS[f["kind"]]}', "",
                      "> " + f["quote"].replace("\n", "\n> "), "",
                      "材料摘录　" + (f["evidence"] or "未提供直接证据"), "",
                      f["reason"], "", "建议　" + f["revision"], ""])
    if not report["findings"]:
        lines.extend(["本轮未指出能定位的具体问题，仍需作者核对。", ""])
    lines.extend(["## 另一种读法或待补证的问题", "", report["challenge"], "",
                  "## 建议保留", "", report["strength"]])
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--draft", required=True, type=Path)
    p.add_argument("--evidence", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path, help="New directory")
    p.add_argument("--author-model", required=True)
    p.add_argument("--reviewer-model", required=True)
    p.add_argument("--live", action="store_true", help="Send manuscript and evidence to Codex CLI")
    p.add_argument("--answers", type=Path, help="Local JSON response to an exported request")
    p.add_argument("--request", type=Path, help="Original request.txt, required when importing a response")
    a = p.parse_args()
    if (a.live and a.answers) or bool(a.request) != bool(a.answers):
        p.error("在线审稿使用 --live。导入时请同时指定 --request 和 --answers。")
    distinct(a.author_model, a.reviewer_model)
    draft, material = read(a.draft), read(a.evidence)
    request = review_prompt(draft, material)
    if a.request and read(a.request) != request:
        p.error("审稿请求与当前稿件或材料不一致。请重新导出。")
    a.out.mkdir(parents=True, exist_ok=False)
    write(a.out / "request.txt", request)
    if not a.live and not a.answers:
        print("已导出审稿请求，请交给独立读者。")
        return

    def invoke(prompt, model):
        if a.answers:
            raw = read(a.answers)
            receipt = dict(transport="import", prompt_sha256=sha(prompt), response_sha256=sha(raw))
        else:
            raw, receipt = ask(prompt, model)
        write(a.out / "response.json", raw)
        write(a.out / "receipt.json", receipt)
        return raw, receipt

    result = review(draft, material, a.author_model, a.reviewer_model, invoke=invoke)
    write(a.out / "review.json", result)
    write(a.out / "review.md", summary(result))
    print(f'收到 {len(result["review"]["findings"])} 条可定位意见。')


if __name__ == "__main__":
    main()
