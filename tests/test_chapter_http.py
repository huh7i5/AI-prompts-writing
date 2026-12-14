"""Exercise the chapter API over loopback without a model or a persistent workspace."""
from contextlib import closing
from http.client import HTTPConnection
import json
from pathlib import Path
import tempfile
import threading
import unittest

from harness.server import HarnessHTTPServer


class ChapterHTTPTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.paper = self.root / "04_drafts/paper.md"
        self.paper.parent.mkdir()
        self.paper.write_bytes((
            "# 运营记录\n\n## 引言\n\n本文讨论工作日与周末的借车时段。\n\n"
            "## 方法\n\n按照借车时间将记录分组。\n"
        ).encode())

        server = HarnessHTTPServer(("127.0.0.1", 0), workspace=self.root, session_token="local")
        self.addCleanup(server.server_close)
        self.address = server.server_address
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def request(self, path="/api/chapters", *, body=None, token="local", expected=200):
        headers = {"X-Harness-Token": token} if token is not None else {}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body, ensure_ascii=False).encode()
        with closing(HTTPConnection(*self.address, timeout=5)) as conn:
            conn.request("GET" if body is None else "POST", path, data, headers)
            with conn.getresponse() as response:
                raw = response.read()
                self.assertEqual(response.status, expected, raw[:500])
                if expected == 200 and path.startswith("/api/artifacts/"):
                    return raw
                self.assertEqual(response.headers.get_content_type(), "application/json")
                payload = json.loads(raw)
                if expected != 200:
                    self.assertTrue(payload["error"])
                return payload

    def test_read_and_check_require_the_session_header(self):
        state = self.request()
        check = dict(action="check", chapter_id=state["chapters"][0]["id"], version=state["version"])
        for token in (None, "incorrect"):
            with self.subTest(token=token):
                self.request(token=token, expected=403)
                self.request(body=check, token=token, expected=403)
        self.request("/api/chapters?token=local", token=None, expected=403)
        self.assertEqual(self.request(), state)

    def test_invalid_modes_and_actions_do_not_modify_progress(self):
        state = self.request()
        args = dict(chapter_id=state["chapters"][0]["id"], version=state["version"])
        self.request("/api/chapters?mode=outline", expected=404)
        self.request("/api/chapters?mode=unknown", expected=400)
        self.request(body=dict(args, mode="unknown", action="check"), expected=400)
        unknown = self.request(body=dict(args, action="unknown"), expected=400)
        # submit is available to the local CLI only, even with a valid chapter draft.
        submit = self.request(body=dict(args, action="submit", candidate="## 引言\n\n修改稿。"), expected=400)
        self.assertEqual(submit["error"], unknown["error"])
        self.assertEqual(self.request(), state)

    def test_missing_and_outdated_versions_cannot_advance_a_chapter(self):
        state = self.request()
        first, second = state["chapters"]
        self.request(body=dict(action="check", chapter_id=first["id"]), expected=409)
        checked = self.request(body=dict(action="check", chapter_id=first["id"], version=state["version"]))
        self.assertNotEqual(checked["version"], state["version"])
        self.request(body=dict(action="check", chapter_id=second["id"], version=state["version"]), expected=409)
        self.assertEqual(self.request(), checked)

    def test_export_requires_all_checks_and_download_preserves_the_manuscript(self):
        original = self.paper.read_bytes()
        state = self.request("/api/chapters?mode=paper")
        self.assertEqual([row["title"] for row in state["chapters"]], ["引言", "方法"])
        for index, chapter in enumerate(state["chapters"]):
            self.assertFalse(state["can_export"])
            self.request(body=dict(action="export", version=state["version"]), expected=400)
            state = self.request(body=dict(action="check", mode="paper", chapter_id=chapter["id"],
                                           version=state["version"]))
            row = state["chapters"][index]
            self.assertEqual((row["status"], row["check"]), ("ready", "PASS"))
            self.assertTrue(row["run_id"])
        self.assertTrue(state["can_export"])
        exported = self.request(body=dict(action="export", version=state["version"]))
        self.assertEqual(self.request(), exported)
        path = exported["export_path"]
        self.assertTrue(path.startswith("06_submission/"))
        self.request("/api/artifacts/" + path, token=None, expected=403)
        self.assertEqual(self.request("/api/artifacts/" + path), original)
        self.assertEqual(self.paper.read_bytes(), original)
