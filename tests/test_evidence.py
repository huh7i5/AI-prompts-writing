import hashlib
import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from harness import evidence as ev, evidence_store as store
from harness.config import ProviderConfig
from harness.orchestrator import WritingHarnessOrchestrator
from harness.retrieval import PassageIndex, compare
from harness.review_packet import questions, annotate
from harness.run_record import save_checked_run
from harness.server import HarnessHTTPServer
from harness.tools import WorkspaceToolRuntime
from scripts.build_evidence_example import prepare


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.rt = WorkspaceToolRuntime(self.root)
        self.sample = prepare(self.root, "test-time")
        self.run = store.list_runs(self.rt)[0]["run_id"]
        self.draft = (self.root / "04_drafts/paper.md").read_text(encoding="utf-8")

    def save(self, text, task="6.2", subject=""):
        record = save_checked_run(self.root, task_id=task, output=text, source=subject, gate={"status": "PASS"},
                                  model="test", best_round=1, rolled_back=False, rounds=[], previous_run_id=self.run)
        return store.load(self.rt, record["run_id"])

    def test_numeric_and_survey_controls(self):
        first, survey, repeated, separate = self.sample["links"]
        self.assertEqual(first["claim_id"], separate["claim_id"])
        self.assertEqual([first["source_id"], repeated["source_id"], separate["source_id"]], ["H01", "H01", "H02"])
        self.assertEqual(first["status"], "supports")
        self.assertIn("2113.523", first["sources"][0]["calculation"]["formula"])
        self.assertEqual(survey["status"], "pending")
        for row in [first, survey]:
            changed = self.draft.replace(row["sentence"], row["example_sentence"])
            with self.subTest(sentence=row["sentence"]):
                current = self.save(changed)["links"][int(row["id"][1:])]
                self.assertEqual(current["status"], "stale")
                self.assertIn("分母", current["reason"])
                self.assertEqual(current["sentence"], row["example_sentence"])
        wrong = self.save(self.draft.replace("多 1232.3", "少 1232.3"))["links"][0]
        self.assertEqual(wrong["status"], "stale")
        self.assertEqual(wrong["sources"][0]["status"], "contradicts")
        self.assertIn("方向", wrong["reason"])
        (self.root / "01_literature/lda2012survey.txt").unlink()
        self.assertEqual(store.load(self.rt, self.run)["links"][1]["status"], "stale")

    def test_review_survives_movement_but_not_revision_or_duplicates(self):
        store.review(self.rt, self.run, "m0", dict(revision=0, action="confirmed"))
        original = self.sample["links"][0]["sentence"]
        moved = self.save("# Other section\n" + original)["links"][0]
        self.assertEqual((moved["decision"], moved["section"]), ("confirmed", "Other section"))
        ambiguous = self.save(original + "\n\n" + original)["links"][0]
        self.assertEqual(ambiguous["status"], "ambiguous")
        self.assertIsNone(ambiguous["decision"])
        altered = self.save(original.replace("725", "655"))["links"][0]
        self.assertIsNone(altered["decision"])
        self.assertEqual(1, len(altered["history"]))
        self.assertEqual(store.load(self.rt, self.run)["links"][0]["decision"], "confirmed")

    def test_change_invalidates_only_dependent_links(self):
        store.review(self.rt, self.run, "m0", dict(revision=0, action="confirmed"))
        store.review(self.rt, self.run, "m1", dict(revision=1, action="confirmed"))
        (self.root / "02_evidence/hour.csv.gz").write_bytes(b"changed")
        packet = store.load(self.rt, self.run)
        self.assertEqual(packet["links"][0]["status"], "stale")
        self.assertIsNone(packet["links"][0]["decision"])
        self.assertEqual(packet["links"][1]["decision"], "confirmed")
        with self.assertRaises(store.RevisionConflict):
            store.review(self.rt, self.run, "m0", dict(revision=2, action="confirmed"))
        directory = self.root / ".harness/runs" / self.run
        (directory / "draft.md").write_bytes(b"changed")
        with self.assertRaises(store.RevisionConflict):
            store.load(self.rt, self.run)

    def test_change_source_preserves_history_and_requires_separate_decision(self):
        mapping = json.loads((self.root / ev.MAP).read_bytes())
        first = mapping["bindings"][0]["sources"][0]
        mapping["bindings"][0]["sources"].append(dict(first, id="check", title="Second calculation"))
        (self.root / ev.MAP).write_bytes(store.encode(mapping))
        run_id = self.save(self.draft)["run_id"]
        store.review(self.rt, run_id, "m0", dict(revision=0, action="confirmed"))
        updated = store.review(self.rt, run_id, "m0", dict(revision=1, action="replace", source_id="check"))
        self.assertIsNone(updated["links"][0]["decision"])
        self.assertEqual([h["action"] for h in updated["links"][0]["history"]], ["confirmed", "replace"])
        self.assertEqual(store.load(self.rt, run_id)["links"][0]["source_id"], "check")

    def test_choose_one_occurrence_without_actually_confirming(self):
        original = self.sample["links"][0]["sentence"]
        result = self.save("# 第一章\n" + original + "\n\n## 第二章\n" + original)
        row, = result["links"]
        first, second = row["positions"]
        with self.assertRaises(ValueError):
            store.review(self.rt, result["run_id"], "m0", dict(revision=0, action="locate", start=first["start"] + 1))
        review = store.review(self.rt, result["run_id"], "m0", dict(revision=0, action="locate", start=second["start"]))
        self.assertEqual(review["links"][0]["section"], "第二章")
        self.assertEqual(review["links"][0]["status"], "supports")
        self.assertIsNone(review["links"][0]["decision"])

    def test_citations_skip_code_bibliography_and_link_definitions(self):
        text = ("正文中给出一项判断。[原文][@test]\n\n[@test]: https://example.com/test\n"
                "~~~\n示例 [@ignored]。\n~~~\n联系 example@mail.com\n## References\n[Title][@another]")
        row, = ev.build(self.rt, text, "run")["links"]
        self.assertEqual(row["sentence"], "正文中给出一项判断。[原文][@test]")
        self.assertEqual(row["claim_id"], "test")

    def test_negation_and_deletion_never_reuse_the_confirmation(self):
        store.review(self.rt, self.run, "m0", dict(revision=0, action="confirmed"))
        original = self.sample["links"][0]["sentence"]
        negated = self.save("这个说法已被否定：" + original)["links"][0]
        self.assertEqual(negated["status"], "stale")
        self.assertIsNone(negated["decision"])
        remaining = self.sample["links"][2]["sentence"]
        only, = self.save(remaining)["links"]
        self.assertEqual(only["id"], "m2")
        self.assertEqual(only["status"], "supports")
        self.assertEqual(only["history"], [])

    def test_concurrent_and_interrupted_reviews(self):
        def write():
            try:
                return store.review(self.rt, self.run, "m0", dict(revision=0, action="confirmed"))["revision"]
            except store.RevisionConflict:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual([1, None], [f.result() for f in [pool.submit(write), pool.submit(write)]])
        with patch.object(Path, "replace", side_effect=OSError("no space")), self.assertRaises(OSError):
            store.review(self.rt, self.run, "m0", dict(revision=1, action="pending"))
        row = store.load(self.rt, self.run)["links"][0]
        self.assertEqual(row["decision"], "confirmed")
        self.assertEqual(len(row["history"]), 1)
        self.assertEqual(store.review(self.rt, self.run, "m0", dict(revision=1, action="pending"))["revision"], 2)

    def test_separate_audit_subject(self):
        result = self.save("No new data were added.", task="7.4", subject=self.draft)
        self.assertEqual(result["subject"], "source")
        self.assertNotEqual(result["subject_sha256"], result["draft_sha256"])
        self.assertIn("1232.3", result["links"][0]["sentence"])

    def test_metadata_old_index_and_broken_index_are_distinct(self):
        query = "Sample proportion [@lda2012survey]."
        result = ev.build(self.rt, query, "run")
        self.assertEqual(result["links"][0]["status"], "insufficient")
        self.assertEqual(self.rt.search_fulltext("abc")["status"], "MISSING_INDEX")
        index = self.root / ev.INDEX
        index.write_text("not json", encoding="utf-8")
        self.assertEqual(ev.build(self.rt, query, "run")["index_status"], "ERROR")
        self.assertEqual(self.rt.search_fulltext("abc")["status"], "ERROR")
        index.write_bytes(store.encode({"text": "Sample proportion.", "ref_id": "lda2012survey",
                                        "file_name": "2011.txt", "anchor": "2011.txt, para.1"}).replace(b"\n", b""))
        self.assertEqual(ev.build(self.rt, query, "run")["links"][0]["status"], "stale")
        self.assertEqual(self.rt.search_fulltext("nonsense")["status"], "NO_MATCH")

    def test_rollback_archives_only_selected_evidence(self):
        orch = WritingHarnessOrchestrator(self.root)
        first = self.sample["links"][0]["sentence"]
        outputs = [[{"type": "content", "delta": line}] for line in (first, first.replace("725", "655"))]
        blocked = [dict(status="BLOCKED", blocker_count=n, warn_count=0,
                        findings=[dict(severity="BLOCKER", code="BAD", message="check")] * n) for n in (1, 3)]
        with patch("harness.orchestrator.OpenAICompatClient.stream_chat", side_effect=outputs), \
                patch.object(orch.runtime, "gate_draft_style", side_effect=blocked):
            events = list(orch.run_stream(provider_cfg=ProviderConfig.from_payload({"provider": "ollama"}),
                                          assembled_prompt="校稿", task_id="6.2", source_text=first,
                                          save_to_workspace=True))
        done = events[-1]["data"]
        self.assertTrue(done["rolled_back"])
        snapshot = store.load(self.rt, done["run_id"])
        self.assertEqual(snapshot["draft_sha256"], hashlib.sha256(first.encode()).hexdigest())
        self.assertEqual(snapshot["links"][0]["sentence"], first)
        self.assertEqual(snapshot["links"][0]["status"], "supports")

    def test_private_api_by_id_only(self):
        server = HarnessHTTPServer(("127.0.0.1", 0), workspace=self.root, session_token="local")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}/api/evidence"
        def request(path, token="local", data=None):
            req = Request(base + path, headers={"X-Harness-Token": token},
                          data=None if data is None else json.dumps(data).encode())
            try:
                with urlopen(req, timeout=4) as response:
                    return response.status, json.load(response)
            except HTTPError as error:
                error.close()
                return error.code, None
        endpoint = "/" + self.run + "/m0"
        self.assertEqual(request("", token="")[0], 403)
        self.assertEqual(request(endpoint, token="wrong")[0], 403)
        self.assertEqual(request("/../00_project_spec.json")[0], 400)
        self.assertEqual(request(endpoint)[1]["source_id"], "H01")
        self.assertEqual(request(endpoint, data=dict(revision=0, action="replace", source_id="../"))[0], 400)
        self.assertEqual(request(endpoint, data=dict(revision=0, action="confirmed"))[0], 200)
        self.assertEqual(request(endpoint, data=dict(revision=0, action="confirmed"))[0], 409)
        self.assertEqual(request(endpoint)[1]["decision"], "confirmed")

    def test_search_and_literal_relation(self):
        sources = [{"text": "本次调查收回答卷 300 份。"}, {"text": "运营记录为每日租借次数。"}]
        self.assertIs(PassageIndex(sources).search("每日租借量")[0], sources[1])
        original = "The estimated share was −15%."
        self.assertEqual(compare(original, original)[0], "supports")
        self.assertEqual(compare(original.replace("−", "+"), original)[0], "contradicts")
        self.assertEqual(compare("The share was −15%.", original)[0], "pending")
        self.assertEqual(compare(original, "")[0], "insufficient")

    def test_agent_gets_only_relevant_passages_and_cannot_confirm(self):
        question, = questions(self.sample)
        self.assertNotIn("draft_sha256", question)
        self.assertNotIn("path", question["candidates"][0])
        review = dict(id=question["id"], candidate=1, relation="supports", reason="出行口径一致。")
        with self.assertRaises(ValueError):
            annotate(self.sample, [dict(review, candidate=2)])
        result = annotate(self.sample, [review])
        self.assertIn("出行口径", result["links"][1]["model_suggestion"])
        self.assertIsNone(result["links"][1]["decision"])
        self.assertEqual(result["links"][1]["status"], "pending")
        with self.assertRaises(ValueError):
            annotate(dict(self.sample, revision=1), [review])
