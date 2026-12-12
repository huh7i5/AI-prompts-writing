import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.config import ProviderConfig, REPO_ROOT
from harness.context_builder import build_workspace_context
from harness.orchestrator import WritingHarnessOrchestrator
from harness.tools import WorkspaceToolRuntime


EXAMPLE = REPO_ROOT / "docs/examples/capital-bikeshare"
ARCHIVE = REPO_ROOT / "docs/validation/runs/2026-11-25-bike-sharing/workspace"


class WorkspaceEvidenceTests(unittest.TestCase):
    def test_archived_claims_keep_text_support_scope_and_evidence_together(self):
        context = build_workspace_context(ARCHIVE)
        ledger = json.loads((ARCHIVE / "03_backbone/03_claim_ledger.json").read_text(encoding="utf-8"))
        summary = context["summary_markdown"]
        for claim in ledger["claims"]:
            self.assertIn(claim["claim_text"], summary)
            self.assertIn(claim["scope_and_limitations"], summary)
        self.assertIn("02_evidence/results.json#/groups", summary)
        self.assertIn("API_VERIFIED, ABSTRACT_READ", summary)
        self.assertEqual(context["research_paradigm"], "QUANTITATIVE")
        small = build_workspace_context(ARCHIVE, max_chars=150)["summary_markdown"]
        self.assertLessEqual(len(small), 150)
        self.assertNotIn("Claim C01", small)
        self.assertIn("omitted", small)

    def test_unverified_sources_and_legacy_claims_keep_their_status(self):
        with tempfile.TemporaryDirectory() as directory:
            ws = Path(directory)
            (ws / "01_literature").mkdir()
            (ws / "01_literature/02_literature_ledger.json").write_text(json.dumps({"entries": [
                {"ref_id": "candidate", "title": "Unconfirmed", "verification_status": "USER_UNVERIFIED"}
            ]}), encoding="utf-8")
            (ws / "03_backbone").mkdir()
            (ws / "03_backbone/03_claim_ledger.json").write_text(json.dumps({"claims": [
                {"claim_id": "old", "statement": "A legacy observation."}
            ]}), encoding="utf-8")
            summary = build_workspace_context(ws)["summary_markdown"]
            self.assertIn("A legacy observation.", summary)
            self.assertIn("Identity unconfirmed", summary)
            self.assertNotIn("Identity checked", summary)
            gate = WorkspaceToolRuntime(ws).gate_draft_style("A proposed source [@candidate].", mode="draft")
            self.assertEqual(gate["status"], "WARN")
            self.assertEqual(gate["findings"][0]["code"], "UNCONFIRMED_DRAFT_CITATION")

    def test_full_article_repair_uses_original_request_and_evidence(self):
        paper = (EXAMPLE / "paper.md").read_text(encoding="utf-8")
        wrong = paper.replace("| 两年合并 | 500/231 | −764.6 | +1019.2 |", "| 两年合并 | 500/231 | +1019.2 | −764.6 |")
        self.assertNotEqual(paper, wrong)
        task = "请校订共享单车论文，并保留各用户类别的统计口径。"
        with tempfile.TemporaryDirectory() as directory:
            ws = Path(directory)
            shutil.copy(ARCHIVE / "00_project_spec.json", ws)
            for filename, target in [("claims.json", "03_backbone/03_claim_ledger.json"),
                                     ("sources.json", "01_literature/02_literature_ledger.json")]:
                dst = ws / target
                dst.parent.mkdir()
                shutil.copy(EXAMPLE / filename, dst)
            replies = [[{"type": "content", "delta": text}] for text in [wrong, paper]]
            with patch("harness.orchestrator.OpenAICompatClient.stream_chat", side_effect=replies) as model:
                events = list(WritingHarnessOrchestrator(ws).run_stream(
                    provider_cfg=ProviderConfig.from_payload({"provider": "ollama", "model": "replay"}),
                    assembled_prompt=task, task_id="6.2", source_text=paper, save_to_workspace=True))
            reports = [ev["data"] for ev in events if ev["event"] == "gate_report"]
            self.assertEqual([report["status"] for report in reports], ["BLOCKED", "PASS"])
            for call in model.call_args_list:
                request = call.args[0][-1]["content"]
                self.assertIn(task, request)
                self.assertIn(paper.strip(), request)
                self.assertIn("day-results.json", request)
            self.assertEqual(events[-1]["event"], "done")
            done = events[-1]["data"]
            self.assertEqual(done["best_round"], 2)
            self.assertEqual((ws / done["saved_rel_path"]).read_text(encoding="utf-8"), paper.strip())
            self.assertEqual((ws / done["draft_rel_path"]).read_text(encoding="utf-8"), paper.strip())
            report = json.loads((ws / done["report_rel_path"]).read_bytes())
            self.assertEqual([r["gate"]["status"] for r in report["rounds"]], ["BLOCKED", "PASS"])
            self.assertIn("TABLE_VALUE_CHANGED", report["rounds"][0]["gate"]["finding_codes"])
            self.assertEqual(report["gate"]["table_fidelity"]["compared_cells"], 47)
