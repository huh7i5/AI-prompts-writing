"""Research plots are optional. Local figures must survive chapter assembly."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

from harness import study_figures
from harness.chapters import ChapterFlow
from harness.tools import WorkspaceSandboxError


def chart(kind, values):
    return dict(id=kind, unit="Mt CO₂", labels=["2019", "2020", "2021"],
                series=[dict(name=f"Measure {i}", values=row) for i, row in enumerate(values)])


class ChartValidationTests(unittest.TestCase):
    def test_reject_inconsistent_shapes_nonfinite_values_and_unknown_codes(self):
        for spec in (chart("other", [[0, 1, 2]]), chart("trend", [[1, 2, 3]]),
                     chart("contribution", [[1, 2]]), chart("agreement", [[0, 1, 2]]),
                     chart("agreement", [[True, 0, 1]]), chart("contribution", [["NaN", 2, 3]]),
                     chart("contribution", [[1, "-Infinity", 3]])):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                study_figures.render(spec)


@unittest.skipUnless(importlib.util.find_spec("matplotlib"), "optional research plots need Matplotlib")
class PlotTests(unittest.TestCase):
    def test_three_distinct_figures_reproduce_vector_and_bitmap_bytes(self):
        for spec in (chart("trend", [[1, 2, -1], [0, 1, 2]]),
                     chart("contribution", [["-3.75", "0", "4.012"]]),
                     chart("agreement", [[-1, 1, 0], [-1, 1, 1]])):
            with self.subTest(kind=spec["id"]):
                images = study_figures.render(spec)
                self.assertEqual(set(images), {"png", "svg"})
                self.assertTrue(images["png"].startswith(b"\x89PNG\r\n\x1a\n"))
                svg = ElementTree.fromstring(images["svg"])
                self.assertTrue(svg.tag.endswith("}svg"))
                self.assertFalse(svg.findall(".//{*}image"))
                self.assertEqual(images, study_figures.render(spec))

    def test_missing_chinese_font_long_labels_and_literal_math(self):
        import matplotlib as mpl
        spec = chart("contribution", [[1, -2, 3]])
        spec["labels"] = ["年度平均", r"$\unknown{x}$", "<script>error</script>" * 10]
        with patch.object(study_figures, "_CJK", ()), mpl.rc_context({"text.parse_math": True}):
            svg = ElementTree.fromstring(study_figures.render(spec)["svg"])
            self.assertFalse(svg.findall(".//{*}script"))
            self.assertTrue(mpl.rcParams["text.parse_math"])


class FigureExportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.draft = self.root / "04_drafts/paper.md"
        self.draft.parent.mkdir()
        self.figures = self.root / "annual"
        self.figures.mkdir()
        self.flow = ChapterFlow(self.root)

    def test_both_sibling_svgs_relocated_and_tracked_after_export(self):
        source = Path(__file__).resolve().parents[1] / "docs/validation/study/annual"
        names = ["gap.svg", "switch.svg"]
        self.draft.write_text("# 年度记录\n\n## 引言\n\n概况。\n\n" +
                              "\n\n".join(f"![图](../annual/{name})" for name in names),
                              encoding="utf-8")
        self.assertEqual(self.flow.status()["chapters"][0]["status"], "missing")
        for name in names:
            (self.figures / name).write_bytes((source / name).read_bytes())
        state = self.flow.resume()
        self.assertTrue(state["can_export"], state)
        out = self.flow.step("export", version=state["version"])
        draft = self.root / out["export_path"]
        body = draft.read_text(encoding="utf-8")
        copies = list((draft.parent / "figures").glob("*.svg"))
        self.assertCountEqual([p.read_bytes() for p in copies], [(source / n).read_bytes() for n in names])
        for image in copies:
            self.assertIn(f"](figures/{image.name})", body)
        self.assertNotIn("../annual", body)
        (self.figures / names[0]).write_bytes(b"changed")
        updated = self.flow.status()
        self.assertEqual(updated["chapters"][0]["status"], "stale")
        self.assertFalse(updated["can_export"])

    def test_relative_escape_and_ambiguous_parent_are_rejected(self):
        for ref in ("../../outside.svg", "unknown/../picture.svg", "/absolute.svg"):
            self.draft.write_text(f"## 说明\n\n![图]({ref})\n", encoding="utf-8")
            with self.subTest(ref=ref), self.assertRaises(WorkspaceSandboxError):
                self.flow.status()

    def test_a_workspace_symlink_or_junction_is_not_a_valid_figure_alias(self):
        target = self.figures / "target.svg"
        target.write_bytes(b"existing")
        alias = self.root / "alias"
        if os.name == "nt":
            # A directory junction needs no developer-mode symlink privilege.
            import _winapi
            _winapi.CreateJunction(str(self.figures), str(alias))
        else:
            alias.symlink_to(self.figures, target_is_directory=True)
        self.draft.write_text("## 说明\n\n![图](../alias/target.svg)\n", encoding="utf-8")
        with self.assertRaises(WorkspaceSandboxError):
            self.flow.status()


if __name__ == "__main__":
    unittest.main()
