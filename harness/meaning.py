"""Compare prose with supplied evidence. Export questions offline or opt into a separate model."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from harness.evidence import sentences
from harness.reading import GUARD, ask, parse, read, sha, text_field, write

LABELS = {"supports": "有依据", "contradicts": "与材料冲突", "insufficient": "证据不足", "other": "非事实陈述"}
INSTRUCTION = """逐项判断每句话与本项材料的关系。每项独立，不得借用其他项的证据。可复算数据。
先看对象、单位、分母、时间与比较方向。区分数值、差距、变化量和变化率，区分目标与实际、关联与因果、原文与解释。
supports 仅用于材料或复算能支持整句。contradicts 需要相反证据，含算式或定义明确冲突。
insufficient 用于证据缺失、推断过强或范围扩张。other 只用于标题、过渡或纯问题等无事实主张的句子。
只返回 JSON 数组，每个 id 恰好一次。每项字段为 id、relation、quote、reason。
quote 从该项 material 逐字复制一段能定位依据的连续短语，不加省略号。确无证据或 other 可填空串。
reason 用一句完整中文给出能复查的理由，必要时列出算式。不要给文风打分。
"""


def question(sentence, material, ordinal):
    if not sentence.strip() or not material.strip():
        raise ValueError("原句和材料不能为空。")
    key = sha(json.dumps([ordinal, sentence, material], ensure_ascii=False))[:16]
    return dict(id=key, sentence=sentence, material=material)


def questions(draft, material):
    items = []
    for i, (sentence, start) in enumerate(sentences(draft)):
        items.append(dict(question(sentence, material, i), line=draft.count("\n", 0, start) + 1))
    if not items:
        raise ValueError("稿件里没有可核对的正文。")
    return items


def prompt(items):
    # Send identical source material once per batch. No labels, answer keys or writer identity.
    materials = list(dict.fromkeys(q["material"] for q in items))
    data = [dict(id=q["id"], sentence=q["sentence"], material=q["material"]) for q in items]
    if len(materials) == 1:
        data = dict(material=materials[0], sentences=[dict(id=q["id"], sentence=q["sentence"]) for q in items])
    return GUARD + INSTRUCTION + json.dumps(data, ensure_ascii=False)


def validate(items, answers):
    pending = {q["id"]: q for q in items}
    if not isinstance(answers, list) or not items or len(items) != len(pending):
        raise ValueError("需要完整的判断数组和唯一原句编号。")
    rows = {}
    for a in answers:
        if not isinstance(a, dict) or set(a) != {"id", "relation", "quote", "reason"}:
            raise ValueError("逐句判断字段不完整。")
        key, rel, quote = a["id"], a["relation"], a["quote"]
        q = pending.pop(key, None) if isinstance(key, str) else None
        if not q or not isinstance(rel, str) or rel not in LABELS:
            raise ValueError("未知、重复或已失效的判断。")
        if (not isinstance(quote, str) or quote not in q["material"]
                or (rel in ("supports", "contradicts") and not quote.strip())):
            raise ValueError(f"{key} 的依据未在材料中出现。")
        rows[key] = dict(id=key, line=q.get("line"), sentence=q["sentence"], relation=rel,
                         quote=quote, reason=text_field(a, "reason"))
    if pending:
        raise ValueError("有原句未返回判断。")
    return [rows[q["id"]] for q in items]


def assess(items, model, *, invoke=ask, batch_size=10):
    rows, receipts = [], []
    for start in range(0, len(items), batch_size):
        batch = items[start:start+batch_size]
        raw, receipt = invoke(prompt(batch), model)
        rows.extend(validate(batch, parse(raw)))
        receipts.append(receipt)
    return rows, receipts


def report(draft, material, rows, receipts):
    return dict(draft_sha256=sha(draft), evidence_sha256=sha(material),
                counts={k: sum(r["relation"] == k for r in rows) for k in LABELS},
                sentences=rows, receipts=receipts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Send prose and evidence to your logged-in Codex CLI")
    mode.add_argument("--answers", type=Path, help="Import a local JSON array from an independent reader")
    parser.add_argument("--model")
    args = parser.parse_args()
    if args.out.exists() or (args.live and not args.model):
        parser.error("请选择新输出文件。在线模式需要指定 --model。")
    draft, material = read(args.draft), read(args.evidence)
    items = questions(draft, material)
    if args.live:
        rows, receipts = assess(items, args.model)
    elif args.answers:
        rows, receipts = validate(items, parse(read(args.answers))), []
    else:
        write(args.out, prompt(items))
        print(f"已导出 {len(items)} 句和材料，尚未判断。")
        return
    result = report(draft, material, rows, receipts)
    write(args.out, result)
    print("，".join(f"{LABELS[k]} {n} 句" for k, n in result["counts"].items()))
    for row in rows:
        if row["relation"] in ("contradicts", "insufficient"):
            print(f"第 {row['line']} 行 {row['sentence']}\n{row['reason']}")


if __name__ == "__main__":
    main()
