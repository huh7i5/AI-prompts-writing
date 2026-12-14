"""Check selected cells against author-approved values in a paper workspace."""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path


CONFIG = Path("02_evidence/verified_tables.json")
NUMBER = re.compile(r"[+-]?(?:(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def _number(value):
    value = value.replace("−", "-").replace("－", "-").replace("＋", "+")
    if NUMBER.fullmatch(value):
        try:
            return Decimal(value.replace(",", ""))
        except InvalidOperation:
            pass
    return None


def _unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("JSON 对象内存在重复字段")
    return result


def _label(value):
    return isinstance(value, str) and value and value == value.strip()


def _specs(data):
    if (not isinstance(data, dict) or set(data) != {"schema_version", "tables"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1
            or not isinstance(data["tables"], list) or not data["tables"]):
        raise ValueError("需要 schema_version 为 1 和非空的 tables 数组")
    names = set()
    for i, spec in enumerate(data["tables"], 1):
        if not isinstance(spec, dict) or set(spec) - {"name", "key", "numeric", "rows", "required"}:
            raise ValueError(f"第 {i} 张表的字段不正确")
        name, key, rows = spec.get("name"), spec.get("key"), spec.get("rows")
        numeric, required = spec.get("numeric", []), spec.get("required", False)
        if not _label(name) or name in names or not _label(key) or type(required) is not bool:
            raise ValueError(f"第 {i} 张表需要唯一表名 name、行键 key 和可选布尔值 required")
        names.add(name)
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            raise ValueError(f"「{name}」需要非空的 rows 对象数组")
        fields = list(rows[0])
        if key not in fields or len(fields) < 2 or not all(map(_label, fields)):
            raise ValueError(f"「{name}」需要行键「{key}」和至少一个核对列")
        if (not isinstance(numeric, list) or not all(c in fields and c != key for c in numeric)
                or len(set(numeric)) != len(numeric)):
            raise ValueError(f"「{name}」的 numeric 应列出不重复的数值列名，不含行键")
        expected = {}
        for j, row in enumerate(rows, 1):
            if not isinstance(row, dict) or row.keys() != rows[0].keys():
                raise ValueError(f"「{name}」第 {j} 行与首行列名不一致")
            for col, value in row.items():
                if type(value) in (int, Decimal) and (col in numeric or col == key):
                    row[col] = str(value)
                if not _label(row[col]) or (col in numeric and _number(row[col]) is None):
                    raise ValueError(f"「{name}」第 {j} 行「{col}」的值无效")
            if row[key] in expected:
                raise ValueError(f"「{name}」第 {j} 行的行键重复")
            expected[row[key]] = row
        yield name, key, fields, numeric, required, expected


def _cells(line):
    cells = re.split(r"(?<!\\)\|", line.removeprefix("|").removesuffix("|"))
    for raw in cells:
        cell = raw.strip().replace(r"\|", "|")
        wrapped = re.fullmatch(r"(\*\*|__|\*|_|\x60)(.+)\1", cell)
        yield wrapped[2].strip() if wrapped else cell


def _tables(text):
    """Simple Markdown pipe tables outside fenced code, with 1-based line numbers."""
    lines = []
    fence = ""
    for raw in text.splitlines():
        line = raw.strip()
        marker = re.match(r"^(\x60{3,}|~{3,})", line)
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = ""
            lines.append([])
        elif marker:
            fence = marker[1]
            lines.append([])
        else:
            lines.append(list(_cells(line)) if "|" in line else [])

    i = 0
    while i + 1 < len(lines):
        header, divider = lines[i:i + 2]
        if (len(header) < 2 or len(header) != len(divider)
                or not all(re.fullmatch(r":?-+:?", c) for c in divider)):
            i += 1
            continue
        start = i
        i += 2
        while i < len(lines) and lines[i]:
            i += 1
        yield start + 1, header, list(enumerate(lines[start + 2:i], start + 3))


def _error(code, detail, line=None, **extra):
    return dict(severity="BLOCKER", code="VERIFIED_TABLE_" + code, detail=detail, line=line, **extra)


def _compare(tables, name, key, fields, numeric, required, expected):
    # A shared row key alone (e.g. "year") is not enough to identify a table.
    partial = [t for t in tables if key in t[1] and len(set(fields).intersection(t[1])) >= 2]
    matches = [t for t in partial if set(fields).issubset(t[1])] or partial
    if not matches:
        if required:
            yield _error("MISSING", f"未找到核定表「{name}」，请核对列名 {fields}。")
        return
    if len(matches) != 1:
        yield _error("AMBIGUOUS", f"有 {len(matches)} 张表符合「{name}」的列名，无法唯一定位。")
        return

    start, header, rows = matches[0]
    bad = [col for col in fields if header.count(col) != 1]
    if bad:
        yield _error("COLUMN", f"「{name}」缺少列或列名重复 {bad}。", start)
        return
    found = defaultdict(list)
    for line, cells in rows:
        if len(cells) != len(header):
            yield _error("WIDTH", f"「{name}」行宽与表头不符。", line)
            continue
        row = dict(zip(header, cells))
        found[row[key]].append((line, row))
    for label, reference in expected.items():
        items = found[label]
        if len(items) != 1:
            yield _error("ROW", f"「{name}」的{key}「{label}」应有一行，找到 {len(items)} 行。",
                         items[-1][0] if items else start, row=label)
            continue
        line, row = items[0]
        for col, value in reference.items():
            actual = row[col]
            same = _number(actual) == _number(value) if col in numeric else actual == value
            if not same:
                yield _error("VALUE", f"「{name}」的{key}「{label}」，列「{col}」核定为「{value}」，稿中为「{actual}」。",
                             line, row=label, column=col, expected=value, actual=actual)


def check_verified_tables(workspace: Path, draft_text: str, *, partial=False, require_all=False) -> list[dict]:
    """Check required tables on whole drafts and export, never demand them in every chapter."""
    try:
        root = workspace.resolve()
        path = root / CONFIG
        try:
            path.lstat()
        except FileNotFoundError:
            if require_all:
                return [_error("CONFIG", f"请先在工作区创建 {CONFIG.as_posix()}。")]
            return []
        path = path.resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("应为工作区内的普通文件")
        data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_fields, parse_float=Decimal)
        specs = list(_specs(data))
    except (OSError, RuntimeError, UnicodeError, InvalidOperation):
        return [_error("CONFIG", f"无法读取 {CONFIG.as_posix()}，请检查路径和 UTF-8 编码。")]
    except ValueError as exc:
        return [_error("CONFIG", f"请检查 {CONFIG.as_posix()}。{exc}")]
    tables = list(_tables(draft_text))
    return [error for name, key, fields, numeric, required, expected in specs
            for error in _compare(tables, name, key, fields, numeric, require_all or (required and not partial), expected)]


def main():
    parser = argparse.ArgumentParser(description="Offline comparison with every author-verified table.")
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--draft", type=Path, required=True, help="Path to a UTF-8 Markdown manuscript")
    args = parser.parse_args()
    try:
        text = args.draft.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))
    errors = check_verified_tables(args.workspace, text, require_all=True)
    for item in errors:
        prefix = f"第 {item['line']} 行 " if item["line"] else ""
        print(prefix + item["detail"])
    if errors:
        raise SystemExit(1)
    print("已找到全部核定表，指定的行和列与作者提供的值一致。")


if __name__ == "__main__":
    main()
