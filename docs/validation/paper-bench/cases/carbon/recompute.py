"""Reproduce the carbon comparison offline from the six OWID records."""

import argparse
import csv
import hashlib
import io
import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parent
YEARS = ("2000", "2010", "2022")
COUNTRIES = ("CHN", "USA")
HEADER = ["年份", "领土差", "消费差", "绝对差变化量", "绝对差变化率"]
SUBSET_SHA256 = "0aebee79eae5d4a07ac801c76c2a4e7dbe4c4fbe0a5fdf788eb148e7b13318ff"
SOURCE_SHA256 = "300fb68fe6b0d514ed7f5cf773df77d7e24a495438d84b76e2f39eba1584a0f7"


def extract(source):
    """Project the pinned upstream CSV onto the sampled rows and columns."""
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise SystemExit("Unexpected source file. Use the original CSV from the pinned commit.")
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, ["country", "year", "iso_code", "co2", "consumption_co2"],
                            extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
        if row["iso_code"] in COUNTRIES and row["year"] in YEARS:
            writer.writerow(row)
    return buffer.getvalue()


def compute(subset):
    readings = {}
    for row in csv.DictReader(io.StringIO(subset)):
        key = (row["year"], row["iso_code"])
        if key in readings:
            raise SystemExit(f"Duplicate observation {key}")
        readings[key] = Decimal(row["co2"]), Decimal(row["consumption_co2"])
    if set(readings) != {(year, code) for year in YEARS for code in COUNTRIES}:
        raise SystemExit("Unexpected country/year coverage")

    table = [HEADER]
    for year in YEARS:
        china_t, china_c = readings[year, "CHN"]
        usa_t, usa_c = readings[year, "USA"]
        territorial = china_t - usa_t
        consumption = china_c - usa_c
        delta = abs(consumption) - abs(territorial)
        rate = 100 * delta / abs(territorial)
        values = (territorial, consumption, delta, rate)
        table.append([year] + [str(v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                               for v in values])
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate author input and answer key")
    parser.add_argument("--source", type=Path, help="optionally compare with a local upstream CSV")
    args = parser.parse_args()
    subset = (HERE / "observations.csv").read_text(encoding="utf-8")
    if args.source and extract(args.source) != subset:
        raise SystemExit("Local subset differs from the upstream projection")
    table = compute(subset)
    if not args.check:
        print(json.dumps(table, ensure_ascii=False, indent=2))
        return

    brief = (HERE / "brief.md").read_text(encoding="utf-8")
    truth = json.loads((HERE / "truth.json").read_text(encoding="utf-8"))
    if hashlib.sha256(subset.encode()).hexdigest() != SUBSET_SHA256:
        raise SystemExit("The pinned subset has changed")
    if f"```csv\n{subset}```" not in brief or "| " + " | ".join(HEADER) + " |" not in brief:
        raise SystemExit("Author brief does not match the data or header")
    if table != truth["expected_table"]:
        raise SystemExit("Computed table does not match truth.json")
    for key, title in truth["refs"].items():
        if not any(f"[@{key}]" in line and title in line for line in brief.splitlines()):
            raise SystemExit(f"Missing citation or title for {key}")
    print("OK: 6 observations, 12 derived values, author brief and references")


if __name__ == "__main__":
    main()
