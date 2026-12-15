"""Render the two manuscript figures directly from annual.csv (stdlib only)."""

import argparse
import csv
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape


HERE = Path(__file__).resolve().parent
INK, MUTED, GRID = "#1B3245", "#41596B", "#D8E1E7"
TERRITORY, CONSUMPTION = "#155988", "#B8491B"
SMALLER, LARGER = "#00756D", "#A55013"


class Figure:
    def __init__(self, height, title, description):
        self.items = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{height}" '
            f'viewBox="0 0 960 {height}" role="img" aria-labelledby="title desc">',
            f'<title id="title">{escape(title)}</title>',
            f'<desc id="desc">{escape(description)}</desc>',
            '<rect width="100%" height="100%" fill="white"/>',
            '<g font-family="Arial, Microsoft YaHei, PingFang SC, Noto Sans CJK SC, sans-serif" '
            'font-size="19">',
        ]

    def label(self, x, y, text, anchor="middle", color=MUTED, weight=400):
        self.items.append(
            f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="{anchor}" fill="{color}" '
            f'font-weight="{weight}">{escape(str(text))}</text>'
        )

    def line(self, points, color=GRID, width=1, dashed=False):
        coords = " ".join(f"{x:.2f},{y:.2f}" for x, y in points)
        dash = ' stroke-dasharray="11 7"' if dashed else ""
        self.items.append(
            f'<polyline points="{coords}" stroke="{color}" stroke-width="{width}" '
            f'stroke-linejoin="round" fill="none"{dash}/>'
        )

    def rect(self, x, y, width, height, color):
        self.items.append(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{width:.2f}" '
            f'height="{height:.2f}" fill="{color}"/>'
        )

    def svg(self):
        return "\n".join(self.items + ["</g>", "</svg>", ""]).encode("utf-8")


def gap_chart(rows):
    positive = {k: min(y for y, r in rows.items() if r[k] > 0) for k in ("T", "C")}
    opposite = [y for y, r in rows.items() if r["T"] * r["C"] < 0]
    if positive != {"T": 2006, "C": 2009} or opposite != [2006, 2007, 2008]:
        raise ValueError("The crossover years changed. Review the figure annotations.")

    fig = Figure(
        470, "1990—2024 年中美二氧化碳排放量有向差",
        "中国减美国。领土口径下首次转正的是 2006 年，消费口径下是 2009 年。"
        "阴影标出两种口径排序相反的三个年份。",
    )

    def x(year):
        return 84 + (year - 1990) * 828 / 34

    def y(value):
        return 310 - float(value) * 0.03

    fig.label(25, 35, "有向差（中国减美国，Mt CO₂）", "start", INK)
    for left, name, color, dashed in (
        (582, "领土口径 T", TERRITORY, False),
        (766, "消费口径 C", CONSUMPTION, True),
    ):
        fig.line([(left, 28), (left + 47, 28)], color, 4, dashed)
        fig.label(left + 57, 35, name, "start", color, 600)

    fig.rect(x(2005.5), 70, x(2008.5) - x(2005.5), 347, "#E9EFF4")
    for val in range(-2000, 8001, 2000):
        fig.line([(84, y(val)), (912, y(val))], MUTED if val == 0 else GRID, 2 if val == 0 else 1)
        fig.label(70, y(val) + 6, str(val).replace("-", "−"), "end")
    for year in (1990, 1995, 2000, 2005, 2010, 2015, 2020, 2024):
        fig.line([(x(year), 417), (x(year), 424)], MUTED)
        fig.label(x(year), 448, year)
    fig.label(x(2007), 95, "2006—2008 年", color=INK, weight=600)
    fig.label(x(2007), 119, "两种口径排序相反")
    fig.label(98, 295, "中国较高", "start")
    fig.label(98, 337, "美国较高", "start")

    for key, color in (("T", TERRITORY), ("C", CONSUMPTION)):
        fig.line([(x(year), y(row[key])) for year, row in rows.items()], color, 3.6, key == "C")
        year = positive[key]
        px, py = x(year), y(rows[year][key])
        if key == "T":
            fig.line([(px, py), (444, 262), (420, 262)], color, 1.6)
            fig.label(411, 268, f"{year} 年 T 首次转正", "end", color, 600)
        else:
            fig.line([(px, py), (578, 346), (602, 346)], color, 1.6)
            fig.label(611, 352, f"{year} 年 C 首次转正", "start", color, 600)
        fig.items.append(
            f'<circle cx="{px:.2f}" cy="{py:.2f}" r="6.5" fill="{color}" '
            'stroke="white" stroke-width="2"/>'
        )
    return fig.svg()


def switch_chart(rows):
    changes = {year: rows[year]["A"] for year in range(2005, 2010)}
    fig = Figure(
        422, "2005—2009 年改用消费口径后中美排放量绝对差的变化",
        "正值表示差距扩大，负值表示差距缩小。各年的变化量（Mt CO₂）为"
        + "，".join(f"{year} 年 {a:+.3f}" for year, a in changes.items()) + "。",
    )
    zero, scale = 498, 0.17
    fig.label(25, 36, "绝对差变化量 A = |C| − |T|（Mt CO₂）", "start", INK)
    fig.label(zero - 170, 76, "← 差距缩小", color=SMALLER, weight=600)
    fig.label(zero + 170, 76, "差距扩大 →", color=LARGER, weight=600)
    for tick in range(-2000, 2001, 1000):
        pos = zero + tick * scale
        fig.line([(pos, 91), (pos, 372)], MUTED if tick == 0 else GRID, 2 if tick == 0 else 1)
        fig.label(pos, 400, str(tick).replace("-", "−"))
    for i, (year, change) in enumerate(changes.items()):
        mid = 119 + i * 56
        end = zero + float(change) * scale
        direction = 1 if change > 0 else -1
        color = LARGER if change > 0 else SMALLER
        fig.label(85, mid + 7, year, "end", INK)
        fig.rect(min(zero, end), mid - 14, abs(end - zero), 28, color)
        # Knock out gridlines under the numeric labels.
        fig.rect(end + 5 if change > 0 else end - 108, mid - 13, 103, 26, "white")
        fig.label(
            end + 11 * direction, mid + 7, f"{change:+.3f}".replace("-", "−"),
            "start" if change > 0 else "end", color, 600,
        )
    return fig.svg()


def render(path=HERE / "annual.csv"):
    """Return a filename-to-UTF-8-bytes mapping, without writing any files."""
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        records = list(csv.DictReader(stream))
    if [int(row["year"]) for row in records] != list(range(1990, 2025)):
        raise ValueError("Expected exactly one row per year from 1990 to 2024, in order.")
    rows = {}
    for row in records:
        year = int(row["year"])
        t = Decimal(row["china_t"]) - Decimal(row["usa_t"])
        c = Decimal(row["china_c"]) - Decimal(row["usa_c"])
        rows[year] = {"T": t, "C": c, "A": abs(c) - abs(t)}
        for key, value in rows[year].items():
            if Decimal(row[key]) != value:
                raise ValueError(f"{year}: inconsistent {key} in annual.csv")
    return {"gap.svg": gap_chart(rows), "switch.svg": switch_chart(rows)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify exact bytes without writing")
    args = parser.parse_args()
    for filename, data in render().items():
        output = HERE / filename
        if args.check:
            if not output.exists() or output.read_bytes() != data:
                raise SystemExit(f"Missing or outdated: {filename}")
            print(f"Verified {filename}")
        else:
            output.write_bytes(data)
            print(f"Wrote {filename}")
