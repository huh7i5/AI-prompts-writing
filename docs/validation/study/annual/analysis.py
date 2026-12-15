"""Recalculate the China–US CO₂ study and verify the manuscript tables offline."""

import argparse
import csv
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from itertools import groupby
from pathlib import Path


HERE = Path(__file__).resolve().parent
# OWID snapshot year: (extract, last paired observation, extract SHA-256, upstream SHA-256).
SNAPSHOTS = {
    2024: ("2024.csv", 2022,
           "87da7a1e9e61b72eac1dbf7899438604cb19159c76ebd417452179ac5a9d02a7",
           "c9b39344e0ba887d9cd5ef6007f5777e057d81c55262c0f9c00f06d540e7643a"),
    2025: ("2025.csv", 2023,
           "3baa07789cfd09d48b888712a2651320dccab80a092ba27b268e7aa1bfe75390",
           "9501abc1aef9dee1811199c9229dab7204e65d6164f6d1b3697574c3884df0f8"),
    2026: ("annual.csv", 2024,
           "c2d7b20f3569a8eb654e6ba6b5b44e2ea233ffe13ffb7ae2a09e3b40661b9e4e",
           "300fb68fe6b0d514ed7f5cf773df77d7e24a495438d84b76e2f39eba1584a0f7"),
}
HEADERS = (
    "| 年份 | 领土差额 T | 消费差额 C | 净调整额之差 B | 绝对差距变化 A |",
    "| 比较期间 | 领土差额变化 ΔT | 净调整额之差变化 ΔB | 消费差额变化 ΔC |",
    "| OWID 存档年份 | T 首次为正 | C 首次为正 | A 首次为负 | 2007 年 A | 2008 年 A |",
    "| 窗口 | T 均值首次为正 | C 均值首次为正 | 按均值计算的 A 首次为负 | 2007 年按均值计算的 A | 2007 年各年 A 的均值 |",
)


def derive(china_t, china_c, usa_t, usa_c):
    t, c = china_t - usa_t, china_c - usa_c
    return dict(china_t=china_t, china_c=china_c, usa_t=usa_t, usa_c=usa_c,
                T=t, C=c, B=t - c, A=abs(c) - abs(t),
                china_net=china_c - china_t, usa_net=usa_c - usa_t)


def verify_hash(path, expected):
    if sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"{path}: SHA-256 mismatch")


def read_extract(version):
    name, last, digest, _ = SNAPSHOTS[version]
    path = HERE / name
    verify_hash(path, digest)
    with path.open(encoding="utf-8", newline="") as stream:
        records = list(csv.DictReader(stream))
    if [int(row["year"]) for row in records] != list(range(1990, last + 1)):
        raise ValueError(f"{name}: expected one row per year, 1990–{last}, in order")
    rows = {}
    for row in records:
        year = int(row.pop("year"))
        values = {k: Decimal(v) for k, v in row.items()}
        if values != derive(*(values[k] for k in ("china_t", "china_c", "usa_t", "usa_c"))):
            raise ValueError(f"{name}: inconsistent arithmetic in {year}")
        rows[year] = values
    return rows


def paired_rows(path, years, *, original=False):
    """Pair all complete country-years and reject gaps, extras and duplicates."""
    observations = {}
    countries = {"CHN": "China", "USA": "United States"}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            code = row["iso_code"]
            if not original and (code not in countries or not row["co2"] or not row["consumption_co2"]):
                continue
            key = code, int(row["year"])
            if key in observations or row["country"] != countries.get(code):
                raise ValueError(f"{path}: duplicate or inconsistent country-year {key}")
            observations[key] = Decimal(row["co2"]), Decimal(row["consumption_co2"])
    if observations.keys() != {(code, y) for code in countries for y in years}:
        raise ValueError(f"{path}: unexpected country-year coverage")
    return {y: derive(*observations["CHN", y], *observations["USA", y]) for y in years}


def datasets(sources=None):
    sources = sources or {}
    rows = {v: read_extract(v) for v in SNAPSHOTS}
    for version, source in sources.items():
        if version not in SNAPSHOTS:
            raise ValueError(f"Unknown OWID snapshot {version}")
        path = Path(source)
        verify_hash(path, SNAPSHOTS[version][3])
        if paired_rows(path, rows[version]) != rows[version]:
            raise ValueError(f"{version}: extract differs from upstream source")
    years = (2000, 2010, 2022)
    sample = paired_rows(HERE.parent / "observations.csv", years, original=True)
    if sample != {y: rows[2026][y] for y in years}:
        raise ValueError("observations.csv: original six records differ from annual.csv")
    return rows


def crossings(rows):
    """First strictly positive T and C, and first strictly negative A."""
    return (next(y for y, row in rows.items() if row["T"] > 0),
            next(y for y, row in rows.items() if row["C"] > 0),
            next(y for y, row in rows.items() if row["A"] < 0))


def centered(rows, width):
    half = width // 2
    result = {}
    for y in range(min(rows) + half, max(rows) - half + 1):
        window = range(y - half, y + half + 1)
        t, c, mean_a = (sum(rows[i][key] for i in window) / width for key in "TCA")
        result[y] = dict(T=t, C=c, A=abs(c) - abs(t), mean_a=mean_a)
    return result


def line(*cells):
    return "| " + " | ".join(f"{v:.3f}" if isinstance(v, Decimal) else str(v)
                              for v in cells) + " |"


def tables(sources=None) -> list[str]:
    """Return the four Markdown table bodies, without headers or trailing newlines."""
    data = datasets(sources)
    rows = data[2026]
    selected = (2000, 2005, 2006, 2007, 2008, 2009, 2010, 2022, 2024)
    periods = ((2007, 2008), (2008, 2009), (2010, 2022), (2020, 2021), (2023, 2024))
    levels = [line(y, *(rows[y][k] for k in "TCBA")) for y in selected]
    changes = [line(f"{a}—{b}", *(rows[b][k] - rows[a][k] for k in "TBC")) for a, b in periods]
    versions, windows = [], []
    for version, series in data.items():
        common = {y: series[y] for y in range(1990, 2023)}
        versions.append(line(version, *crossings(common), common[2007]["A"], common[2008]["A"]))
    for label, width in (("年度", 1), ("三年", 3), ("五年", 5)):
        series = centered(rows, width)
        windows.append(line(label, *crossings(series), series[2007]["A"], series[2007]["mean_a"]))
    return ["\n".join(group) for group in (levels, changes, versions, windows)]


def check(sources=None):
    expected = tables(sources)
    paper = (HERE.parent / "04_drafts" / "revised.md").read_text(encoding="utf-8")
    groups = groupby(paper.splitlines(), key=lambda line: line.startswith("|"))
    found = [list(lines) for is_table, lines in groups if is_table]
    if len(found) != len(expected):
        raise ValueError(f"revised.md: expected four tables, found {len(found)}")
    for number, (block, header, body) in enumerate(zip(found, HEADERS, expected), start=1):
        separator = "| --- |" + " ---: |" * (header.count("|") - 2)
        if block != [header, separator, *body.splitlines()]:
            raise ValueError(f"revised.md: table {number} differs from the recalculation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check all four tables (default)")
    parser.add_argument("--source", action="append", default=[], metavar="YEAR=PATH",
                        help="Also verify an original OWID snapshot (repeatable)")
    args = parser.parse_args()
    sources = {}
    for item in args.source:
        version, _, path = item.partition("=")
        if version not in ("2024", "2025", "2026") or not path or int(version) in sources:
            parser.error(f"Expected one YEAR=PATH per snapshot, got {item!r}")
        sources[int(version)] = Path(path)
    try:
        check(sources)
    except (OSError, ValueError, InvalidOperation, KeyError) as exc:
        parser.error(str(exc))
    print(f"Verified 3 extracts, 6 original records, 4 tables, {len(sources)} upstream files.")


if __name__ == "__main__":
    main()
