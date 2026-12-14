"""The reviewer sees one manuscript. The offline verifier never needs a model."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from harness import paper_review as reviewer
from harness import paper_report as report
from harness.paper_bench import load, schedule, write_paper

USAGE = {"input_tokens": 10, "output_tokens": 4, "cached_input_tokens": 2}
REVIEW = dict(support=2, logic=1, contribution=2, style=1, errors=[],
              strength="研究问题明确。", revision="补交原始数据。")


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runs = Path(temp.name) / "runs"
        self.prompts = Path(temp.name) / "prompts"
        self.job = next(schedule())
        self.folder = self.runs / self.job[0]
        with contextlib.redirect_stdout(io.StringIO()):
            write_paper(self.job, self.runs, call=lambda *_: ("样稿正文。", USAGE))

    def review(self, raw=json.dumps(REVIEW)):
        call = Mock(return_value=(raw, USAGE))
        with contextlib.redirect_stdout(io.StringIO()):
            reviewer.review_one(self.folder, call)
        return call.call_args.args[0]

    def test_anonymous_single_review_and_offline_replay(self):
        prompt = self.review()
        for token in ("样稿正文。", "核对答案", "617.67"):
            self.assertIn(token, prompt)
        for token in ("direct", "harness", "carbon-1", "input_tokens", "best_round", "prompt_sha256"):
            self.assertNotIn(token, prompt)
        with self.assertRaises(FileExistsError):
            self.review()
        with contextlib.redirect_stdout(io.StringIO()):
            report.replay(self.job, self.runs, self.prompts)
        row = report.inspect(self.job, self.runs, self.prompts)
        self.assertEqual(row["usage"], USAGE)
        self.assertEqual(row["ratings"]["logic"], 1)
        self.assertEqual(row["score"]["table_correct"], 0)
        (self.folder / "round-1.md").write_text("另一篇稿件", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "draft changed"):
            report.inspect(self.job, self.runs, self.prompts)

    def test_invalid_reviews_are_preserved_without_resampling(self):
        for change in ({"support": 3}, {"logic": True}, {"errors": [dict(quote="无依据")]},
                       {"strength": ""}, {"unexpected": "key"}):
            with self.assertRaisesRegex(ValueError, "invalid_review"):
                reviewer.validate({**REVIEW, **change})
        with self.assertRaises(ValueError):
            self.review("invalid json")
        self.assertIn("failure", load(self.folder / "review.json"))
        self.assertTrue((self.folder / "unparsed-review.txt").exists())

    def test_corrupted_input_never_goes_to_reviewer(self):
        (self.folder / "round-1.md").write_text("被调换的稿件。", encoding="utf-8")
        call = Mock()
        with self.assertRaisesRegex(ValueError, "draft_changed"):
            reviewer.review_one(self.folder, call)
        call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
