"""Rebuild emissions.csv locally from the three OWID snapshots, with no network calls."""
import argparse
import csv
import hashlib
import io
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "annual"))
from analysis import SNAPSHOTS, datasets  # noqa: E402


COLUMNS = ("iso_code", "year", "co2", "consumption_co2", "coal_co2", "oil_co2",
           "cement_co2", "other_industry_co2", "gas_co2", "flaring_co2")


def extract(files):
    # Reuse the pinned hashes and country-year checks of the published study.
    samples = datasets(files)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=("edition", *COLUMNS), lineterminator="\n")
    writer.writeheader()
    for year in sorted(SNAPSHOTS):
        with files[year].open(encoding="utf-8-sig", newline="") as stream:
            rows = [row for row in csv.DictReader(stream) if row["iso_code"] in {"CHN", "USA"}
                    and int(row["year"]) in samples[year]]
        for row in sorted(rows, key=lambda r: (int(r["year"]), r["iso_code"])):
            writer.writerow({"edition": year, **{k: row[k] for k in COLUMNS}})
    return out.getvalue().encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs=3, type=Path, help="OWID 2024, 2025 and 2026 in that order")
    parser.add_argument("--out", type=Path, help="Write a new CSV instead of checking the supplied extract")
    args = parser.parse_args()
    payload = extract(dict(zip(sorted(SNAPSHOTS), args.files)))
    if args.out:
        with args.out.open("xb") as stream:
            stream.write(payload)
    elif (HERE / "emissions.csv").read_bytes() != payload:
        parser.error("The extract does not match the three source files.")
    print(len(payload.splitlines()) - 1, "observations", hashlib.sha256(payload).hexdigest())
