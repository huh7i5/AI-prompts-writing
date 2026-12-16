"""Render study chart specifications with Matplotlib, without pyplot or a GUI.

The displayed title and caption live in the manuscript. Chart IDs, labels and
series order match the machine-readable evidence used by the analysis.
"""
from __future__ import annotations

from io import BytesIO
from math import isfinite
from threading import RLock
from unicodedata import east_asian_width


# Matplotlib rcParams and its font cache are process-global.
_LOCK = RLock()
_INK, _BLUE, _AMBER, _GRID = "#183548", "#126782", "#B84F23", "#D6E1E6"
_CJK = ("Noto Sans CJK SC", "Microsoft YaHei", "PingFang SC", "Noto Sans SC",
        "WenQuanYi Zen Hei", "SimHei", "Source Han Sans SC", "Arial Unicode MS")


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("图中数据应为有限数值。") from exc
    if isinstance(value, bool) or not isfinite(number):
        raise ValueError("图中数据应为有限数值。")
    return number


def _values(chart):
    kind = chart.get("id")
    labels, series = chart.get("labels"), chart.get("series")
    if kind not in ("trend", "contribution", "agreement"):
        raise ValueError("不支持这种研究图。")
    if not isinstance(labels, list) or not labels or not isinstance(series, list) or not series:
        raise ValueError("请提供图表标签和数值系列。")
    if (kind == "trend" and len(series) != 2) or (kind == "contribution" and len(series) != 1):
        raise ValueError("趋势图需要两个系列，分解图需要一个系列。")
    values = []
    for row in series:
        points = row.get("values") if isinstance(row, dict) else None
        if not isinstance(points, list) or len(points) != len(labels):
            raise ValueError("图表标签和数据数量不一致。")
        numbers = [_number(v) for v in points]
        if kind == "agreement" and any(n not in (-1, 0, 1) for n in numbers):
            raise ValueError("方向对照图只接受 -1、0、1。")
        values.append(numbers)
    return values


def _label(text, chinese, fallback, width):
    """Keep long fields legible, preserving an index for disambiguation."""
    value = " ".join(str(text).split()) if text is not None else ""
    if (not value or not value.isprintable()
            or (not chinese and any(east_asian_width(c) in "WF" for c in value))):
        return fallback
    size = 0
    for i, char in enumerate(value):
        size += 2 if east_asian_width(char) in "WF" else 1
        if size > width:
            return value[:max(1, i - 5)] + "… " + fallback.split()[-1]
    return value


def _time_ticks(ax, labels, *, cells=False):
    last = len(labels) - 1
    if cells and len(labels) <= 40:
        # Every highlighted interval must be identifiable in the printed matrix.
        ax.set_xticks([i + 0.5 for i in range(last + 1)], labels,
                      rotation=90 if last > 10 else 0, fontsize=9)
        return
    step = max(1, (last + 6) // 7)
    positions = list(range(0, last + 1, step))
    if positions[-1] != last:
        if last - positions[-1] < step / 2:
            positions.pop()
        positions.append(last)
    ax.set_xticks([p + (0.5 if cells else 0) for p in positions], [labels[p] for p in positions])


def _trend(ax, labels, names, values, unit):
    ax.set_ylabel(unit)
    ax.grid(axis="y", color=_GRID, linewidth=0.7)
    ax.axhline(0, color="#668494", linewidth=1)
    for label, points, colour, style in zip(names, values, (_BLUE, _AMBER), ("-", "--")):
        ax.plot(range(len(labels)), points, style, label=label, color=colour, linewidth=2,
                marker="o" if len(labels) <= 40 else None, markersize=3.2)
    _time_ticks(ax, labels)
    ax.margins(x=0.02, y=0.09)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1), ncols=2, frameon=False)


def _contribution(ax, labels, points, unit):
    ax.set_xlabel(unit)
    ax.grid(axis="x", color=_GRID, linewidth=0.7)
    bars = ax.barh(range(len(labels)), points, height=0.6,
                   color=[_BLUE if v >= 0 else _AMBER for v in points])
    ax.set_yticks(range(len(labels)), labels)
    ax.invert_yaxis()
    ax.axvline(0, color=_INK, linewidth=0.9)
    low, high = min(0, min(points)), max(0, max(points))
    pad = (high - low or 1) * 0.26
    ax.set_xlim(low - pad, high + pad)
    labels = [f"{n:+.3f}".rstrip("0").rstrip(".") if 0.001 <= abs(n) < 1e5
              else f"{n:+.3g}" if n else "0" for n in points]
    ax.bar_label(bars, labels=labels, padding=4, fontsize=10, color=_INK)


def _agreement(ax, labels, names, values, chinese):
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch

    colours = (_AMBER, "#879AA5", "#C1DFE6")
    key = ("方向相反", "至少一项持平", "方向一致") if chinese else ("Opposite", "At least one flat", "Same")
    # A mesh keeps individual cells vector-editable in the SVG.
    ax.pcolormesh(values, cmap=ListedColormap(colours), vmin=-1.5, vmax=1.5,
                  edgecolors="white", linewidth=0.8, shading="flat")
    ax.invert_yaxis()
    ax.set_yticks([i + 0.5 for i in range(len(names))], names)
    _time_ticks(ax, labels, cells=True)
    if len(labels) <= 60:
        # Shape reinforces color when printed in grayscale.
        for y, row in enumerate(values):
            for x, value in enumerate(row):
                if value != 1:
                    ax.text(x + 0.5, y + 0.5, "×" if value < 0 else "=",
                            color="white", weight="bold", va="center", ha="center")
    ax.set_xlabel("区间末年" if chinese else "End year")
    ax.legend(handles=[Patch(facecolor=c, label=t) for c, t in zip(colours, key)],
              loc="lower left", bbox_to_anchor=(0, 1), ncols=3, frameon=False)


def render(chart: dict) -> dict[str, bytes]:
    """Write nothing to disk. Identical inputs in one environment yield identical bytes."""
    values = _values(chart)
    try:
        import matplotlib as mpl
        from matplotlib import font_manager
        from matplotlib.figure import Figure
    except ImportError as exc:
        raise ValueError("绘图需要 Matplotlib，请运行 python -m pip install 'matplotlib>=3.7'。") from exc

    kind = chart["id"]
    available = {font.name for font in font_manager.fontManager.ttflist}
    chinese = next((name for name in _CJK if name in available), "")
    families = ["DejaVu Sans"] + ([chinese] if chinese else [])
    rows = len(values)
    height = 4.7
    if kind == "contribution":
        rows = len(chart["labels"])
        height = max(3.4, 1.0 + rows * 0.48)
    elif kind == "agreement":
        height = max(2.8, 1.6 + rows * 0.48)
    if rows > 120:
        raise ValueError("图中分项或版本过多，请分组绘制。")
    labels = [_label(text, chinese, f"#{i}", 26 if kind == "contribution" else 8)
              for i, text in enumerate(chart["labels"], 1)]
    names = [_label(s.get("name"), chinese, f"Series {i}", 24)
             for i, s in enumerate(chart["series"], 1)]
    unit = _label(chart.get("unit"), chinese, "Units", 26)

    # Never interpret labels from a CSV as TeX or MathText expressions.
    style = {"font.family": families, "font.size": 11, "text.usetex": False,
             "text.parse_math": False, "text.color": _INK, "axes.labelcolor": _INK,
             "xtick.color": _INK, "ytick.color": _INK, "axes.axisbelow": True,
             "svg.hashsalt": "ai-prompts-writing", "svg.fonttype": "path",
             "savefig.transparent": False, "figure.facecolor": "white", "axes.facecolor": "white"}
    with _LOCK, mpl.rc_context(style):
        figure = Figure(figsize=(10, height), layout="constrained")
        ax = figure.subplots()
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=7)
        if kind == "trend":
            _trend(ax, labels, names, values, unit)
        elif kind == "contribution":
            _contribution(ax, labels, values[0], unit)
        else:
            _agreement(ax, labels, names, values, chinese)
        output = {}
        for ext, metadata in (("png", {"Software": "AI-prompts-writing"}),
                              ("svg", {"Creator": "AI-prompts-writing", "Date": None})):
            with BytesIO() as stream:
                figure.savefig(stream, format=ext, dpi=180, metadata=metadata)
                output[ext] = stream.getvalue()
        return output
