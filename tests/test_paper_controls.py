"""Offline controls for the paper-bench protocol, independent of generated papers."""
import json
import unittest
from unittest.mock import patch

from harness.paper_controls import CASES, WorkspaceToolRuntime, _samples, run_controls


class PaperControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = run_controls()

    def test_single_edits_leave_answer_keys_intact(self):
        for case, old, new in [
            ("carbon", "| 2000 | -2360.20 |", "| 2000 | 2360.20 |"),
            ("speeches", "| B1 | [@bush2006] |", "| B1 | [@carter1977] |"),
        ]:
            with self.subTest(case=case):
                source = (CASES / case / "truth.json").read_text(encoding="utf-8")
                truth = json.loads(source)
                brief = (CASES / case / "brief.md").read_text(encoding="utf-8")
                samples = _samples(case, truth, brief)
                self.assertEqual(truth, json.loads(source))
                self.assertEqual(samples["clean"].count(old), 1)
                self.assertEqual(samples["table_error"], samples["clean"].replace(old, new))
                unknown = samples["unknown_citation"]
                self.assertEqual(unknown.replace(" [@unregistered]", ""), samples["clean"])
                self.assertEqual(unknown.split("## 结果")[0].count("[@unregistered]"), 1)

    def test_gate_and_scorer_are_reported_separately(self):
        self.assertEqual(set(self.results), {"carbon", "speeches"})
        for case, cells, refs in [("carbon", 12, 3), ("speeches", 4, 2)]:
            variants = self.results[case]
            self.assertEqual(set(variants), {"clean", "table_error", "unknown_citation"})
            for variant, result in variants.items():
                with self.subTest(case=case, variant=variant):
                    table_error = variant == "table_error"
                    unknown = variant == "unknown_citation"
                    self.assertEqual(result["gate"], {
                        "status": "BLOCKED" if unknown else "PASS",
                        "codes": ["UNREGISTERED_DRAFT_CITATION"] if unknown else [],
                    })
                    checks = result["score"]
                    self.assertEqual(checks["table_total"], cells)
                    self.assertEqual(checks["table_correct"], cells - int(table_error))
                    self.assertEqual(checks["table_ok"], not table_error)
                    self.assertEqual(checks["references_total"], refs)
                    self.assertEqual(checks["references_correct"], refs)
                    self.assertEqual(checks["references_ok"], not unknown)
                    self.assertEqual(checks["unknown_keys"], ["unregistered"] if unknown else [])
                    self.assertEqual(len(checks["issues"]), int(variant != "clean"))

    def test_repeated_run_uses_registered_keys_and_same_draft_mode(self):
        gate = WorkspaceToolRuntime.gate_draft_style
        workspaces = []

        def check_call(runtime, text, *, mode, section):
            self.assertEqual((mode, section), ("draft", "general"))
            case = "carbon" if "领土差" in text else "speeches"
            truth = json.loads((CASES / case / "truth.json").read_text(encoding="utf-8"))
            path = runtime.workspace / "01_literature" / "02_literature_ledger.json"
            entries = json.loads(path.read_text(encoding="utf-8"))["entries"]
            self.assertEqual(entries, [{"ref_id": key, "verification_status": "PRIMARY_SOURCE_VERIFIED"}
                                       for key in truth["refs"]])
            workspaces.append(runtime.workspace)
            return gate(runtime, text, mode=mode, section=section)

        with patch.object(WorkspaceToolRuntime, "gate_draft_style", check_call):
            repeated = run_controls()
        self.assertEqual(len(workspaces), 6)
        self.assertFalse(any(path.exists() for path in workspaces))
        self.assertEqual(json.loads(json.dumps(repeated)), self.results)

    def test_gate_failure_is_not_a_miss_or_a_public_diagnostic(self):
        error = {"status": "ERROR", "error": "private diagnostic"}
        with patch.object(WorkspaceToolRuntime, "gate_draft_style", return_value=error):
            with self.assertRaises(RuntimeError) as caught:
                run_controls()
        self.assertNotIn("private diagnostic", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
