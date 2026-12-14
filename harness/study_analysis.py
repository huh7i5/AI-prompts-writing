"""Compute paired differences from literal CSV data, never from executable expressions."""
from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, ROUND_HALF_UP, localcontext


_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?")
_JOIN = " / "


def _label(value):
    # Only plain labels can safely round-trip as Markdown row and column keys.
    return (isinstance(value, str) and value and value == value.strip() and value.isprintable()
            and not any(ch in value for ch in "|\\\x60*[]<>~")
            and not (value.startswith("_") and value.endswith("_")))


def _number(value, line, column):
    if len(value) > 512 or not _NUMBER.fullmatch(value):
        raise ValueError(f"CSV 第 {line} 行「{column}」须为有限的十进制数。")
    return Decimal(value)


def _values(a, b, places):
    # Include all input digits before subtraction, even for large exponents or near ties.
    with localcontext() as ctx:
        ctx.prec = max(a.adjusted(), b.adjusted(), 0) - min(a.as_tuple().exponent, b.as_tuple().exponent, -places) + 3
        step = Decimal(1).scaleb(-places)
        for value in (a, b, a - b):
            rounded = value.quantize(step, rounding=ROUND_HALF_UP)
            yield format(abs(rounded) if not rounded else rounded, "f")


def analyze(csv_text: str, spec: dict) -> dict:
    """Project selected columns in original row order and emit a matching verification table."""
    if not isinstance(spec, dict) or set(spec) != {"key", "left", "right", "unit", "decimals"}:
        raise ValueError("请提供 key、left、right、unit 和 decimals。")
    keys, left, right = spec["key"], spec["left"], spec["right"]
    unit, places = spec["unit"], spec["decimals"]
    if (not isinstance(keys, list) or not keys or type(places) is not int or not 0 <= places <= 12
            or not all(_label(x) for x in [*keys, left, right, unit])):
        raise ValueError("请使用非空的列名列表、指标名和单位，小数位数须为 0 至 12 的整数。")
    columns = [*keys, left, right]
    key = _JOIN.join(keys)
    header = [key, left, right, "差额"]
    if len(set(columns)) != len(columns) or len(set(header)) != 4 or any(_JOIN in k for k in keys):
        raise ValueError("行键、左右指标和差额列须能分别定位。")
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise ValueError("CSV 为空。")

    rows, seen = [], set()
    reader = csv.reader(io.StringIO(csv_text.removeprefix("\ufeff"), newline=""), strict=True)
    try:
        names = next(reader, [])
        if not all(map(_label, names)) or len(set(names)) != len(names) or not set(columns).issubset(names):
            raise ValueError("请检查 CSV 表头是否缺列、重名或包含特殊字符。")
        for cells in reader:
            line = reader.line_num
            if len(cells) != len(names):
                raise ValueError(f"CSV 第 {line} 行列数与表头不符。")
            row = dict(zip(names, cells))
            if any(not _label(row[k]) or _JOIN in row[k] for k in keys):
                raise ValueError(f"CSV 第 {line} 行的键为空或含特殊字符。")
            label = _JOIN.join(row[k] for k in keys)
            if label in seen:
                raise ValueError(f"CSV 第 {line} 行的键重复。")
            seen.add(label)
            a, b = (_number(row[k], line, k) for k in (left, right))
            rows.append(dict(zip(header, [label, *_values(a, b, places)])))
    except csv.Error as exc:
        raise ValueError(f"CSV 第 {reader.line_num} 行格式错误。") from exc
    if not rows:
        raise ValueError("CSV 只有表头，没有数据行。")

    lines = [f"差额 = {left} − {right}。两项指标与差额的单位均为 {unit}。"
             f"逐行用原值相减，最后四舍五入至小数点后 {places} 位。", "",
             "| " + " | ".join(header) + " |", "| --- | ---: | ---: | ---: |"]
    lines.extend("| " + " | ".join(row.values()) + " |" for row in rows)
    table = dict(name="配对指标差额", key=key, numeric=header[1:], required=True, rows=rows)
    return dict(markdown="\n".join(lines), verified_tables=dict(schema_version=1, tables=[table]), n=len(rows))
