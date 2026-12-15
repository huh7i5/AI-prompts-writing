"""Check the extended emissions paper independently of the short model replay."""
import importlib.util
import re
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from harness import paper_score


STUDY = Path(__file__).resolve().parents[1] / "docs/validation/study"
ANNUAL = STUDY / "annual"
PAPER = STUDY / "04_drafts/revised.md"


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ANNUAL / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


analysis = load_script("analysis")
figures = load_script("figures")


class AnnualStudyTests(unittest.TestCase):
    def test_years_and_directions_from_national_totals(self):
        for version, data in analysis.datasets().items():
            with self.subTest(version=version):
                for year, row in data.items():
                    t = row["china_t"] - row["usa_t"]
                    c = row["china_c"] - row["usa_c"]
                    self.assertEqual((t > 0, c > 0, abs(c) < abs(t)),
                                     (year >= 2006, year >= 2009, year >= 2008))
                    self.assertEqual(t * c < 0, year in (2006, 2007, 2008))
                    self.assertGreater(t - c, 0)
                    self.assertEqual(row["usa_net"] - row["china_net"], t - c)
                # The change in the 2021 consumption gap is vintage-sensitive.
                self.assertEqual(data[2021]["C"] > data[2020]["C"], version == 2024)

    def test_order_distance_and_averaging_are_not_interchangeable(self):
        data = analysis.read_extract(2026)

        def disagree(transform):
            def change(y, key):
                return transform(data[y][key]) - transform(data[y - 1][key])
            return [y for y in range(1991, 2025) if change(y, "T") * change(y, "C") < 0]

        self.assertEqual(disagree(lambda x: x), [1992, 1994, 2021, 2024])
        self.assertEqual(disagree(abs), [1992, 1994, 2006, 2007, 2008, 2021, 2024])
        for width in (3, 5):
            windows = analysis.centered(data, width)
            self.assertEqual(analysis.crossings(windows), (2006, 2009, 2007))
            self.assertLess(windows[2007]["A"], 0)
            self.assertEqual(windows[2007]["mean_a"] > 0, width == 5)

    def test_tables_and_incorrect_numeric_edit(self):
        analysis.check()
        text = PAPER.read_text(encoding="utf-8")
        corrupted = text.replace("| 2007 | 898.552 |", "| 2007 | -898.552 |", 1)
        with patch.object(Path, "read_text", return_value=corrupted):
            with self.assertRaisesRegex(ValueError, "table 1"):
                analysis.check()

    def test_figures_and_citations(self):
        paper = PAPER.read_text(encoding="utf-8")
        body, refs = paper.split("## 参考文献")
        for name, image in figures.render().items():
            self.assertIn(f"](../annual/{name})", body)
            self.assertEqual((ANNUAL / name).read_bytes(), image)
            self.assertIsNotNone(ElementTree.fromstring(image).find("{*}desc"))
        entries = dict(re.findall(r"(?m)^(\d+)\. (.+)$", refs))
        cited = re.findall(r"\[\[(\d+)\]\]\((https://[^)]+)\)", body)
        self.assertEqual(set(entries), {n for n, _ in cited})
        for n, link in cited:
            self.assertIn(link, entries[n])
        headings, tables, prose, _, _ = paper_score._parse(paper)
        self.assertEqual([h for depth, h in headings if depth == 2], paper_score.SECTIONS)
        self.assertEqual(len(tables), 4)
        self.assertGreaterEqual(len(paper_score.HAN.findall(prose)), 5000)


if __name__ == "__main__":
    unittest.main()
