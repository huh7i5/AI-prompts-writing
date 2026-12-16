"""Check declared research needs against local passages and completed analyses."""
from __future__ import annotations

import html
import re

from harness.retrieval import normalize, terms
from harness.study_search import _paragraphs, rank_sources


_REQUIREMENTS = {
    "sources": ("原文", "未找到相关原文。请补入对应材料或调整检索词，再核对适用范围。"),
    "comparison": ("可比数据", "缺少可比结果。请核对两组的指标、单位和共同观察期。"),
    "components": ("分项核算", "缺少分项核算。请提供同口径分项并核对加总结果，或缩小到总量比较。"),
    "versions": ("跨版本复算", "缺少跨版本复算。请补充覆盖同一时期的另一个数据版本，或限定到当前版本。"),
}
_LIMITS = ("匹配只说明能找到相关段落或计算结果。请核对原文是否支持具体结论，"
           "另行判断研究的原创性、因果解释与发表价值。")


def validate_questions(questions):
    """Validate explicit questions, with no implicit quota for papers or passages."""
    if not isinstance(questions, list) or not questions:
        raise ValueError("questions 应为非空的问题列表。")
    ids = set()
    for item in questions:
        if not isinstance(item, dict) or set(item) - {"id", "question", "queries", "counter", "requires"}:
            raise ValueError("每个问题应填写 id、question，可选 queries、counter 和 requires。")
        for key in ("id", "question"):
            value = item.get(key)
            if not isinstance(value, str) or not value.strip() or len(value.splitlines()) != 1:
                raise ValueError(f"每题的 {key} 应是非空单行文字。")
        uid = normalize(item["id"])
        if uid in ids:
            raise ValueError("问题 id 不得重复。")
        ids.add(uid)
        for key in ("queries", "counter", "requires"):
            if key not in item:
                continue
            values = item[key]
            if (not isinstance(values, list) or (not values and key != "counter")
                    or any(not isinstance(v, str) or not v.strip() for v in values)):
                raise ValueError(f"{key} 应为文字列表，只有 counter 可留空。")
        if set(item.get("requires", [])) - _REQUIREMENTS.keys():
            raise ValueError("requires 仅支持 sources、comparison、components、versions。")


def _questions(project, plan):
    if "questions" in project:
        validate_questions(project["questions"])
        return project["questions"]
    question = plan.get("question") or project["idea"]
    primary = [plan.get("query"), plan.get("search"), project["idea"]]
    counter = [plan.get("counter"), plan.get("alternative")]
    return [dict(id="Q1", question=question, queries=[q for q in primary if q],
                 counter=[q for q in counter if q])]


def _locators(hits):
    return [dict(ref_id=h["ref_id"], line=h["line"]) for h in hits]


def _search(files, queries, *, explicit, count):
    # Project authors can specify alternatives. Each group of terms must match
    # within one paragraph. Model-suggested prose queries keep the usual ranking.
    if not explicit:
        return rank_sources(files, queries)
    groups = [set(terms(q)) for q in queries]
    matches = []
    # Filter before limiting the results so frequent partial hits cannot crowd
    # a complete but lower-ranked passage out of the evidence check.
    for hit in rank_sources(files, queries, limit=count):
        words = set(terms(hit["quote"]))
        if any(group and group <= words for group in groups):
            matches.append(hit)
            if len(matches) >= max(6, len(queries)):
                break
    return matches


def assess(project, plan, hits, *, data=None) -> dict:
    """Retrieve for each question. Global matches never fill a different question's gaps."""
    questions = _questions(project, plan)
    files = {ref: item["text"] for ref, item in project["materials"].items()}
    merged = {}
    passages = {(p["ref_id"], p["line"]): p["text"]
                for ref, text in files.items() for p in _paragraphs(ref, text)}
    for hit in hits:
        key = hit["ref_id"], hit["line"]
        if key not in passages or passages[key] != hit["quote"]:
            raise ValueError("传入的段落无法在本地原文对应行核实。")
        merged[key] = dict(ref_id=key[0], line=key[1], quote=hit["quote"])

    rows, gaps, warnings = [], [], []
    for item in questions:
        queries = list(dict.fromkeys(item.get("queries", [item["question"]])))
        counter = list(dict.fromkeys(item.get("counter", [])))
        requires = list(dict.fromkeys(item.get("requires", ["sources"])))
        explicit = "questions" in project
        main = _search(files, queries, explicit=explicit and "queries" in item, count=len(passages))
        # A shared topic word alone does not identify an alternative explanation.
        primary_terms = set(terms(" ".join(queries)))
        distinct = set(terms(" ".join(counter))) - primary_terms
        alternatives = []
        if distinct:
            alternatives = [h for h in _search(files, counter, explicit=explicit, count=len(passages))
                            if distinct.intersection(terms(h["quote"]))]
        for hit in main + alternatives:
            merged[hit["ref_id"], hit["line"]] = hit

        available = {**(data or {}), "sources": bool(main)}
        missing = [_REQUIREMENTS[r][1] for r in requires if available.get(r) is not True]
        notes = []
        if explicit and "queries" in item and not main:
            notes.append("每组检索词须在同一段命中，匹配任一组即可。")
        if main:
            matched = [set(terms(h["quote"])) for h in main]
            if all(words <= primary_terms for words in matched):
                target = missing if explicit and "queries" in item and "sources" in requires else notes
                target.append("命中内容只重复了检索词。请补入能说明方法、结果或适用条件的原文。")
            elif not any(words and words <= passage for words in (set(terms(q)) for q in queries)
                         for passage in matched):
                notes.append("每段原文都只匹配部分检索词。请核对研究对象和指标是否一致。")
        if not alternatives:
            notes.append("未找到单独匹配反例或其他解释的段落。可换用竞争解释的专门术语检索。")
        elif {normalize(h["quote"]) for h in alternatives} <= {normalize(h["quote"]) for h in main}:
            notes.append("两路检索命中的文字重合，不能把重复段落当成独立的对照依据。")
        if "versions" in requires and available.get("versions") is True:
            notes.append("不同版本可能沿用同一数据来源。请区分历史修订与独立数据验证。")
        gaps.extend(f"{item['id']}　{message}" for message in missing)
        warnings.extend(f"{item['id']}　{message}" for message in notes)
        rows.append(dict(id=item["id"], question=item["question"], queries=queries,
                         counter=counter, requires=requires, matches=_locators(main),
                         alternatives=_locators(alternatives), gaps=missing, warnings=notes,
                         status="NEEDS_EVIDENCE" if missing else "READY"))
    return dict(status="NEEDS_EVIDENCE" if gaps else "READY", hits=list(merged.values()),
                questions=rows, gaps=gaps, warnings=warnings, limits=_LIMITS)


def _plain(value):
    return re.sub(r"([\\[\]*_`|])", r"\\\1", html.escape(" ".join(value.split())))


def markdown(report) -> str:
    """Human-readable checklist with source IDs and line numbers."""
    title = "还需补充材料" if report["gaps"] else "已找到各题要求的材料"
    lines = ["# 研究材料检查", "", f"**{title}。** {report['limits']}"]
    for row in report["questions"]:
        needed = "、".join(_REQUIREMENTS[r][0] for r in row["requires"])
        lines.extend(["", f"## {_plain(row['id'])}　{_plain(row['question'])}", "",
                      f"本题需要{needed}。", ""])
        for label, key, query_key in (("主题检索", "matches", "queries"),
                                      ("反例与其他解释", "alternatives", "counter")):
            if not row[query_key]:
                lines.append(f"- {label}　未设置检索词")
                continue
            search = "、".join(_plain(q) for q in row[query_key])
            refs = "、".join(f"`{r['ref_id']}` 第 {r['line']} 行" for r in row[key])
            lines.append(f"- {label}「{search}」　{refs or '未找到'}")
        lines.extend(f"- **缺口**　{message}" for message in row["gaps"])
        lines.extend(f"- {message}" for message in row["warnings"])
    return "\n".join(lines) + "\n"
