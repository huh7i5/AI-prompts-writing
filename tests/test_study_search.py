"""Local search and mock-only tests for optional metadata discovery."""
import json
import subprocess
import unittest
from unittest.mock import patch

from harness.study_search import discover, rank_sources


class LocalSearchTests(unittest.TestCase):
    def test_round_robin_avoids_drowning_out_the_counter_query(self):
        sources = dict(main="Benefits.\n\nBenefits of rail.\n\nBenefits of bus.",
                       alt="No difference at night.", unrelated="Nothing relevant.")
        hits = rank_sources(sources, ["benefits", "difference"], limit=2)
        self.assertEqual([h["ref_id"] for h in hits], ["main", "alt"])
        self.assertEqual(hits[1]["quote"], sources["alt"])

    def test_exact_line_offsets_preserve_newlines_and_ignore_headings(self):
        source = "# 分析结果\r\n\r\n  能源研究\r\n涉及供暖。\r\n## 解释\r\n进口总量。"
        hits = rank_sources({"abc-12": source}, ["能源研究", "进口", "进口"])
        self.assertEqual(hits, [
            {"ref_id": "abc-12", "line": 3, "quote": "能源研究\r\n涉及供暖。"},
            {"ref_id": "abc-12", "line": 6, "quote": "进口总量。"},
        ])
        self.assertTrue(all(h["quote"] in source for h in hits))
        self.assertEqual(rank_sources({"abc": source}, ["分析结果"]), [])

    def test_shared_hit_once_no_padding_and_no_service(self):
        files = {"A": "solar wind\n\nsolar potential", "B": "Storage"}
        with patch("harness.study_search.subprocess.run") as run:
            found = rank_sources(files, ["solar wind", "wind"])
            self.assertEqual({r["line"] for r in found}, {1, 3})
            self.assertEqual(len(found), 2)
            for queries in ([], [" "], ["rain"]):
                self.assertEqual(rank_sources(files, queries), [])
            self.assertEqual(rank_sources(files, ["wind"], limit=0), [])
            self.assertEqual(rank_sources({}, ["solar"]), [])
            run.assert_not_called()

    def test_invalid_ids_and_limits(self):
        for ref in ("bad space", "中文", "../private", 3, ""):
            with self.assertRaises(ValueError):
                rank_sources({ref: "solar"}, ["solar"])
        for limit in (-1, False):
            with self.assertRaises(ValueError):
                rank_sources({}, [], limit=limit)


ROW = dict(title="Study of transport", year=2024, doi=None, polarity_tag="COUNTER_OR_ALT_QUERY",
           sources_matched=["openalex", "crossref"])


def response(**kwargs):
    ledger = dict(capability_state="ONLINE_API_VERIFIED", source_diagnostics={},
                  search_protocol={"primary_query": "private-query"}, entries=[dict(ROW, url="private-url")])
    ledger.update(kwargs)
    return subprocess.CompletedProcess([], 0, json.dumps(ledger).encode(), b"private-error")


@patch("harness.study_search.subprocess.run")
class MetadataTests(unittest.TestCase):
    def test_bounded_queries_and_minimal_metadata(self, run):
        run.return_value = response()
        result = discover("private-query", "alternative")
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["candidates"], [ROW])
        self.assertNotIn("private", json.dumps(result))
        argv, = run.call_args.args
        self.assertIn("--query=private-query", argv)
        self.assertIn("--counter-query=alternative", argv)
        self.assertIn("openalex,crossref", argv)
        self.assertLessEqual(run.call_args.kwargs["timeout"], 60)
        self.assertFalse(run.call_args.kwargs.get("shell"))

    def test_empty_partial_and_failed_searches_are_different(self, run):
        for ledger, expected in [
            (response(entries=[]), "NO_MATCH"),
            (response(source_diagnostics={"crossref": "private-error"}), "PARTIAL"),
            (response(capability_state="OFFLINE_FALLBACK", entries=[]), "ERROR"),
            (response(entries=[{"title": "private"}]), "ERROR"),
            (subprocess.CompletedProcess([], 1, b"", b"private"), "ERROR"),
            (subprocess.CompletedProcess([], 0, b"not-json", b"private"), "ERROR"),
        ]:
            run.return_value = ledger
            result = discover("primary", "alternative")
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["candidates"], [ROW] if expected == "PARTIAL" else [])
            self.assertTrue(result["reason"])
            self.assertNotIn("private", json.dumps(result))

    def test_exceptions_do_not_escape_as_diagnostics(self, run):
        for exception in (OSError("private-path"), subprocess.TimeoutExpired("private-query", 55)):
            run.side_effect = exception
            result = discover("primary", "counter")
            self.assertEqual(result["status"], "ERROR")
            self.assertNotIn("private", json.dumps(result))

    def test_invalid_queries_never_launch_search(self, run):
        for q in ("", "\n", "a" * 301, None):
            with self.assertRaises(ValueError):
                discover(q, "counter")
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
