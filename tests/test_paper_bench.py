"""Offline paper runs with synthetic Codex events and the real local draft gate."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from harness import paper_bench as bench


DIRECT = ("carbon-1-direct", "carbon", "direct", 1)
HARNESS = ("carbon-1-harness", "carbon", "harness", 1)
USAGE = {"input_tokens": 120, "cached_input_tokens": 80, "output_tokens": 24}
COMPLETE = {"type": "turn.completed", "usage": USAGE}


def message(text, **fields):
    return {"type": "item.completed", "item": {"type": "agent_message", "text": text, **fields}}


def cli_output(*events):
    return "\n".join(json.dumps(event, ensure_ascii=False) for event in events).encode()


class PaperBenchTests(unittest.TestCase):
    def run_job(self, job, call):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name)
        with redirect_stdout(io.StringIO()):
            result = bench.write_paper(job, out, model="offline", call=call)
        folder = out / job[0]
        self.assertEqual(json.loads((folder / "record.json").read_bytes()), result)
        return result, folder

    def assert_failed_without_draft(self, call, code):
        result, folder = self.run_job(DIRECT, call)
        call.assert_called_once()
        self.assertEqual(result["failure"], code)
        self.assertNotIn("private-", json.dumps(result))
        self.assertNotIn("best_round", result)
        self.assertEqual(result["turns"], [])
        self.assertEqual(list(folder.iterdir()), [folder / "record.json"])

    def test_six_pairs_cover_both_cases_and_alternate_starting_arm(self):
        jobs = list(bench.schedule())
        self.assertEqual(len(jobs), 12)
        self.assertEqual(len({job[0] for job in jobs}), 12)
        self.assertEqual([(case, trial) for _, case, _, trial in jobs[::2]],
                         [(case, trial) for trial in (1, 2, 3) for case in ("carbon", "speeches")])
        self.assertEqual([job[2] for job in jobs[::2]],
                         ["direct", "harness", "harness", "direct", "direct", "harness"])
        for left, right in zip(jobs[::2], jobs[1::2]):
            self.assertEqual((left[1], left[3]), (right[1], right[3]))
            self.assertCountEqual((left[2], right[2]), ("direct", "harness"))

    def test_direct_saves_only_final_message_and_metering(self):
        events = cli_output(
            {"type": "thread.started", "thread_id": "private-thread"},
            {"type": "item.completed", "item": {"type": "reasoning", "text": "private-reasoning"}},
            message("private-progress", phase="commentary"),
            message("  最终稿。\n", phase="final_answer"),
            {"type": "turn.completed", "usage": dict(USAGE, account="private-account")},
        )
        call = Mock(side_effect=lambda *_: bench.parse_turn(events))
        result, folder = self.run_job(DIRECT, call)
        common, _ = bench.common_request("carbon")
        call.assert_called_once_with(bench.PREFIX + common, "offline")
        self.assertEqual(result["common_sha256"], bench.sha(common))
        self.assertEqual(result["best_round"], 1)
        self.assertEqual(result["gates"], [])
        turn, = result["turns"]
        self.assertEqual(turn["usage"], USAGE)
        self.assertEqual(turn["prompt_sha256"], bench.sha(bench.PREFIX + common))
        self.assertEqual(turn["output_sha256"], bench.sha("最终稿。"))
        self.assertEqual((folder / turn["file"]).read_text(encoding="utf-8"), "最终稿。\n")
        self.assertCountEqual((p.name for p in folder.iterdir()), ("round-1.md", "record.json"))
        self.assertNotIn("private-", json.dumps(result))
        self.assertNotIn(common.splitlines()[0], json.dumps(result, ensure_ascii=False))

    def test_cache_metering_is_optional(self):
        usage = {"input_tokens": 50, "output_tokens": 15}
        events = cli_output(message("稿件"), {"type": "turn.completed", "usage": usage})
        self.assertEqual(bench.parse_turn(events), ("稿件", usage))

    def test_invalid_usage_is_rejected_before_writing(self):
        final = message("稿件")
        with self.assertRaisesRegex(ValueError, "incomplete_turn"):
            bench.parse_turn(cli_output(final, {"type": "turn.completed"}))
        for usage in (None, {}, {"cached_input_tokens": 5}, {"input_tokens": 5},
                      {"output_tokens": 5}, dict(USAGE, output_tokens=-1),
                      dict(USAGE, cached_input_tokens=True), dict(USAGE, input_tokens=1.5)):
            with self.subTest(usage=usage):
                with self.assertRaisesRegex(ValueError, "incomplete_turn"):
                    bench.parse_turn(cli_output(final, {"type": "turn.completed", "usage": usage}))
                self.assert_failed_without_draft(Mock(return_value=("稿件", usage)), "incomplete_turn")

    def test_invalid_turns_leave_a_failure_record_without_a_draft(self):
        final = message("不能选用的稿件")
        tool = {"type": "item.started", "item": {"type": "command_execution"}}
        for code, events in [
            ("unexpected_tool", [tool, final, COMPLETE]),
            ("provider_failure", [final, {"type": "turn.failed", "message": "private-log"}]),
            ("provider_failure", [{"type": "error", "message": "private-log"}]),
            ("incomplete_turn", [final]),
            ("incomplete_turn", [final, {"type": "turn.completed", "usage": {}}]),
            ("incomplete_turn", [message("  "), COMPLETE]),
            ("incomplete_turn", [message(None), COMPLETE]),
            ("incomplete_turn", [{"type": "item.completed", "item": {"type": "agent_message"}}, COMPLETE]),
            ("incomplete_turn", [message("progress", phase="commentary"), COMPLETE]),
            ("incomplete_turn", [final, final, COMPLETE]),
        ]:
            with self.subTest(events=events):
                call = Mock(side_effect=lambda *_, data=cli_output(*events): bench.parse_turn(data))
                self.assert_failed_without_draft(call, code)

    def test_missing_cli_is_recorded_without_launching_a_process(self):
        with patch("harness.readonly_model.shutil.which", return_value=None), patch.object(bench.subprocess, "run") as run:
            self.assert_failed_without_draft(Mock(side_effect=bench.call_codex), "cli_unavailable")
            run.assert_not_called()

    def test_unregistered_citation_triggers_one_repair_and_selects_fixed_draft(self):
        draft = "数据来自全球碳预算 [@invented]。"
        fixed = draft.replace("invented", "gcp2026")
        call = Mock(side_effect=[(draft, USAGE), (fixed, USAGE)])
        result, folder = self.run_job(HARNESS, call)
        initial, retry = call.call_args_list
        common, _ = bench.common_request("carbon")
        self.assertEqual(result["common_sha256"], bench.sha(common))
        self.assertIn(common, initial.args[0])
        self.assertIn("【阶段 05 初稿】", initial.args[0])
        self.assertEqual((initial.args[1], retry.args[1]), ("offline", "offline"))
        self.assertIn(draft, retry.args[0])
        self.assertIn("UNREGISTERED_DRAFT_CITATION", retry.args[0])
        first, second = result["gates"]
        self.assertEqual((first["status"], first["will_auto_fix"]), ("BLOCKED", True))
        self.assertEqual(first["findings"][0]["code"], "UNREGISTERED_DRAFT_CITATION")
        self.assertEqual((second["status"], second["will_auto_fix"]), ("PASS", False))
        self.assertEqual(result["best_round"], 2)
        self.assertFalse(result["rolled_back"])
        self.assertEqual([turn["usage"] for turn in result["turns"]], [USAGE, USAGE])
        self.assertEqual([bench.read(folder / t["file"]) for t in result["turns"]], [draft, fixed])

    def test_failed_repair_preserves_first_attempt_without_selecting_it(self):
        call = Mock(side_effect=[("原稿 [@invented]。", USAGE), ValueError("private-error")])
        result, folder = self.run_job(HARNESS, call)
        self.assertEqual(call.call_count, 2)
        self.assertIn("failure", result)
        self.assertNotIn("private-error", json.dumps(result))
        self.assertNotIn("best_round", result)
        self.assertEqual([turn["file"] for turn in result["turns"]], ["round-1.md"])
        self.assertCountEqual((p.name for p in folder.iterdir()), ("round-1.md", "record.json"))

    def test_worse_repair_rolls_back_without_a_third_call(self):
        job = ("speeches-1-harness", "speeches", "harness", 1)
        first = "卡特谈到节能 [@carter1977]，另见 [@gcp2026]。"
        second = first + "另见 [@invented]。"
        call = Mock(side_effect=[(first, USAGE), (second, USAGE)])
        result, _ = self.run_job(job, call)
        self.assertEqual(call.call_count, 2)
        self.assertEqual([gate["blocker_count"] for gate in result["gates"]], [1, 2])
        self.assertEqual([gate["will_auto_fix"] for gate in result["gates"]], [True, False])
        self.assertTrue(result["rolled_back"])
        self.assertEqual(result["best_round"], 1)


if __name__ == "__main__":
    unittest.main()
