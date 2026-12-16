"""Descriptive annual comparisons of two groups, including optional release vintages."""
from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, ROUND_HALF_UP, localcontext
from itertools import combinations

from harness.study_analysis import _label, _number


def _schema(spec):
    required = {"kind", "group", "groups", "time", "left", "right", "unit", "decimals"}
    if (not isinstance(spec, dict) or not required <= spec.keys()
            or set(spec) - required - {"version", "primary", "components", "labels", "focus", "credit"}
            or spec["kind"] != "panel" or ("version" in spec) != ("primary" in spec)):
        raise ValueError("请指定两组、年份和两项指标。多版本比较要同时提供 version 和 primary。")
    groups, parts, precision = spec["groups"], spec.get("components", []), spec["decimals"]
    if (not isinstance(groups, list) or len(groups) != 2 or groups[0] == groups[1]
            or not isinstance(parts, list) or len(parts) == 1
            or type(precision) is not int or not 0 <= precision <= 12):
        raise ValueError("groups 应有两个不同的组，分项至少两列，decimals 为 0 至 12 的整数。")
    fields = [spec[k] for k in ("group", "time", "left", "right", "version") if k in spec] + parts
    if (not all(_label(s) for s in fields + groups + [spec["unit"], spec.get("primary", "single")])
            or len(set(fields)) != len(fields)):
        raise ValueError("请检查列名、组名、版本和单位，列名不能重复或包含 Markdown 特殊字符。")
    if spec.get("focus", "auto") not in ("auto", "switch", "largest"):
        raise ValueError("focus 可选 auto、switch 或 largest。")
    if "credit" in spec and not _label(spec["credit"]):
        raise ValueError("请用单行纯文本标明数据来源。")
    labels = spec.get("labels", {})
    names = [spec["left"], spec["right"], *parts, *groups]
    if (not isinstance(labels, dict)
            or not all(_label(v) for v in labels.values())
            or any(len({labels.get(k, k) for k in keys}) != len(keys)
                   for keys in (groups, names[:-2]))):
        raise ValueError("labels 只为两项指标、分项和组名提供显示名称，同类名称须能区分。")
    return fields


def _read(csv_text, spec, fields):
    try:
        import pandas as pd
    except ImportError as exc:
        raise ValueError("多年度比较需要 pandas。请运行 python -m pip install pandas。") from exc

    if not isinstance(csv_text, str) or not csv_text.strip():
        raise ValueError("CSV 为空。")
    reader = csv.reader(io.StringIO(csv_text.removeprefix("\ufeff"), newline=""), strict=True)
    group, time, version = spec["group"], spec["time"], spec.get("version")
    records, skipped, missing = [], 0, []
    try:
        header = next(reader, [])
        if set(spec.get("labels", {})) - set(header) - set(spec["groups"]):
            raise ValueError("labels 使用了未知的列名或组名。")
        if not set(fields) <= set(header) or len(header) != len(set(header)) or not all(map(_label, header)):
            raise ValueError("请检查 CSV 表头是否缺列、重名或包含特殊字符。")
        for values in reader:
            if len(values) != len(header):
                raise ValueError(f"CSV 第 {reader.line_num} 行列数与表头不符。")
            row = dict(zip(header, values))
            if row[group] not in spec["groups"]:
                skipped += 1
                continue
            if not re.fullmatch(r"[0-9]{1,4}", row[time]) or (version and not _label(row[version])):
                raise ValueError(f"CSV 第 {reader.line_num} 行需要整数年份和有效版本标识。")
            row[time] = int(row[time])
            for col in (spec["left"], spec["right"], *spec.get("components", [])):
                if row[col] == "" and col in spec.get("components", []):
                    missing.append(dict(line=reader.line_num, year=row[time], group=row[group],
                                        version=row.get(version, "single"), column=col))
                    row[col] = None
                else:
                    row[col] = _number(row[col], reader.line_num, col)
            records.append(row)
    except csv.Error as exc:
        raise ValueError(f"CSV 第 {reader.line_num} 行格式错误。") from exc
    if not records:
        raise ValueError("CSV 中没有指定组的数据。")
    frame = pd.DataFrame(records, dtype=object)
    if frame.duplicated([group, time] + ([version] if version else [])).any():
        raise ValueError("同一版本、组和年份存在重复记录。")
    return frame, dict(selected=len(records), skipped=skipped, missing_components=missing)


def _tolerance(rows, left, parts):
    # A rounded total and k rounded components can disagree by (k + 1) half units.
    # Use source precision, not the number of digits chosen for the printed table.
    digits = max(-v.as_tuple().exponent for r in rows for k in [left, *parts] if (v := r[k]) is not None)
    return Decimal(len(parts) + 1).scaleb(-digits) / 2 if digits > 0 else Decimal(0)


def _profile(frame, spec, fields, profile):
    rows = frame.to_dict("records")
    left, parts = spec["left"], spec.get("components", [])
    if parts:
        tolerance = _tolerance(rows, left, parts)
        residuals = []
        for r in rows:
            if any(r[k] is None for k in parts):
                continue
            residual = r[left] - sum(r[k] for k in parts)
            if abs(residual) > tolerance:
                raise ValueError(f"{r[spec['group']]} 组 {r[spec['time']]} 年分项之和与 {left} 不符，"
                                 f"差额 {residual}，容许舍入差 {tolerance}。")
            residuals.append(abs(residual))
        profile.update(component_tolerance=str(tolerance), complete_components=len(residuals),
                       max_component_residual=str(max(residuals)) if residuals else None)

    unused, numeric, candidates = {}, [], []
    for name in frame.columns:
        if name in fields:
            continue
        values = [r[name] for r in rows if r[name] != ""]
        unused[name] = {"missing": len(rows) - len(values)}
        if not values:
            continue
        try:
            converted = [_number(value, 0, name) for value in values]
        except ValueError:
            continue
        numeric.append(name)
        unused[name].update(min=str(min(converted)), max=str(max(converted)))
        for r in rows:
            r[name] = Decimal(r[name]) if r[name] else None

    # Bound the search. Never treat a numerical match as proof of compatible units.
    if not parts and len(numeric) >= 2:
        options = (items for n in range(2, len(numeric) + 1) for items in combinations(numeric, n))
        if len(numeric) > 8:
            options = [tuple(numeric)]
        for items in options:
            complete = [r for r in rows if all(r[k] is not None for k in items)]
            if len(complete) < 4:
                continue
            bound = _tolerance(complete, left, items)
            if all(abs(r[left] - sum(r[k] for k in items)) <= bound for r in complete):
                candidates.append(dict(columns=list(items), matched_rows=len(complete), tolerance=str(bound)))
                if len(candidates) == 5:
                    break
    profile.update(unused=unused, unused_numeric=numeric, candidate_components=candidates)


def _breakdown(previous, current, parts, delta):
    if not parts or any(None in row[k] for row in (previous, current) for k in parts):
        return None
    rows = []
    for name in parts:
        first, second = (now - then for now, then in zip(current[name], previous[name]))
        rows.append(dict(name=name, first=first, second=second, contribution=first - second))
    rows.sort(key=lambda r: -abs(r["contribution"]))
    pair = sum(r["contribution"] for r in rows[:2])
    pct = (100 * pair / delta).quantize(Decimal("0.01")) if delta else None
    return dict(rows=rows, top_two=[r["name"] for r in rows[:2]], top_two_pct=pct,
                residual=delta - sum(r["contribution"] for r in rows))


def _sign(x):
    return int(x > 0) - int(x < 0)


def _series(frame, spec, edition):
    time, group, parts = spec["time"], spec["group"], spec.get("components", [])
    metrics = [spec["left"], spec["right"], *parts]
    wide = frame.pivot(index=time, columns=group, values=metrics).sort_index()
    years = list(map(int, wide.index))
    if len(years) < 2 or len(frame) != len(years) * 2:
        raise ValueError(f"{edition} 必须至少有两年数据，每年两组均有观测。")
    if years[-1] - years[0] + 1 != len(years):
        raise ValueError(f"{edition} 有缺年，不能把不相邻的年份当作年际变化。")
    annual, changes, previous = [], [], None
    for y in years:
        values = {m: [wide.at[y, (m, g)] for g in spec["groups"]] for m in metrics}
        a, b = (values[k][0] - values[k][1] for k in metrics[:2])
        level = dict(year=y, left_gap=a, right_gap=b, distance_effect=abs(b) - abs(a))
        if previous is not None:
            last = annual[-1]
            da, db = a - last["left_gap"], b - last["right_gap"]
            u, v = abs(a) - abs(last["left_gap"]), abs(b) - abs(last["right_gap"])
            group_changes = [[now - then for now, then in zip(values[key], previous[key])]
                             for key in metrics[:2]]
            changes.append(dict(start=y-1, end=y, left_change=da, right_change=db,
                                left_groups=group_changes[0], right_groups=group_changes[1],
                                left_distance_change=u, right_distance_change=v,
                                agreement=_sign(u) * _sign(v),
                                switch=last["distance_effect"] * level["distance_effect"] < 0,
                                breakdown=_breakdown(previous, values, parts, da)))
        annual.append(level)
        previous = values
    return dict(annual=annual, changes=changes,
                opposite_order=[r["year"] for r in annual if r["left_gap"] * r["right_gap"] < 0])


def _common(series):
    # Match the same pair of consecutive years before comparing any releases.
    first = max(v["annual"][0]["year"] for v in series.values())
    last = min(v["annual"][-1]["year"] for v in series.values())
    if last <= first:
        raise ValueError("各版本至少需要连续两个共同年份才能比较年际变化。")
    years = list(range(first, last + 1))
    matrix = {version: [r["agreement"] for r in v["changes"] if first < r["end"] <= last]
              for version, v in series.items()}
    columns = list(zip(*matrix.values()))
    return dict(years=years, matrix=matrix,
                always_opposite=[y for y, col in zip(years[1:], columns) if set(col) == {-1}],
                changed=[y for y, col in zip(years[1:], columns) if len(set(col)) > 1])


def _table(name, headers, body):
    rows = [dict(zip(headers, cells)) for cells in body]
    return dict(name=name, key=headers[0], numeric=headers[1:], required=True, rows=rows)


def _outputs(spec, profile, exp, selected):
    version = exp["primary"]
    main = exp["by_version"][version]
    annual = main["annual"]
    years = [str(r["year"]) for r in annual]
    labels = spec.get("labels", {})

    def display(name):
        return labels.get(name, name)

    left, right, unit = display(spec["left"]), display(spec["right"]), spec["unit"]
    first, second = map(display, spec["groups"])
    places = spec["decimals"]

    def fmt(n):
        value = n.quantize(Decimal(1).scaleb(-places))
        return format(value if value else abs(value), "f")

    edition = f"采用 {version} 版数据，" if "version" in spec else ""
    lines = [f"{edition}比较 {years[0]}—{years[-1]} 年的{left}和{right}。"
             f"差额按{first}减{second}计算，单位为 {unit}。"
             f"判断方向时使用原值，表中保留 {places} 位小数。"]
    largest = exp["largest_change_end"]
    ends = exp["switch_ends"]
    order = main["opposite_order"]
    lines.append(("按两项指标排序结果相反的年份有 " + "、".join(map(str, order)) + " 年。"
                  if order else "没有一年按两项指标排序的结果相反。") +
                 f"{left}的差额在 {largest-1}—{largest} 年变动幅度最大（并列时取最早一年）。"
                 f"两组相距多远取决于差额的绝对值。表中最后一列为{right}的绝对差距减去{left}的绝对差距。" +
                 ("两项差距的大小关系在以下年份与上一年相反，分别为 " + "、".join(map(str, ends)) + " 年。"
                  if ends else "相邻两年没有出现两项差距大小关系相反的情况。"))
    anchors = {annual[0]["year"], annual[-1]["year"], largest-1, largest}
    if ends:
        anchors.update([ends[0]-1, ends[0]])
    if selected:
        anchors.update([selected["start"], selected["end"]])
    tables = [_table("部分年份的组间差额", ["年份", f"{left}差额", f"{right}差额", "绝对差距之差"],
                     [[str(r["year"]), fmt(r["left_gap"]), fmt(r["right_gap"]), fmt(r["distance_effect"])]
                      for r in annual if r["year"] in anchors])]
    charts = [dict(id="trend", title="两项指标的组间差额", unit=unit, labels=years,
                   caption=f"按{first}减{second}计算，正值表示{first}较高。单位为 {unit}。",
                   series=[dict(name=name, values=[str(row[key]) for row in annual])
                           for name, key in ((left, "left_gap"), (right, "right_gap"))])]

    if profile["missing_components"]:
        missing = profile["missing_components"]
        examples = "、".join(f"{r['version']} 版 {display(r['group'])} {r['year']} 年{display(r['column'])}"
                            for r in missing[:8])
        lines.append(f"有 {len(missing)} 个分项值缺失，包括{examples}。"
                     "保留两项总量比较，涉及缺失值的年度区间不做分解。")
    sections = ["\n\n".join(lines)]
    if selected:
        parts = selected["breakdown"]
        period = f"{selected['start']}—{selected['end']}"
        why = ("两项差距大小关系首次互换" if selected["switch"] and spec.get("focus") != "largest"
               else "第一项指标差额变化幅度最大")
        pct = parts["top_two_pct"]
        text = (f"两项合计占差额变化的 {pct}%。各分项相互抵消时，占比可能超出 0 至 100%。"
                if pct is not None else "差额变化为零，不计算占比。")
        lines.append(f"在可分解的区间中，选取{why}的 {period} 年。{left}差额变化为"
                     f" {fmt(selected['left_change'])} {unit}，扣除各项贡献之和后余 {parts['residual']} {unit}。"
                     f"按贡献绝对值排序，前两项为{'和'.join(map(display, parts['top_two']))}。"
                     f"{text}分解只说明数值构成，不能证明因果关系。")
        first_pair = " 和 ".join(fmt(v) for v in selected["left_groups"])
        second_pair = " 和 ".join(fmt(v) for v in selected["right_groups"])
        lines.append(f"按{first}、{second}的顺序，这两年间{left}分别变化 {first_pair} {unit}，"
                     f"{right}分别变化 {second_pair} {unit}。分项表只分解{left}的差额变化。")
        sections.append("\n\n".join(lines[-2:]))
        tables.append(_table(f"{period} 年{left}差额变化的分解",
                             ["分项", f"{first}变化", f"{second}变化", "差额增量"],
                             [[display(r["name"]), fmt(r["first"]), fmt(r["second"]), fmt(r["contribution"])]
                              for r in parts["rows"]]))
        charts.append(dict(id="contribution", title=f"{period} 年{left}差额变化的分项贡献",
                           caption=f"{first}的年际变化减去{second}的年际变化，单位为 {unit}。",
                           unit=unit, labels=[display(r["name"]) for r in parts["rows"]],
                           series=[dict(name=left, values=[str(r["contribution"]) for r in parts["rows"]])]))
    elif profile["candidate_components"]:
        fields = "、".join(profile["candidate_components"][0]["columns"])
        lines.append(f"发现 {len(profile['candidate_components'])} 组可加总到 {left} 的候选列，首组为 {fields}。"
                     "请核实列的含义、单位与范围后指定 components，再执行分解。")
        sections[0] += "\n\n" + lines[-1]

    common = exp["common"]
    if len(common["matrix"]) > 1:
        offset = len(lines)
        years = common["years"]
        spans = "，".join(f"{v} 版为 {s['annual'][0]['year']}—{s['annual'][-1]['year']} 年"
                          for v, s in exp["by_version"].items())
        lines.append(f"各版本只比较共同覆盖的年份。{spans}。")
        if ends:
            end = ends[0]
            pairs = []
            for v, s in exp["by_version"].items():
                pair = [r["distance_effect"] for r in s["annual"] if r["year"] in (end-1, end)]
                if len(pair) != 2:
                    pairs.append(f"{v} 版缺少配对年份")
                else:
                    sign = "异号" if pair[0] * pair[1] < 0 else "没有异号"
                    pairs.append(f"{v} 版从 {fmt(pair[0])} 到 {fmt(pair[1])}（{sign}）")
            lines.append(f"复核 {end-1}—{end} 年两种绝对差距的大小关系。"
                         f"以{right}的绝对差距减去{left}的绝对差距（{unit}），" + "，".join(pairs) +
                         "。只有两端一正一负才算互换。两项差距的增减方向相反，未必发生互换。")
        changed = "、".join(map(str, common["changed"])) or "无"
        stable = "、".join(map(str, common["always_opposite"])) or "无"
        lines.append(f"各版本统一比较 {years[0]}—{years[-1]} 年的 {len(years)-1} 个区间。"
                     f"两项指标对应的绝对差距年际变化在所有版本中都反向的区间有"
                     f" {len(common['always_opposite'])} 个，末年为 {stable}。"
                     f"同向、反向或持平的判断随版本改变的区间末年为 {changed}。"
                     "同一数据的多个版本仅检验修订影响。")
        if common["changed"]:
            end = common["changed"][0]
            detail = []
            for v, sample in exp["by_version"].items():
                row = next(c for c in sample["changes"] if c["end"] == end)
                detail.append(f"{v} 版为 {fmt(row['left_distance_change'])} 和 {fmt(row['right_distance_change'])}")
            lines.append(f"以首个判断有变化的区间 {end-1}—{end} 年为例。"
                         f"依次列出{left}和{right}的绝对差距较上年变化了多少（{unit}）。"
                         + "，".join(detail) + "。")
        sections.append("\n\n".join(lines[offset:]))
        tables.append(_table("共同期内绝对差距的年际变化方向", ["版本", "同向次数", "反向次数", "至少一项持平次数"],
                             [[v, str(seq.count(1)), str(seq.count(-1)), str(seq.count(0))]
                              for v, seq in common["matrix"].items()]))
        charts.append(dict(id="agreement", title="不同版本对绝对差距变化方向的判断", unit="",
                           caption=f"每格比较该年与上年。{left}与{right}的绝对差距变化分为同向、反向和至少一项持平。",
                           labels=list(map(str, years[1:])),
                           series=[dict(name=v, values=seq) for v, seq in common["matrix"].items()]))
    rendered = []
    for table in tables:
        rows = table["rows"]
        rendered.append("\n".join([
            "| " + " | ".join(rows[0]) + " |", "| --- |" + " ---: |" * len(table["numeric"]),
            *("| " + " | ".join(r.values()) + " |" for r in rows)]))
        lines.extend([table["name"], rendered[-1]])
    return dict(markdown="\n\n".join(lines), verified_tables=dict(schema_version=1, tables=tables),
                title=f"{first}与{second}的{left}和{right}比较", credit=spec.get("credit"),
                sections=sections, table_markdown=rendered,
                n=profile["selected"], profile=profile, experiments=exp, charts=charts,
                capabilities=dict(comparison=True, versions=len(common["matrix"]) > 1,
                                  components=selected is not None))


def _plain(x):
    if isinstance(x, Decimal):
        return str(x)
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_plain(v) for v in x]
    return x


def analyze_panel(csv_text, spec):
    """Analyze two ordered groups on complete consecutive years, within each release."""
    fields = _schema(spec)
    frame, profile = _read(csv_text, spec, fields)
    primary = spec.get("primary", "single")
    with localcontext() as ctx:
        # _number accepts at most 512 characters and a three-digit exponent.
        ctx.prec, ctx.rounding = 3100, ROUND_HALF_UP
        _profile(frame, spec, fields, profile)
        groups = frame.groupby(spec["version"], sort=True) if "version" in spec else [(primary, frame)]
        series = {name: _series(data, spec, name) for name, data in groups}
        if primary not in series:
            raise ValueError("找不到指定的主版本 primary。")
        changes = series[primary]["changes"]
        complete = [r for r in changes if r["breakdown"]]
        focus = spec.get("focus", "auto")
        if focus == "switch":
            selected = next((r for r in changes if r["switch"]), None)
        elif focus == "largest":
            selected = max(changes, key=lambda r: abs(r["left_change"]))
        else:
            selected = next((r for r in complete if r["switch"]), None)
            if not selected and complete:
                selected = max(complete, key=lambda r: abs(r["left_change"]))
        if selected and not selected["breakdown"]:
            profile["unavailable"] = (f"{selected['start']}—{selected['end']} 年需要完整的分项记录。"
                                      "请检查两组在起止年份的各项数据。")
            selected = None
        elif not selected and focus == "switch":
            profile["unavailable"] = "没有相邻两年的绝对差距大小关系互换。请核对研究问题，不能用其他年份代替。"
        exp = dict(primary=primary, by_version=series, common=_common(series),
                   largest_change_end=max(changes, key=lambda r: abs(r["left_change"]))["end"],
                   switch_ends=[r["end"] for r in changes if r["switch"]],
                   contribution_end=selected["end"] if selected else None)
        profile["labels"] = spec.get("labels", {})
        return _plain(_outputs(spec, profile, exp, selected))
