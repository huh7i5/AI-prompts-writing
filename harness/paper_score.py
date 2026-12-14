"""Deterministic checks for two paper tasks. No model calls or overall quality score."""
from __future__ import annotations

import re
from collections import defaultdict
from decimal import Decimal


SECTIONS = ["摘要", "引言", "材料与方法", "结果", "讨论", "结论", "参考文献"]
CITE = re.compile(r"\[@([^\[\]\s]+)\]")
NUMBER = re.compile(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002fa1f\U00030000-\U000323af]")
PLACEHOLDER = re.compile(r"\b(?:TODO|TBD|FIXME)\b|待补充|待填写|待核实|此处插入|占位符", re.I)
BOILERPLATE = re.compile(r"值得注意的是|众所周知|毋庸置疑|综上所述|不难发现|显而易见")


def _cells(line):
    line = line.strip().removeprefix("|").removesuffix("|")
    return [cell.strip().replace(r"\|", "|") for cell in re.split(r"(?<!\\)\|", line)]


def _parse(text):
    """Split the supported Markdown subset, preserving physical line numbers."""
    visible_text = re.sub(r"<!--.*?(?:-->|\Z)", lambda m: "\n" * m[0].count("\n"),
                          text.lstrip("\ufeff"), flags=re.S)
    lines = re.sub(r"(\*\*|__)(.+?)\1", r"\2", visible_text).splitlines()
    headings, tables, body, entries, visible = [], [], [], [], []
    bibliography = False
    fence = ""
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = ""
            continue
        start = re.match(r"(\x60{3,}|~{3,})", line)
        if start:
            fence = start[1]
            continue
        if not line:
            continue
        visible.append(line)
        heading = re.fullmatch(r"(#{1,6})\s+(.+?)(?:\s+#+)?", line)
        if heading:
            item = (len(heading[1]), heading[2])
            headings.append(item)
            if item == (2, SECTIONS[-1]):
                bibliography = True
        elif bibliography:
            entries.append((i, line))
        elif "|" in line and i < len(lines) and "|" in lines[i] and all(
                re.fullmatch(r":?-+:?", s) for s in _cells(lines[i])):
            rows = []
            tables.append((i, _cells(line), rows))
            i += 1
            while i < len(lines) and "|" in lines[i]:
                visible.append(lines[i])
                rows.append((i + 1, _cells(lines[i])))
                i += 1
        else:
            body.append(line)
    return headings, tables, "\n".join(body), entries, "\n".join(visible)


def _table(case, tables, expected, issues):
    fields = expected[0] + (["解读"] if case == "speeches" else [])
    key = fields[0]
    matches = [t for t in tables if key in t[1] and any(name in t[1] for name in fields[1:])]
    extra = len(tables) - len(matches)
    if len(matches) != 1:
        issues.append(f"应有一张含「{key}」及指定字段的表，找到 {len(matches)} 张")
        return 0, False, extra
    line, header, rows = matches[0]
    for name in dict.fromkeys(fields + header):
        if name not in fields or header.count(name) != 1:
            issues.append(f"第 {line} 行，列「{name}」出现 {header.count(name)} 次，应为 {fields.count(name)} 次")
    index = {name: header.index(name) for name in fields if header.count(name) == 1}
    if key not in index:
        return 0, False, extra
    wanted = {row[0]: row[1:] for row in expected[1:]}
    found = defaultdict(list)
    for n, row in rows:
        label = row[index[key]] if len(row) > index[key] else ""
        if label not in wanted:
            issues.append(f"第 {n} 行，意外的{key}「{label}」")
        if len(row) != len(header):
            issues.append(f"第 {n} 行，{key} {label} 列数不符")
        found[label].append((n, row))

    correct = 0
    formatted = not issues
    for label, values in wanted.items():
        if len(found[label]) != 1:
            issues.append(f"{key} {label} 应有一行，找到 {len(found[label])} 行")
            formatted = False
            continue
        n, row = found[label][0]
        if len(row) != len(header):
            continue
        location = f"第 {n} 行，{label}"
        if case == "speeches":
            if all(f in index and row[index[f]] == v for f, v in zip(fields[1:], values)) and (
                    "解读" in index and row[index["解读"]]):
                correct += 1
            else:
                issues.append(f"{location} 的出处键、原文短语不匹配或解读为空")
            continue
        for field, expected_value in zip(fields[1:], values):
            if field not in index:
                continue
            value = row[index[field]].replace("−", "-").replace("－", "-")
            if not NUMBER.fullmatch(value):
                issues.append(f"{location}，{field}「{value}」不是纯数字")
                formatted = False
                continue
            if Decimal(value.replace(",", "")) == Decimal(expected_value):
                correct += 1
            else:
                issues.append(f"{location}，{field} 应为 {expected_value}，实际为 {value}")
            if len(value.partition(".")[2]) != 2:
                issues.append(f"{location}，{field}「{value}」未保留两位小数")
                formatted = False
    return correct, formatted, extra


def _references(refs, body, entries, visible, issues):
    unknown = sorted(set(CITE.findall(visible)) - refs.keys())
    cited = set(CITE.findall(body))
    records = defaultdict(list)
    valid = not unknown
    if unknown:
        issues.append("未登记的出处键 " + ", ".join(unknown))
    for n, line in entries:
        keys = CITE.findall(line)
        if len(keys) != 1:
            issues.append(f"第 {n} 行书目须有一个出处键")
            valid = False
        else:
            records[keys[0]].append(CITE.sub("", line))
    correct = 0
    for key, title in refs.items():
        has_title = len(records[key]) == 1 and title in records[key][0]
        if not has_title:
            issues.append(f"[@{key}] 书目缺失、重复或缺少标题「{title}」")
        if key not in cited:
            issues.append(f"正文非表格行未引用 [@{key}]")
        correct += int(has_title and key in cited)
    return correct, valid and correct == len(refs), unknown


def score(case: str, text: str, truth: dict) -> dict:
    """Check a draft against a trusted expected_table and key-to-title refs mapping."""
    if case not in ("carbon", "speeches"):
        raise ValueError(f"Unknown paper case: {case}")
    headings, tables, body, entries, visible = _parse(text)
    issues = []
    correct, formatted, extra = _table(case, tables, truth["expected_table"], issues)
    total = 12 if case == "carbon" else 4
    refs = truth["refs"]
    matched, refs_ok, unknown = _references(refs, body, entries, visible, issues)
    main = [(level, title) for level, title in headings if level <= 2]
    structure = (bool(main) and main[0][0] == 1 and main[1:] == [(2, s) for s in SECTIONS]
                 and headings[-1] == (2, SECTIONS[-1]))
    if not structure:
        issues.append("须有一个一级标题及依次排列的二级标题 " + "、".join(SECTIONS))
    return dict(table_correct=correct, table_total=total, table_format_ok=formatted,
                table_ok=formatted and correct == total, references_correct=matched,
                references_total=len(refs), references_ok=refs_ok, unknown_keys=unknown,
                structure_ok=structure, han_chars=len(HAN.findall(body)), extra_tables=extra,
                placeholder_count=len(PLACEHOLDER.findall(body)),
                boilerplate_count=len(BOILERPLATE.findall(body)), issues=issues)
