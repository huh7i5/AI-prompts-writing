"""Offline checks for Station 01 indexing, explicit review and local evidence retrieval."""
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import evidence
from harness.config import REPO_ROOT
from harness.tools import WorkspaceToolRuntime


STATION = REPO_ROOT / ".agents/skills/paper-topic-literature"
INDEXER = STATION / "scripts/fulltext_indexer.py"
GATE = STATION / "scripts/lit_gate_check.py"


def cli(*args, script=INDEXER, code=0):
    result = subprocess.run([sys.executable, "-B", str(script), *map(str, args)],
                            capture_output=True, text=True, encoding="utf-8")
    if result.returncode != code:
        raise AssertionError(result.stdout + result.stderr)
    return json.loads(result.stdout)


def simple_pdf(text):
    """A one-page, uncompressed PDF readable by all four extraction paths."""
    stream = f"BT /F1 12 Tf 32 200 Td ({text}) Tj ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    body = "%PDF-1.4\n"
    offsets = "0000000000 65535 f \n"
    for n, obj in enumerate(objects, 1):
        offsets += f"{len(body):010} 00000 n \n"
        body += f"{n} 0 obj\n{obj}\nendobj\n"
    return (body + f"xref\n0 6\n{offsets}trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n{len(body)}\n%%EOF\n").encode()


class FulltextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.runtime = WorkspaceToolRuntime(self.root)
        self.path = self.root / evidence.INDEX
        self.docs = self.path.parent / "pdfs"
        self.docs.mkdir(parents=True)
        self.ledger = self.root / evidence.LITERATURE
        self.paper = self.docs / "abc.md"
        self.entry = {"ref_id": "abc", "title": "Original study", "verification_status": "API_VERIFIED",
                      "reading_depth": "ABSTRACT_READ"}

    def index(self, *entries):
        if entries:
            self.ledger.write_text(json.dumps({"entries": entries}), encoding="utf-8")
        return cli("index", "--input", self.docs, "--out-jsonl", self.path, "--ledger", self.ledger)

    def entries(self):
        return json.loads(self.ledger.read_bytes())["entries"]

    def search(self, query, *extra, code=0):
        return cli("search", "--index", self.path, "--query", query, *extra, code=code)

    def record(self, hit, code=0):
        return cli("record-read", "--index", self.path, "--ledger", self.ledger, "--actor", "Review A",
                   "--ref-id", "abc", "--chunk-id", hit["chunk_id"], code=code)

    def test_same_name_pdf_and_explicit_selection(self):
        for directory in ("a", "b"):
            folder = self.docs / directory
            folder.mkdir()
            (folder / "abc.pdf").write_bytes(simple_pdf("Original passage one."))
        self.index(self.entry)
        self.assertEqual(self.entries()[0]["fulltext_index"]["status"], "AMBIGUOUS")
        rows = [json.loads(line) for line in self.path.read_bytes().splitlines()]
        self.assertEqual(len(rows), 2)
        self.assertIsNone(rows[0]["ref_id"])
        self.assertEqual(rows[0]["doc_sha256"], rows[1]["doc_sha256"])
        self.assertNotEqual(rows[0]["chunk_id"], rows[1]["chunk_id"])
        self.index(dict(self.entry, fulltext_path="b/abc.pdf"))
        hit, = self.search("passage", "--file-filter", "b/abc.pdf")["top_hits"]
        self.assertEqual(hit["ref_id"], "abc")
        self.assertEqual(hit["file_path"], "pdfs/b/abc.pdf")
        for k in ("doc_sha256", "chunk_sha256", "chunk_id", "index_version", "relative_path",
                  "extractor_backend", "page", "para", "anchor"):
            self.assertEqual(hit[k], rows[1][k])
        self.assertIn("b/abc.pdf", hit["anchor"])
        self.assertEqual(hit["page"], None if hit["extractor_backend"] == "stdlib-pdf" else 1)

    def test_fallback_does_not_fabricate_page_and_scans_are_flagged(self):
        spec = importlib.util.spec_from_file_location("station_indexer", INDEXER)
        indexer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(indexer)
        path = self.docs / "abc.pdf"
        with (patch.object(indexer, "_extract_pdf_pages_pymupdf", side_effect=ValueError),
              patch.object(indexer, "_extract_pdf_pages_pypdf", return_value=(None, None)),
              patch.object(indexer, "_extract_pdf_pages_pdftotext", return_value=(None, None))):
            path.write_bytes(simple_pdf("Original passage."))
            doc, rows = indexer._index_document(path, self.docs, self.path.parent)
            self.assertEqual(doc["extractor_backend"], "stdlib-pdf")
            self.assertIsNone(rows[0]["page"])
            self.assertNotIn("p.1", rows[0]["anchor"])
            path.write_bytes(simple_pdf(""))
            doc, rows = indexer._index_document(path, self.docs, self.path.parent)
            self.assertEqual(doc["status"], "NEEDS_OCR_OR_PDF_BACKEND")
            self.assertFalse(rows)

    def test_no_implicit_upgrade_review_history_and_replacement(self):
        self.paper.write_text("# Evidence\n" + "Original sentence. " * 12, encoding="utf-8")
        self.index(self.entry)
        self.assertEqual(self.entries()[0]["reading_depth"], "ABSTRACT_READ")
        hit, = self.search("Original")["top_hits"]
        self.assertEqual(hit["section"], "Evidence")
        self.assertIsNone(hit["page"])
        self.assertNotIn("p.1", hit["anchor"])
        self.assertEqual(hit["doc_sha256"], hashlib.sha256(self.paper.read_bytes()).hexdigest())
        self.assertEqual(hit["chunk_sha256"], hashlib.sha256(hit["excerpt"].encode()).hexdigest())
        self.record(hit)
        self.index()
        entry, = self.entries()
        self.assertEqual(entry["reading_depth"], "FULLTEXT_READ")
        self.assertFalse(entry["needs_recheck"])
        record, = entry["reading_records"]
        self.assertEqual(record["actor"], "Review A")
        self.assertTrue(record["recorded_at"])
        self.assertEqual(record["chunk_id"], hit["chunk_id"])
        self.paper.write_text("Original sentence. Corrected version.", encoding="utf-8")
        self.assertTrue(self.search("Original")["top_hits"][0]["needs_recheck"])
        self.record(hit, code=1)
        self.assertEqual(entry, self.entries()[0])
        self.index()
        changed = self.search("Original")["top_hits"][0]
        self.assertNotEqual(changed["chunk_id"], hit["chunk_id"])
        self.assertTrue(self.entries()[0]["needs_recheck"])
        self.record(changed)
        self.assertEqual(self.entries()[0]["reading_records"][0], record)
        self.assertEqual(len(self.entries()[0]["reading_records"]), 2)

    def test_title_doi_and_partial_ref_id_do_not_establish_identity(self):
        citation = dict(self.entry, title="Results from the original study", doi="10.5555/example")
        reviewed = dict(self.entry, ref_id="online", url="https://example.org/summary", read_locator="Table 3",
                        verification_status="PRIMARY_SOURCE_VERIFIED", reading_depth="FULLTEXT_READ")
        (self.docs / "abc_followup.md").write_text(
            f"{citation['title']} ({citation['doi']}). " + "Later work cited these results. " * 6,
            encoding="utf-8")
        self.index(citation, reviewed)
        self.assertEqual(self.entries(), [citation, reviewed])
        self.assertIsNone(self.search("Later work")["top_hits"][0]["ref_id"])

    def test_legacy_index_and_ledger_keep_original_reading_and_warn(self):
        self.path.write_text(json.dumps({"file_name": "abc.pdf", "chunk_id": "abc_p1_para1",
                                         "file_path": str(self.paper), "page": 1, "para": 1,
                                         "anchor": "[abc.pdf, p.1, para.1]", "text": "Original sentence."}),
                             encoding="utf-8")
        hit, = self.search("Original")["top_hits"]
        self.assertTrue(hit["needs_recheck"])
        self.assertIsNone(hit["file_path"])
        self.assertIsNone(hit["page"])
        self.assertEqual(hit["chunk_id"], "abc_p1_para1")
        self.paper.write_text("Original sentence.", encoding="utf-8")
        legacy = dict(self.entry, reading_depth="FULLTEXT_READ", fulltext_file="abc.md", fulltext_chunks_count=58)
        self.index(legacy)
        entry, = self.entries()
        self.assertTrue(entry["needs_recheck"])
        for key, value in legacy.items():
            self.assertEqual(entry[key], value)
        draft = self.root / "draft.md"
        draft.write_text("Original sentence [@abc].", encoding="utf-8")
        report = cli("--draft", draft, "--ledger", self.ledger, script=GATE)
        self.assertIn("READING_RECHECK_REQUIRED", {f["code"] for f in report["findings"]})

    def test_failed_extraction_malformed_index_and_no_hits_are_distinct(self):
        self.assertEqual(self.search("test", code=1)["status"], "MISSING_INDEX")
        self.assertEqual(self.runtime.search_fulltext("test")["status"], "MISSING_INDEX")
        self.paper.write_bytes(b"\xff")
        self.assertEqual(self.index(self.entry)["documents"][0]["status"], "ERROR")
        self.assertEqual(self.search("test", code=1)["status"], "ERROR")
        self.paper.write_text("短句。\f\f有结果。", encoding="utf-8")
        self.index()
        self.assertEqual(self.search("结果")["top_hits"][0]["page"], 3)
        self.assertEqual(self.search("absent")["status"], "NO_MATCH")
        self.assertEqual(self.runtime.search_fulltext("absent")["status"], "NO_MATCH")
        self.path.write_text(self.path.read_text(encoding="utf-8").replace("结果", "篡改"), encoding="utf-8")
        self.assertEqual(self.search("篡改", code=1)["status"], "ERROR")
        self.path.write_text("{", encoding="utf-8")
        self.assertEqual(self.search("test", code=1)["status"], "ERROR")
        self.assertEqual(self.runtime.search_fulltext("test")["status"], "ERROR")

    def test_index_to_harness_draft_audit_and_stale_source(self):
        self.paper.write_text("--- Page 4 ---\nAn original sentence.\n\nOther findings.", encoding="utf-8")
        self.index(self.entry)
        hit, = self.search("original")["top_hits"]
        self.record(hit)
        for subject in ("draft", "source"):
            with self.subTest(subject=subject):
                packet = evidence.build(self.runtime, "An original sentence [@abc].", "test", subject=subject)
                row, = packet["links"]
                self.assertEqual(row["sources"][0]["quote"], "An original sentence.")
                self.assertEqual(row["sources"][0]["id"], hit["chunk_id"])
                self.assertEqual(row["sources"][0]["location"], "[abc.md, p.4, para.1]")
                self.assertEqual(row["status"], "supports")
        self.paper.write_text("Correction.", encoding="utf-8")
        row, = evidence.build(self.runtime, "An original sentence [@abc].", "test")["links"]
        self.assertEqual(row["status"], "stale")

    def test_schema_accepts_primary_source_and_curated_review_date(self):
        schema = json.loads((STATION / "templates/02_literature_ledger.schema.json").read_bytes())
        example = json.loads((REPO_ROOT / "docs/examples/capital-bikeshare/sources.json").read_bytes())
        self.assertTrue(set(schema["required"]) <= example.keys())
        self.assertTrue(any(set(rule["required"]) <= example.keys() for rule in schema["anyOf"]))
        fields = schema["properties"]["entries"]["items"]["properties"]
        self.assertIn("read_locator", fields)
        for entry in example["entries"]:
            self.assertIn(entry["verification_status"], fields["verification_status"]["enum"])


if __name__ == "__main__":
    unittest.main()
