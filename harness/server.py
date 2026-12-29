#!/usr/bin/env python3
"""Zero-dependency local HTTP + SSE server for AI-prompts-writing BYOK Harness.

Security controls (ADR-04):
- Binds strictly to 127.0.0.1.
- Protects mutating/model /api/* endpoints with a per-session random X-Harness-Token
  injected only into locally served HTML, plus Host/Origin validation.
- Jails all workspace and artifact downloads strictly inside the configured paper workspace.
"""

from __future__ import annotations

import hmac
import json
import mimetypes
import os
import re
import secrets
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from harness import __version__, evidence_store, logic_xray, takeover
from harness.chapters import ChapterConflict, ChapterFlow
from harness.config import PROVIDER_PRESETS, REPO_ROOT, ProviderConfig
from harness.orchestrator import WritingHarnessOrchestrator
from harness.providers import OpenAICompatClient, ProviderError
from harness.tools import WorkspaceSandboxError, WorkspaceToolRuntime


class HarnessHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        *,
        workspace: Path,
        docs_dir: Path | None = None,
        session_token: str | None = None,
        max_auto_fix_rounds: int = 2,
    ) -> None:
        super().__init__(server_address, HarnessRequestHandler)
        self.workspace = workspace.resolve()
        self.docs_dir = (docs_dir or (REPO_ROOT / "docs")).resolve()
        self.session_token = session_token or secrets.token_hex(24)
        self.runtime = WorkspaceToolRuntime(self.workspace)
        self.chapters = ChapterFlow(self.workspace, max_auto_fix_rounds=max_auto_fix_rounds)
        self.orchestrator = WritingHarnessOrchestrator(self.workspace, max_auto_fix_rounds=max_auto_fix_rounds)


class HarnessRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:  # pragma: no cover - quiet server log
        return

    @property
    def srv(self) -> HarnessHTTPServer:
        return self.server  # type: ignore[return-value]

    def _allowed_origin(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        if host and not (host.startswith("127.0.0.1:") or host.startswith("localhost:") or host in ("127.0.0.1", "localhost")):
            return False
        origin = (self.headers.get("Origin") or "").strip().lower()
        if not origin:
            return True
        port = self.srv.server_address[1]
        return origin in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")

    def _valid_token(self) -> bool:
        supplied = (self.headers.get("X-Harness-Token") or "").strip()
        return bool(supplied) and hmac.compare_digest(supplied, self.srv.session_token)

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > 5 * 1024 * 1024:
            raise ValueError("Request payload exceeds 5 MB limit.")
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("JSON body must be an object.")
        return parsed

    def _serve_static(self, raw_path: str) -> None:
        parsed = urllib.parse.urlsplit(raw_path)
        rel = urllib.parse.unquote(parsed.path).lstrip("/")
        if not rel:
            rel = "builder/index.html"
        elif rel.endswith("/"):
            rel += "index.html"

        candidate = (self.srv.docs_dir / rel).resolve()
        try:
            candidate.relative_to(self.srv.docs_dir)
        except ValueError:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Forbidden path"})
            return

        if candidate.is_dir():
            candidate = candidate / "index.html"
        if not candidate.exists() or not candidate.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Not found: /{rel}"})
            return

        data = candidate.read_bytes()
        ctype, _ = mimetypes.guess_type(str(candidate))
        ctype = ctype or "application/octet-stream"

        if candidate.suffix.lower() == ".html":
            html = data.decode("utf-8", errors="replace")
            token_js = f'<script>window.__HARNESS_TOKEN__={json.dumps(self.srv.session_token)};</script>'
            if "</head>" in html:
                html = html.replace("</head>", token_js + "\n</head>", 1)
            else:
                html = token_js + html
            data = html.encode("utf-8")
            ctype = "text/html; charset=utf-8"

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _evidence(self, path, body=None):
        if not self._valid_token():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Missing or invalid X-Harness-Token"})
            return
        match = re.fullmatch(r"/api/evidence/([a-f0-9]{32})(?:/([am][0-9]+))?", path)
        try:
            if path == "/api/evidence" and body is None:
                data = {"runs": evidence_store.list_runs(self.srv.runtime)}
            elif match and body is None:
                data = evidence_store.load(self.srv.runtime, match[1])
                if match[2]:
                    data = next(r for r in data["links"] if r["id"] == match[2])
            elif match and match[2]:
                data = evidence_store.review(self.srv.runtime, match[1], match[2], body)
            else:
                raise ValueError("Unknown evidence path")
        except evidence_store.RevisionConflict as exc:
            self._send_json(409, {"error": str(exc)})
        except (StopIteration, FileNotFoundError):
            self._send_json(404, {"error": "Record not found"})
        except WorkspaceSandboxError:
            self._send_json(403, {"error": "Path outside workspace"})
        except (ValueError, KeyError, TypeError, OSError):
            self._send_json(400, {"error": "Invalid evidence record or request"})
        else:
            self._send_json(200, data)

    def _chapters(self, mode, body=None):
        if not self._valid_token():
            self._send_json(403, {"error": "Missing or invalid X-Harness-Token"})
            return
        try:
            if body is None:
                result = self.srv.chapters.status(mode)
            else:
                action = body.get("action")
                if action not in ("check", "write", "recheck", "accept", "export"):
                    raise ValueError("Unknown chapter operation")
                result = self.srv.chapters.step(
                    action, mode=mode, chapter_id=body.get("chapter_id", ""),
                    version=body.get("version"), provider_config=body.get("provider_config"),
                    lang=body.get("lang") or "zh",
                )
        except FileNotFoundError:
            self._send_json(404, {"error": "Manuscript or outline not found."})
        except WorkspaceSandboxError:
            self._send_json(403, {"error": "Invalid workspace path."})
        except ChapterConflict as exc:
            self._send_json(409, {"error": str(exc)})
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)[:320]})
        except (KeyError, IndexError, TypeError, AttributeError, OSError):
            self._send_json(400, {"error": "无法读取章节或材料，请核对工作区文件。 / Check the local chapter files."})
        else:
            self._send_json(200, result)

    def do_GET(self) -> None:
        if not self._allowed_origin():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Disallowed Host or Origin"})
            return

        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        if path == "/api/health":
            env_presence = {
                pid: bool(os.environ.get(str(meta.get("env_key", ""))))
                for pid, meta in PROVIDER_PRESETS.items()
                if meta.get("env_key")
            }
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "mode": "local_harness",
                    "version": __version__,
                    "workspace": str(self.srv.workspace),
                    "workspace_exists": self.srv.workspace.exists(),
                    "tools_available": self.srv.runtime.available_tools(),
                    "provider_presets": PROVIDER_PRESETS,
                    "env_keys_detected": env_presence,
                },
            )
            return

        if path == "/api/chapters":
            return self._chapters(urllib.parse.parse_qs(parsed.query).get("mode", ["paper"])[0])

        if path.startswith("/api/evidence"):
            return self._evidence(path)

        if path == "/api/workspace/status":
            if not self._valid_token():
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Missing or invalid X-Harness-Token"})
                return
            self._send_json(
                HTTPStatus.OK,
                {
                    "workspace": str(self.srv.workspace),
                    "diagnose": self.srv.runtime.diagnose(),
                    "files": self.srv.runtime.list_workspace_files(),
                },
            )
            return

        if path == "/api/takeover/state":
            if not self._valid_token():
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Missing or invalid X-Harness-Token"})
                return
            state_file = self.srv.runtime.safe_path(".harness/takeover.json")
            saved = json.loads(state_file.read_text(encoding="utf-8")) if state_file.is_file() else None
            self._send_json(HTTPStatus.OK, {"ok": True, "state": saved})
            return

        if path.startswith("/api/artifacts/"):
            if not self._valid_token():
                # Allow token in query string for direct <a download> links on localhost
                qs = urllib.parse.parse_qs(parsed.query)
                qtok = (qs.get("token") or [""])[0]
                if not (qtok and hmac.compare_digest(qtok, self.srv.session_token)):
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "Missing or invalid harness token"})
                    return
            rel_art = urllib.parse.unquote(path[len("/api/artifacts/") :]).lstrip("/")
            try:
                target = self.srv.runtime.safe_path(rel_art)
                sub_dir = (self.srv.workspace / "06_submission").resolve()
                target.relative_to(sub_dir)
            except (WorkspaceSandboxError, ValueError):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Artifact path outside 06_submission/"})
                return
            if not target.exists() or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Artifact not found"})
                return
            payload = target.read_bytes()
            ctype, _ = mimetypes.guess_type(str(target))
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{target.name}"')
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        self._serve_static(self.path)

    def do_POST(self) -> None:
        if not self._allowed_origin():
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Disallowed Host or Origin"})
            return
        if not self._valid_token():
            self.close_connection = True
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "Missing or invalid X-Harness-Token"})
            return

        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON body: {exc}"})
            return

        if path == "/api/chapters":
            return self._chapters(body.get("mode", "paper"), body)

        if path == "/api/xray/inspect":
            lang = "en" if str(body.get("lang") or "zh") == "en" else "zh"
            text = str(body.get("text") or "")
            whitelist = body.get("whitelist_terms") if isinstance(body.get("whitelist_terms"), list) else []
            bib_text = str(body.get("bib_text") or "")
            if bib_text.strip():
                parsed_bib = logic_xray.parse_bibliography(bib_text, str(body.get("bib_filename") or "refs.bib"))
                whitelist = list(whitelist) + parsed_bib["whitelist_terms"]
            report = logic_xray.analyze_logic_local(text, lang=lang, whitelist_terms=whitelist)
            self._send_json(HTTPStatus.OK, {"ok": True, "xray": report})
            return

        if path == "/api/takeover/inspect":
            lang = "en" if str(body.get("lang") or "zh") == "en" else "zh"
            files = body.get("files") if isinstance(body.get("files"), list) else None
            pasted = str(body.get("pasted_text") or "")
            feedback = str(body.get("feedback") or "")
            if files or pasted.strip() or feedback.strip():
                report = takeover.inspect_text_bundle(files, pasted_text=pasted, feedback=feedback, lang=lang)
            elif self.srv.workspace.exists():
                report = takeover.inspect_path(self.srv.workspace, lang=lang)
            else:
                report = takeover.inspect_text_bundle([], lang=lang)
            self._send_json(HTTPStatus.OK, {"ok": True, "triage": report})
            return

        if path == "/api/takeover/state":
            state_obj = body.get("state")
            if not isinstance(state_obj, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "state must be a JSON object."})
                return
            state_file = self.srv.runtime.safe_path(".harness/takeover.json")
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text(json.dumps(state_obj, ensure_ascii=False, indent=2), encoding="utf-8")
            self._send_json(HTTPStatus.OK, {"ok": True})
            return

        if path.startswith("/api/evidence"):
            return self._evidence(path, body)

        if path == "/api/provider/test":
            cfg = ProviderConfig.from_payload(body.get("provider_config") or body)
            try:
                res = OpenAICompatClient(cfg).test_connection()
                self._send_json(HTTPStatus.OK, res)
            except ProviderError as pe:
                self._send_json(pe.status_code or HTTPStatus.BAD_GATEWAY, {"ok": False, "error_type": pe.error_type, "error": str(pe)})
            return

        if path == "/api/workspace/init":
            res = self.srv.runtime.init_workspace(
                preset=str(body.get("preset") or "general"),
                paradigm=str(body.get("paradigm") or ""),
                time_state=str(body.get("time_state") or "PRE_STUDY"),
                discipline=str(body.get("discipline") or ""),
                title=str(body.get("title") or ""),
                overwrite=bool(body.get("overwrite", False)),
            )
            self._send_json(HTTPStatus.OK, {"ok": True, "result": res})
            return

        if path == "/api/export":
            try:
                res = self.srv.runtime.export_manuscript(
                    tex_template=str(body.get("tex_template") or "ctexart"),
                    title=str(body.get("title") or ""),
                    authors=str(body.get("authors") or ""),
                    draft_markdown=str(body.get("draft_markdown") or ""),
                )
                self._send_json(HTTPStatus.OK, {"ok": True, "export": res})
            except WorkspaceSandboxError as se:
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": str(se)})
            return

        if path == "/api/run":
            cfg = ProviderConfig.from_payload(body.get("provider_config"))
            assembled_prompt = str(body.get("assembled_prompt") or "").strip()
            if not assembled_prompt:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "assembled_prompt is required."})
                return

            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()

            abort_event = threading.Event()
            try:
                for ev in self.srv.orchestrator.run_stream(
                    provider_cfg=cfg,
                    assembled_prompt=assembled_prompt,
                    task_id=str(body.get("task_id") or "6.3"),
                    lang=str(body.get("lang") or "zh"),
                    paper_preset=str(body.get("paper_preset") or "general"),
                    source_text=str(body.get("source_text") or ""),
                    enable_gates=bool(body.get("enable_gates", True)),
                    confirmed_conflicts=bool(body.get("confirmed_conflicts", False)),
                    save_to_workspace=bool(body.get("save_to_workspace", False)),
                    previous_run_id=str(body.get("previous_run_id") or ""),
                    abort_event=abort_event,
                ):
                    frame = f"event: {ev['event']}\ndata: {json.dumps(ev['data'], ensure_ascii=False)}\n\n"
                    self.wfile.write(frame.encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                abort_event.set()
            except Exception as exc:
                err_frame = f"event: error\ndata: {json.dumps({'error_type': 'internal_error', 'message': str(exc)}, ensure_ascii=False)}\n\n"
                try:
                    self.wfile.write(err_frame.encode("utf-8"))
                    self.wfile.flush()
                except Exception:
                    pass
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown API endpoint: {path}"})
