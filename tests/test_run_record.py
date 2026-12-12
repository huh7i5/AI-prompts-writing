import hashlib
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from harness.run_record import save_checked_run
from harness.tools import WorkspaceSandboxError


class RunRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name) / "paper"

    def save(self, output, gate):
        return save_checked_run(
            self.workspace, task_id="6.2", output=output, source="unpublished source text",
            model="writer", gate=gate, best_round=1, rolled_back=False,
            rounds=[{"round": 1, "model": "writer", "gate": gate, "prompt": "private prompt"}],
        )

    def test_concurrent_runs_have_separate_receipts(self):
        outputs = ["中文结果\n" + str(i) for i in range(6)]
        gate = {"status": "PASS", "blocker_count": 0, "warn_count": 0}
        with ThreadPoolExecutor(max_workers=4) as pool:
            receipts = list(pool.map(lambda output: self.save(output, gate), outputs))
        self.assertEqual(len({r["run_id"] for r in receipts}), len(outputs))
        runs = self.workspace / ".harness" / "runs"
        self.assertEqual({p.name for p in runs.iterdir()}, {r["run_id"] for r in receipts})
        for output, receipt in zip(outputs, receipts):
            draft = (self.workspace / receipt["draft_rel_path"]).read_bytes()
            report = json.loads((self.workspace / receipt["report_rel_path"]).read_bytes())
            self.assertEqual(draft, output.encode("utf-8"))
            self.assertEqual(report["draft_sha256"], hashlib.sha256(draft).hexdigest())
            self.assertEqual(report["source_sha256"], hashlib.sha256(b"unpublished source text").hexdigest())
            self.assertEqual(report["gate"]["status"], "PASS")
            self.assertEqual(report["rounds"][0]["gate"], report["gate"])

    def test_serializes_only_gate_counters_and_codes(self):
        gate = {
            "status": "BLOCKED", "raw": {"api_key": "private key"}, "blocker_count": 1, "warn_count": 0,
            "findings": [{"code": "TABLE_VALUE_CHANGED", "message": "private row text"}],
            "table_fidelity": {"source_tables": 2, "compared_cells": 18, "row": "private row text"},
        }
        receipt = self.save("revised paragraph", gate)
        raw = (self.workspace / receipt["report_rel_path"]).read_text(encoding="utf-8")
        self.assertNotRegex(raw, r"private|unpublished source text|revised paragraph|api_key")
        selected = json.loads(raw)["gate"]
        self.assertEqual(selected["finding_codes"], ["TABLE_VALUE_CHANGED"])
        self.assertEqual(selected["table_fidelity"], {"source_tables": 2, "compared_cells": 18})
        self.assertEqual(selected["blocker_count"], 1)

    def test_disabled_checks_are_recorded_as_skipped(self):
        receipt = self.save("unchecked", {"status": "SKIPPED"})
        report = json.loads((self.workspace / receipt["report_rel_path"]).read_bytes())
        self.assertEqual(report["gate"]["status"], "SKIPPED")
        self.assertEqual(report["rounds"][0]["gate"]["status"], "SKIPPED")

    def test_failed_publish_leaves_no_partial_record(self):
        with patch.object(Path, "rename", side_effect=OSError("publish failed")):
            with self.assertRaises(OSError):
                self.save("partial", {"status": "PASS"})
        self.assertEqual(list((self.workspace / ".harness" / "runs").iterdir()), [])

    def test_record_directory_must_stay_inside_workspace(self):
        self.workspace.mkdir()
        external = Path(self.tmp.name) / "external"
        external.mkdir()
        link = self.workspace / ".harness"
        try:
            link.symlink_to(external, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                raise
            # A Windows directory junction exercises realpath without symlink permissions.
            import _winapi
            _winapi.CreateJunction(str(external), str(link))
        with self.assertRaises(WorkspaceSandboxError):
            self.save("draft", {"status": "PASS"})
        self.assertEqual(list(external.iterdir()), [])
