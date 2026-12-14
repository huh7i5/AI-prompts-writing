"""Offline checks for resumable studies, stored model responses and input boundaries."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from harness.reading import sha
from harness.study_session import Session, encode, project_inputs


PROJECT = {"idea": "私有研究题目", "materials": {"p1": {"title": "实验记录", "text": "未刊原文"}}}
CSV = "样本,差异\n甲,2\n"


def respond(prompt, model):
    return "正文", dict(model=model, prompt_sha256=sha(prompt), response_sha256=sha("正文"))


class StudySessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "study"
        self.invoke = Mock(side_effect=respond)

    def session(self, **options):
        args = dict(root=self.root, project=PROJECT, csv=CSV, author="writer", reviewer="reader",
                    invoke=self.invoke)
        return Session(**{**args, **options})

    def test_resume_after_interruption_only_requests_the_missing_stage(self):
        session = self.session()
        first = session.call("draft", "私有提示", "writer")
        self.invoke.side_effect = TimeoutError("私有服务诊断")
        with self.assertRaises(TimeoutError):
            session.call("check", "复核", "reader")
        self.assertFalse((self.root / "calls/check.json").exists())
        self.invoke.reset_mock(side_effect=True)
        self.invoke.side_effect = respond
        resumed = self.session()
        self.assertEqual(first, resumed.call("draft", "私有提示", "writer"))
        resumed.reader("check")("复核", "reader")
        self.invoke.assert_called_once_with("复核", "reader")
        self.assertEqual(set(resumed.receipts), {"draft", "check"})
        saved = "".join(p.read_text(encoding="utf-8") for p in self.root.rglob("*.json"))
        for private in ("私有提示", "未刊原文", "私有研究题目", "私有服务诊断", "样本", str(self.root)):
            self.assertNotIn(private, saved)

    def test_manifest_rejects_input_model_and_mode_changes(self):
        self.session()
        for option in [dict(project=dict(PROJECT, idea="另一题")), dict(csv=CSV + "乙,3\n"),
                       dict(author="other"), dict(reviewer="other"), dict(online_search=True),
                       dict(archive=self.base / "archive"), dict(reviewer=" WRITER ")]:
            with self.subTest(option=option), self.assertRaises(ValueError):
                self.session(**option)
        self.invoke.assert_not_called()

    def test_offline_replay_refuses_missing_mismatched_or_tampered_turns(self):
        expected = self.session().call("draft", "写作", "writer")
        self.invoke.reset_mock()
        replay = self.session(root=self.base / "replay", archive=self.root)
        self.assertEqual(replay.call("draft", "写作", "writer"), expected)
        with self.assertRaises(FileNotFoundError):
            replay.call("missing", "写作", "writer")
        for prompt, model in [("写作", "other"), ("不同任务", "writer")]:
            with self.assertRaises(ValueError):
                replay.call("draft", prompt, model)
        file = self.root / "calls/draft.json"
        record = json.loads(file.read_bytes())
        file.write_bytes(encode(dict(record, text="另一稿")))
        for session in [replay, self.session()]:
            with self.assertRaises(ValueError):
                session.call("draft", "写作", "writer")
        self.invoke.assert_not_called()

    def test_no_overwrite_or_escape(self):
        prior = self.base / "paper.md"
        prior.write_bytes(b"original")
        with self.assertRaises(ValueError):
            self.session(root=self.base)
        session = self.session()
        session.keep("04_drafts/paper.md", "正文")
        session.keep("04_drafts/paper.md", "正文")
        for name in ("04_drafts/paper.md", "../paper.md", self.base / "new.md"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                session.keep(name, "覆盖")
        self.assertEqual(prior.read_bytes(), b"original")
        self.assertFalse((self.base / "new.md").exists())
        self.assertEqual((self.root / "04_drafts/paper.md").read_bytes(), encode("正文"))

    def test_project_validation_and_csv_scope(self):
        self.root.mkdir()
        path = self.root / "project.json"
        (self.root / "data.csv").write_bytes(CSV.encode("utf-8-sig"))
        (self.base / "other.csv").write_bytes(CSV.encode())
        good = dict(PROJECT, analysis={"csv": "data.csv"})
        path.write_bytes(encode(good))
        self.assertEqual(project_inputs(path), (good, CSV))
        invalid = [dict(idea=" "), dict(extra="unknown"), dict(analysis=[]), dict(feedback=None),
                   dict(materials=[]), dict(materials={"bad id": PROJECT["materials"]["p1"]}),
                   dict(materials={"p1": {"title": "未完成"}})]
        invalid.extend(dict(analysis={"csv": name}) for name in
                       ("../other.csv", str(self.root / "data.csv"), "project.json", "data.csv:alt"))
        for change in invalid:
            path.write_bytes(encode({**PROJECT, **change}))
            with self.subTest(change=change), self.assertRaises(ValueError):
                project_inputs(path)


if __name__ == "__main__":
    unittest.main()
