"""Offline integration tests of study preparation, writing and figure delivery."""
import importlib.util
import io
import json
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from harness import study, study_assets
from harness.reading import parse, read


PROJECT = study.DEMO / "research/project.json"
HAS_PANEL = importlib.util.find_spec("pandas") is not None
HAS_PLOTS = all(importlib.util.find_spec(p) for p in ("matplotlib", "markdown_it"))
with_plots = unittest.skipUnless(HAS_PANEL and HAS_PLOTS, "Install requirements-research.txt for figure tests")


class ResearchFlowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.workspace = self.root / "work"

    def cli(self, mode="--prepare", project=PROJECT):
        argv = ["study", "--workspace", str(self.workspace), "--project", str(project), mode]
        with patch("sys.argv", argv), redirect_stdout(io.StringIO()):
            study.main()

    def assert_bundle(self, name):
        self.assertEqual(study_assets.verify(self.workspace), 3)
        with zipfile.ZipFile(self.workspace / study_assets.PACKAGE) as archive:
            self.assertEqual(archive.read(name), (self.workspace / "04_drafts" / name).read_bytes())
            for key in ("trend", "contribution", "agreement"):
                self.assertIn(f"](figures/{key}.png)", archive.read(name).decode())
                for ext in ("svg", "png"):
                    path = f"figures/{key}.{ext}"
                    self.assertEqual(archive.read(path), (self.workspace / "04_drafts" / path).read_bytes())
            self.assertNotIn("emissions.csv", archive.namelist())
            self.assertNotIn("project.json", archive.namelist())

    @with_plots
    def test_offline_prepare_and_repeat(self):
        with patch.object(study.Session, "call", side_effect=AssertionError("unexpected model")), \
                patch.object(study, "discover", side_effect=AssertionError("network discovery")):
            self.cli()
            self.assert_bundle("results.md")
            self.assertFalse((self.workspace / "04_drafts/paper.md").exists())
            package = self.workspace / study_assets.PACKAGE
            original = package.read_bytes()
            self.cli()
            self.assertEqual(package.read_bytes(), original)

    @with_plots
    def test_hidden_plots_and_altered_offline_preview_fail_delivery(self):
        self.cli()
        text = read(self.workspace / "04_drafts/results.md")
        for start, end in (("<!--", "-->"), ("~~~", "~~~")):
            hidden = text.replace("![图 1]", start + "\n![图 1]") + "\n" + end
            self.assertTrue(study_assets.check_figures(self.workspace, hidden))
        preview = self.workspace / study_assets.PREVIEW
        page = preview.read_text(encoding="utf-8")
        self.assertEqual(page.count('src="data:image/png;base64,'), 3)
        self.assertNotIn("<script", page)
        self.assertEqual(page.count("<table>"), 3)
        preview.write_text("damaged", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "预览"):
            study_assets.verify(self.workspace)

    @unittest.skipUnless(HAS_PANEL, "Install pandas to check the panel sample")
    def test_missing_parts_suggests_candidate_columns_without_claiming_evidence(self):
        data = parse(read(PROJECT))
        del data["analysis"]["components"]
        data["materials"] = {}
        data["questions"] = [dict(id="q", question="分项来自哪里？", requires=["components"])]
        project = self.root / "panel.json"
        project.write_text(json.dumps(data), encoding="utf8")
        name = data["analysis"]["csv"]
        (self.root / name).write_bytes((PROJECT.parent / name).read_bytes())
        with self.assertRaises(SystemExit):
            self.cli(project=project)
        report = read(self.workspace / "README.md")
        self.assertIn("coal_co2", report)
        self.assertIn("196", report)
        self.assertNotIn("原文。", report)
        self.assertFalse((self.workspace / "04_drafts").exists())

    def test_missing_required_analysis_blocks_before_draft_without_optional_packages(self):
        data = parse(read(PROJECT))
        del data["analysis"]
        path = self.root / "no-data.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        with patch.object(study.Session, "call", side_effect=AssertionError("model called")), \
                self.assertRaises(SystemExit) as stopped:
            self.cli(project=path)
        self.assertEqual(stopped.exception.code, 2)
        report = parse(read(self.workspace / "02_evidence/readiness.json"))
        self.assertEqual(report["status"], "NEEDS_EVIDENCE")
        self.assertTrue(report["gaps"])
        self.assertFalse((self.workspace / "04_drafts").exists())
        self.assertFalse((self.workspace / study_assets.PACKAGE).exists())

    @unittest.skipUnless(HAS_PANEL, "Install pandas to check the panel sample")
    def test_missing_source_blocks_live_drafting_even_when_analysis_succeeds(self):
        data = parse(read(PROJECT))
        del data["materials"]["editions"]
        path = self.root / "missing.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        name = data["analysis"]["csv"]
        (self.root / name).write_bytes((PROJECT.parent / name).read_bytes())
        with patch.object(study.Session, "call", side_effect=self.answer) as calls, \
                self.assertRaises(SystemExit) as stopped:
            self.cli("--live", path)
        self.assertEqual(stopped.exception.code, 2)
        self.assertNotIn("03-draft", [call.args[0] for call in calls.call_args_list])
        report = parse(read(self.workspace / "02_evidence/readiness.json"))
        self.assertEqual([q["id"] for q in report["questions"] if q["gaps"]], ["Q3"])
        self.assertFalse((self.workspace / study_assets.PACKAGE).exists())

    def answer(self, name, prompt, model):
        if name == "01-topic":
            return json.dumps({key: "中美排放" for key in (
                "question", "query", "counter", "search", "alternative", "limits")}), {}
        if name == "02-design":
            return "比较两种排放核算口径。", {}
        if name in ("03-draft", "05-revision"):
            for pair in ("236.826 到 -1242.743", "204.946 到 -1243.083", "125.198 到 -1321.333"):
                self.assertIn(pair, prompt, f"{name} 缺少历版数据 {pair}")
            title = parse(read(PROJECT))["materials"]["gcp"]["title"]
            marker = study_assets.MARKER if name == "03-draft" else ""
            # The revision deliberately omits the marker to test the fallback.
            paper = ("# 中美排放\n## 摘要\n比较两种核算。\n## 引言\n排放可按消费地核算 [@gcp]。\n"
                     f"## 材料与方法\n按年比较。\n## 结果\n差额有变化。\n{marker}\n## 讨论\n考虑版本。\n"
                     f"## 结论\n比较需说明口径。\n## 参考文献\n[@gcp] {title}")
            if name == "05-revision":
                paper = paper.replace("考虑版本。", "使用共同观察期。") + "\n<!-- RESPONSE -->\n补充说明。"
            return paper, {}
        if name.endswith("-reader"):
            return json.dumps(dict(findings=[], challenge="是否可复算？", strength="列有两种口径。")), {}
        items = parse(prompt.split(study.meaning.INSTRUCTION)[1])["sentences"]
        return json.dumps([dict(id=row["id"], relation="other", quote="", reason="模拟答复。")
                           for row in items]), {}

    @with_plots
    def test_mock_live_manuscript_and_revision_include_exactly_one_copy(self):
        with patch.object(study.Session, "call", side_effect=self.answer):
            self.cli("--live")
        drafts = self.workspace / "04_drafts"
        for name in ("initial.md", "revised.md", "paper.md"):
            text = read(drafts / name)
            self.assertNotIn(study_assets.MARKER, text)
            section = text.split("## 结果")[1].split("## 讨论")[0]
            self.assertEqual(section.count("](figures/"), 3)
            self.assertEqual(section.count("| 471.178 |"), 1)
        self.assertIn("使用共同观察期。", read(drafts / "paper.md"))
        self.assert_bundle("paper.md")

    @with_plots
    def test_modified_table_figure_and_archive_are_each_rejected(self):
        self.cli()
        path = self.workspace / "04_drafts/results.md"
        original = path.read_bytes()
        self.assertIn(b"471.178", original)
        path.write_bytes(original.replace(b"471.178", b"-471.178"))
        with self.assertRaisesRegex(ValueError, "471.178"):
            study_assets.verify(self.workspace)
        path.write_bytes(original)
        figure = self.workspace / "04_drafts/figures/trend.svg"
        image = figure.read_bytes()
        figure.write_bytes(b"wrong image")
        with self.assertRaisesRegex(ValueError, "trend.svg"):
            study_assets.verify(self.workspace)
        figure.write_bytes(image)
        self.assert_bundle("results.md")
        with zipfile.ZipFile(self.workspace / study_assets.PACKAGE, "a") as archive:
            archive.writestr("extra.png", b"unexpected")
        with self.assertRaises(ValueError):
            study_assets.verify(self.workspace)
