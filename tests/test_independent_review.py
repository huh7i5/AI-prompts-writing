"""Offline contract tests for anonymous, evidence-anchored review."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from harness.independent_review import main, review, review_prompt, validate
from harness.reading import sha


DRAFT = "# 车站调查\n\n## 结果\n本站完成了 45 份问卷。\n\n## 讨论\n增设座椅使满意度提高。"
MATERIAL = "车站记录显示，本站共收到 54 份问卷。未做前后对照。"
AUTHOR = "unpublished-writer-name"
READER = "independent-reader-name"
FINDING = dict(quote="本站完成了 45 份问卷。", evidence="本站共收到 54 份问卷。",
               kind="contradiction", reason="数量与登记值不一致。", revision="请核对 45 和 54。")


def answer(*findings):
    return dict(findings=list(findings), challenge="不同时段的乘客构成是否相同？",
                strength="调查地点明确。")


class IndependentReviewTests(unittest.TestCase):
    def test_anonymous_request_and_bound_receipt(self):
        submitted = answer(dict(FINDING))
        raw = json.dumps(submitted, ensure_ascii=False)
        prompt = review_prompt(DRAFT, MATERIAL)
        receipt = dict(model=READER, prompt_sha256=sha(prompt), response_sha256=sha(raw),
                       usage={"input_tokens": 56, "output_tokens": 31}, seconds=0.1)
        invoke = Mock(return_value=(raw, receipt))
        result = review(DRAFT, MATERIAL, AUTHOR, READER, invoke=invoke)
        invoke.assert_called_once_with(prompt, READER)
        for private in (AUTHOR, READER, submitted["challenge"], FINDING["revision"], "truth.json"):
            self.assertNotIn(private, prompt)
        for public in (FINDING["quote"], "增设座椅使满意度提高。", MATERIAL):
            self.assertIn(public, prompt)
        self.assertEqual(result["review"], validate(DRAFT, MATERIAL, submitted))
        self.assertEqual(result["draft_sha256"], sha(DRAFT))
        self.assertEqual(result["evidence_sha256"], sha(MATERIAL))
        self.assertEqual((result["author_model"], result["reviewer_model"]), (AUTHOR, READER))
        self.assertEqual(result["receipt"], receipt)

    def test_missing_or_same_model_fails_before_invocation(self):
        invoke = Mock()
        for author, reviewer in [("", READER), (AUTHOR, "  "), (AUTHOR, AUTHOR),
                                 ("  " + AUTHOR.upper(), AUTHOR + "\t")]:
            with self.subTest(author=author, reviewer=reviewer), self.assertRaises(ValueError):
                review(DRAFT, MATERIAL, author, reviewer, invoke=invoke)
        invoke.assert_not_called()

    def test_empty_document_is_not_reviewed(self):
        invoke = Mock()
        for draft, material in [(" ", MATERIAL), (DRAFT, "\n")]:
            with self.subTest(draft=draft), self.assertRaises(ValueError):
                review(draft, material, AUTHOR, READER, invoke=invoke)
        invoke.assert_not_called()

    def test_attach_physical_line_numbers_and_allow_missing_evidence_for_unsupported(self):
        unsupported = dict(quote="增设座椅使满意度提高。", kind="unsupported", evidence="",
                           reason="缺乏前后对照。", revision="删除因果结论。")
        findings = validate(DRAFT, MATERIAL, answer(dict(FINDING), unsupported))["findings"]
        self.assertEqual(findings, [dict(FINDING, line=4), dict(unsupported, line=7)])
        interpretation = dict(unsupported, kind="interpretation", evidence="未做前后对照。")
        self.assertEqual(validate(DRAFT, MATERIAL, answer(interpretation))["findings"][0]["line"], 7)
        self.assertEqual(validate(DRAFT, MATERIAL, answer())["findings"], [])

    def test_fabrications_reused_locations_and_linearized_ellipsis_are_rejected(self):
        for changes in (dict(quote="本站完成了 54 份问卷。"), dict(quote="本站完成"),
                        dict(quote="本站……问卷。"), dict(evidence="本站共收到 45 份问卷。"),
                        dict(kind="unsupported", evidence="没有这样的原文。"),
                        dict(evidence=""), dict(kind="interpretation", evidence="  "),
                        dict(reason="  "), dict(revision=None), dict(kind="score")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate(DRAFT, MATERIAL, answer(dict(FINDING, **changes)))
        with self.assertRaises(ValueError):
            validate(DRAFT + "\n" + FINDING["quote"], MATERIAL, answer(dict(FINDING)))
        with self.assertRaises(ValueError):
            validate(DRAFT, MATERIAL, answer(dict(FINDING), dict(FINDING, reason="同一原句重复。")))

    def test_incomplete_or_scored_reports_are_rejected(self):
        for invalid in (None, [], {"findings": []}, dict(answer(), findings={}),
                        dict(answer(), score=2), dict(answer(), strength="  "),
                        dict(answer(), challenge=""), answer(None), answer(dict(quote=FINDING["quote"]))):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate(DRAFT, MATERIAL, invalid)

    def test_at_most_six_distinct_issues(self):
        phrases = [f"本次问卷共计 {i} 份。" for i in range(7)]
        text = "\n".join(phrases)
        findings = [dict(FINDING, quote=q) for q in phrases]
        self.assertEqual(len(validate(text, MATERIAL, answer(*findings[:6]))["findings"]), 6)
        with self.assertRaises(ValueError):
            validate(text, MATERIAL, answer(*findings))

    def test_unusable_review_does_not_trigger_another_draw(self):
        for raw in ('{"findings":[],' + json.dumps(answer())[1:], "broken JSON",
                    json.dumps(answer(dict(FINDING, quote="这一句没有在稿件中出现。")))):
            invoke = Mock(return_value=(raw, {}))
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                review(DRAFT, MATERIAL, AUTHOR, READER, invoke=invoke)
            invoke.assert_called_once()

    def test_offline_request_local_import_and_retained_invalid_response(self):
        with tempfile.TemporaryDirectory() as tmp, patch("harness.independent_review.ask") as network:
            root = Path(tmp)
            draft, source, response = root / "draft.md", root / "source.md", root / "answer.json"
            draft.write_bytes(DRAFT.encode())
            source.write_bytes(MATERIAL.encode())

            def run(output, *extra):
                argv = ["review", "--draft", str(draft), "--evidence", str(source),
                        "--author-model", AUTHOR, "--reviewer-model", READER,
                        "--out", str(root / output), *extra]
                with patch.object(sys, "argv", argv), patch("builtins.print"):
                    main()

            run("packet")
            request, = (root / "packet").iterdir()
            self.assertEqual(request.read_text(encoding="utf-8").strip(), review_prompt(DRAFT, MATERIAL))
            response.write_bytes(json.dumps(answer(dict(FINDING))).encode())
            args = ["--answers", str(response), "--request", str(request)]
            run("result", *args)
            result = json.loads((root / "result/review.json").read_bytes())
            self.assertEqual(result["receipt"]["transport"], "import")
            self.assertEqual(result["receipt"]["response_sha256"], sha(response.read_text()))
            self.assertIn(FINDING["quote"], (root / "result/review.md").read_text(encoding="utf-8"))
            with self.assertRaises(FileExistsError):
                run("result", *args)
            response.write_bytes(b"broken")
            with self.assertRaises(ValueError):
                run("failure", *args)
            self.assertEqual((root / "failure/response.json").read_bytes().strip(), b"broken")
            self.assertFalse((root / "failure/review.md").exists())
            draft.write_bytes((DRAFT + "\n补充数据。").encode())
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                run("stale", *args)
            self.assertFalse((root / "stale").exists())
            network.assert_not_called()


if __name__ == "__main__":
    unittest.main()
