"""Resumable, local chapter writing. One atomic checkpoint per finished chapter."""
from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from harness import chapter_inputs, chapter_review
from harness.evidence import digest, document
from harness.evidence_store import encode
from harness.run_record import save_checked_run
from harness.tools import WorkspaceSandboxError, WorkspaceToolRuntime
from harness.verified_tables import check_verified_tables

_ASSET = re.compile(r"(!?\[[^\]\n]*\]\()([\w ./-]+\.(?:png|jpe?g|gif|webp|svg|md))\)", re.I)


class ChapterConflict(ValueError):
    """An operation is already in progress or its input version changed."""


def _hash(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode())


def _now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _exclusive(path):
    """Nonblocking OS locks also disappear if a writer is interrupted or killed."""
    with path.open("a+b") as stream:
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ChapterConflict("正在处理另一章，请稍后刷新。 / Another operation is running.") from exc
        yield


def _atomic(path, content):
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    pending = Path(tmp.name)
    try:
        with tmp:
            tmp.write(content)
            tmp.flush()
            os.fsync(tmp.fileno())
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def _delta(before, after):
    return sorted(key for key in before.keys() | after.keys() if before.get(key) != after.get(key))


def _chapter_notes(report):
    notes = []
    for item in report["findings"]:
        note = item.get("detail") or item.get("message") or item["code"]
        if item.get("line"):
            note = f"L{item['line']} · {note}"
        if note not in notes:
            notes.append(note)
    return notes


class ChapterFlow:
    def __init__(self, workspace, *, max_auto_fix_rounds=2):
        self.rt = WorkspaceToolRuntime(Path(workspace))
        self.rounds = max_auto_fix_rounds

    def _path(self, relative):
        path = self.rt.workspace / relative
        if self.rt.safe_path(path) != path:
            raise WorkspaceSandboxError("Unexpected workspace path alias")
        return path

    def _state_path(self, mode):
        if mode not in ("paper", "outline"):
            raise ValueError("Expected paper or outline.")
        return self._path(f".harness/chapters/{mode}.json")

    def _read(self, mode):
        path = self._state_path(mode)
        if not path.is_file():
            return {"schema_version": 1, "mode": mode, "revision": 0, "records": {}, "history": []}
        state = json.loads(path.read_bytes())
        if state["schema_version"] != 1 or state["mode"] != mode or not isinstance(state["records"], dict):
            raise ValueError("Unexpected chapter record format")
        return state

    def _saved_text(self, record):
        run_id = record["run_id"]
        if not re.fullmatch("[0-9a-f]{32}", run_id):
            raise ValueError("Invalid chapter receipt.")
        draft = self._path(f".harness/runs/{run_id}/draft.md")
        if not draft.is_file():
            return None
        data = draft.read_bytes()
        return data.decode("utf-8") if digest(data) == record["output_hash"] else None

    def _assets(self, section, text, path):
        """Package local figures, including sibling folders inside the workspace."""
        base = Path(path).parent
        def relocate(match):
            marker, relative = match.groups()
            ref = Path(relative)
            if ref.anchor or ".." in ref.parts:
                if ref.suffix.lower() == ".md":
                    return match[0]
                # Only ascend from the known draft directory. Never normalize
                # an arbitrary prefix such as 'link/..' across a symlink.
                if (ref.anchor or ref.parts[0] != ".." or ".." in ref.parts[1:]
                        or not base.parts):
                    raise WorkspaceSandboxError("Unsafe chapter image path.")
                file = self._path(base.parent.joinpath(*ref.parts[1:]))
            else:
                file = self._path(base / ref)
            if not file.is_file():
                if marker.startswith("!"):
                    section["missing"].append("Missing figure: " + relative)
                return match[0]
            if relative.lower().endswith(".md"):
                return f"{marker}../{base.as_posix()}/{relative})"
            sha = digest(file.read_bytes())
            section["dependencies"][relative] = sha
            name = f"figures/{sha}{file.suffix.lower()}"
            section.setdefault("figures", {})[name] = (file, sha)
            return marker + name + ")"
        return _ASSET.sub(relocate, text)

    @staticmethod
    def _session(doc, spec):
        fields = ("study_time_state", "research_paradigm", "title_working", "discipline", "paper_preset")
        return {"title": doc["title"], **{key: spec[key] for key in fields if spec.get(key)}}

    def _snapshot(self, mode):
        state = self._read(mode)
        doc = chapter_inputs.plan(self.rt, outline=mode == "outline")
        spec = document(self.rt, "00_project_spec.json")
        project = self._session(doc, spec)
        if not project.get("study_time_state"):
            ledger = document(self.rt, "03_backbone/03_claim_ledger.json")
            project["study_time_state"] = ledger.get("study_time_state", "UNKNOWN")
        project["study_time_state"] = str(project["study_time_state"]).strip().upper().replace("-", "_")
        chapters, signatures, assembled = [], [], []
        for i, original in enumerate(doc["chapters"]):
            key = original["id"]
            prior = state["records"].get(key)
            raw_hash = digest(original["raw"].encode())
            same_input = prior and prior["raw_hash"] == raw_hash
            saved = self._saved_text(prior) if same_input else None
            text = saved if saved is not None else original["raw"]
            section = original
            if text != original["raw"]:
                section = chapter_inputs.rebind(self.rt, original, text)
                section["previous"] = text
            if project["study_time_state"] == "PRE_STUDY" and section["needs_results"]:
                section["missing"].append("研究尚未开展，不能撰写或确认结果。 / No results at the pre-study stage.")
            doc["chapters"][i] = section
            assembled.append(self._assets(section, text, doc["path"]))
            section["context"] = json.dumps(project, ensure_ascii=False) + "\n" + section["context"]
            deps = section["dependencies"]
            changed = []
            if prior:
                if not same_input:
                    changed.append(doc["path"])
                elif saved is None:
                    section["missing"].append("请恢复上次保存的章节 / Restore .harness/runs/"
                                              + prior["run_id"] + "/draft.md")
                if prior["project_hash"] != _hash(project):
                    changed.append("Project settings")
                changed.extend(_delta(prior["dependencies"], deps))
            status = "missing" if section["missing"] else (
                "stale" if changed else prior["status"] if prior else "todo")
            current = prior if prior and not changed and not section["missing"] else {}
            item = dict(id=key, title=section["title"], kind=section["kind"], text=text, status=status,
                        claims=section["claims"], dependencies=sorted(deps), missing=section["missing"],
                        changed=changed or current.get("changes", []), notes=current.get("notes", []),
                        drafted=bool(saved is not None and prior.get("drafted")), check=current.get("check", ""),
                        run_id=prior["run_id"] if prior else "", usage=current.get("usage", {}))
            chapters.append(item)
            signatures.append((key, raw_hash, deps, item["missing"], status, _hash(text)))
        can_export = bool(chapters) and all(row["status"] == "ready" for row in chapters)
        content = (doc["preamble"] + "".join(assembled)).encode()
        export_errors = check_verified_tables(self.rt.workspace, content.decode()) if can_export else []
        if export_errors:
            can_export = False
        export_path = ""
        if can_export and state.get("export_hash") == digest(content):
            target = self._export_path(mode, content)
            assets_valid = all(
                self._path(Path("06_submission") / name).is_file()
                and digest(self._path(Path("06_submission") / name).read_bytes()) == expected
                for section in doc["chapters"]
                for name, (_, expected) in section.get("figures", {}).items()
            )
            if target.is_file() and target.read_bytes() == content and assets_valid:
                export_path = target.relative_to(self.rt.workspace).as_posix()
        version = _hash([state, doc["preamble"], signatures, project, export_path, export_errors])
        view = dict(version=version, mode=mode, path=doc["path"], chapters=chapters,
                    can_export=can_export, export_path=export_path)
        if export_errors:
            view["export_errors"] = [e["detail"] for e in export_errors]
        return state, doc, view, project, content

    def status(self, mode="paper"):
        return self._snapshot(mode)[2]

    def _export_path(self, mode, content):
        return self._path(f"06_submission/chapters-{mode}-{digest(content)[:16]}.md")

    def _guard(self, mode, version):
        if self.status(mode)["version"] != version:
            raise ChapterConflict("稿件或依据已变化，请刷新后再试。 / Refresh to load current inputs.")

    @staticmethod
    def _select(doc, view, chapter_id):
        for section, row in zip(doc["chapters"], view["chapters"]):
            if section["id"] == chapter_id:
                return section, row
        raise ValueError("Unknown chapter.")

    @staticmethod
    def _can_write(section, project):
        if section["kind"] == "appendix":
            raise ValueError("附录和参考文献只做核对。 / Check appendices without rewriting them.")
        if project["study_time_state"] == "PRE_STUDY" and section["needs_results"]:
            raise ValueError("研究还未开展，不能生成含结果的章节。 / No completed results at the pre-study stage.")

    def request(self, chapter_id, *, mode="paper", lang="zh"):
        """Offer the same chapter-scoped task to a local agent without calling an API."""
        _, doc, view, project, _ = self._snapshot(mode)
        section, row = self._select(doc, view, chapter_id)
        self._can_write(section, project)
        if row["missing"]:
            raise ValueError("Missing chapter inputs.")
        return dict(chapter_id=chapter_id, version=view["version"], mode=mode,
                    prompt=chapter_review.prompt(section, mode, lang), material=section["raw"],
                    context=chapter_review.writing_context(section))

    def step(self, action, *, version, chapter_id="", mode="paper", provider_config=None, lang="zh", candidate=None):
        if action not in ("check", "write", "accept", "export", "recheck", "submit"):
            raise ValueError("Unknown chapter operation.")
        path = self._state_path(mode)
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = self._path(".harness/chapters/workspace.lock")
        with _exclusive(lock):
            snap = self._snapshot(mode)
            view = snap[2]
            if not version or version != view["version"]:
                raise ChapterConflict("当前版本已变化，请刷新。 / Refresh to load current inputs.")
            if action == "recheck":
                for item in view["chapters"]:
                    if item["status"] != "stale":
                        continue
                    if mode == "outline" and not item["drafted"] and item["kind"] != "appendix":
                        continue
                    snap = self._transition(snap, "check", item["id"], None, lang, None)
                return snap[2]
            return self._transition(snap, action, chapter_id, provider_config, lang, candidate)[2]

    def _transition(self, snap, action, chapter_id, config, lang, candidate):
        state, doc, view, project, content = snap
        mode, version = view["mode"], view["version"]
        if action == "export":
            if not view["can_export"]:
                if view.get("export_errors"):
                    raise ValueError(view["export_errors"][0])
                raise ValueError("还有章节未核对或需要处理。 / Resolve pending chapters before export.")
            if view["export_path"]:
                return snap
            target = self._export_path(mode, content)
            target.parent.mkdir(exist_ok=True)
            self._guard(mode, version)
            for section in doc["chapters"]:
                for name, (source, expected) in section.get("figures", {}).items():
                    figure = self._path(Path("06_submission") / name)
                    figure.parent.mkdir(exist_ok=True)
                    data = self._path(source).read_bytes()
                    if digest(data) != expected or (figure.is_file() and figure.read_bytes() != data):
                        raise ChapterConflict("图片在导出时已改变。 / Figure changed during export.")
                    if not figure.exists():
                        _atomic(figure, data)
            if target.exists():
                if target.read_bytes() != content:
                    raise ChapterConflict("已有同名文件被改动，已保留原件。 / Existing export has been edited.")
            else:
                _atomic(target, content)
            state["export_hash"] = digest(content)
        else:
            section, row = self._select(doc, view, chapter_id)
            if row["missing"]:
                raise ValueError("请先补齐本章材料。 / Missing chapter inputs.")
            if action == "accept":
                if row["status"] != "review":
                    raise ValueError("Only review warnings can be acknowledged.")
                self._guard(mode, version)
                state["records"][chapter_id].update(status="ready", accepted_at=_now(), changes=[])
            else:
                prior = state["records"].get(chapter_id, {})
                record = self._process(action, section, row, config, lang, candidate, project, view, prior)
                state["records"][chapter_id] = record
            state.pop("export_hash", None)
        state["revision"] += 1
        state["history"].append(dict(action=action, at=_now(), chapter_id=chapter_id,
                                     run_id=state["records"].get(chapter_id, {}).get("run_id", ""),
                                     export_hash=state.get("export_hash", "")))
        _atomic(self._state_path(mode), encode(state))
        return self._snapshot(mode)

    def resume(self, *, mode="paper", provider_config=None, lang="zh", limit=None):
        """Reopen progress and stop before a chapter needing the author. Never auto-accept."""
        view = self.status(mode)
        for i, row in enumerate(item for item in view["chapters"] if item["status"] != "ready"):
            if (limit is not None and i >= limit) or row["status"] not in ("todo", "stale"):
                break
            write = provider_config and row["kind"] != "appendix"
            if not write and mode == "outline" and not row["drafted"] and row["kind"] != "appendix":
                break
            view = self.step("write" if write else "check", chapter_id=row["id"], mode=mode,
                             provider_config=provider_config, version=view["version"], lang=lang)
            updated = next(item for item in view["chapters"] if item["id"] == row["id"])
            if updated["status"] != "ready":
                break
        return view

    def _process(self, action, section, row, config, lang, candidate, project, view, prior):
        mode = view["mode"]
        writing = action in ("write", "submit")
        meta = {"model": "offline", "best_round": 1, "rolled_back": False, "rounds": []}
        if writing:
            self._can_write(section, project)
            if action == "write":
                text, meta = chapter_review.write_chapter(self.rt, section, mode, lang, config, self.rounds)
            else:
                if not isinstance(candidate, str):
                    raise ValueError("Expected a chapter draft.")
                text = chapter_review.normalize(section, candidate)
                meta["model"] = "local-author"
            if mode == "outline" and " ".join(text.split()) == " ".join(section["raw"].split()):
                raise ValueError("返回内容仍是原大纲。 / The response repeats the outline.")
            section = chapter_inputs.rebind(self.rt, section, text)
            section["context"] = json.dumps(project, ensure_ascii=False) + "\n" + section["context"]
            if section["missing"]:
                raise ValueError("新稿引用了未登记的材料。 / Missing sources in the revised chapter.")
        else:
            if mode == "outline" and not row["drafted"] and section["kind"] != "appendix":
                raise ValueError("大纲还未写成正文。 / Draft this outline section first.")
            text = row["text"]
        self._assets(section, text, view["path"])
        if section["missing"]:
            raise ValueError("缺少引用图片。 / Referenced figure missing.")
        changes = row["changed"]
        # Checking identical text again must not silently dismiss a model's sample-size alert.
        confirmation = bool(meta.get("confirmation") or
                            (prior.get("confirmation") and prior["output_hash"] == digest(text.encode())))
        report = chapter_review.check(self.rt, section, mode, text, changes, confirmation)
        status = {"PASS": "ready", "WARN": "review", "BLOCKED": "blocked"}[report["status"]]
        self._guard(mode, view["version"])
        receipt = save_checked_run(
            self.rt.workspace, task_id=chapter_review.task_id(section, mode), output=text, source=section["raw"],
            gate=report, model=meta["model"], best_round=meta["best_round"],
            rolled_back=meta["rolled_back"], rounds=meta["rounds"])
        if receipt.get("evidence_error"):
            raise ValueError("无法读取证据记录，请检查工作区材料。 / Evidence processing failed.")
        self._guard(mode, view["version"])
        return dict(run_id=receipt["run_id"], raw_hash=digest(section["raw"].encode()),
                    output_hash=digest(text.encode()), dependencies=section["dependencies"],
                    project_hash=_hash(project), status=status, check=report["status"],
                    changes=changes, notes=_chapter_notes(report), usage=meta.get("usage", {}),
                    confirmation=confirmation, drafted=writing or row["drafted"])


def main():
    parser = argparse.ArgumentParser(description="Check or write a local paper one section at a time.")
    parser.add_argument("action", choices=("status", "resume", "request", "submit", "write",
                                           "check", "accept", "recheck", "export"))
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--mode", choices=("paper", "outline"), default="paper")
    parser.add_argument("--chapter", default="", help="Chapter ID from status")
    parser.add_argument("--version", help="Required for submitting a response or accepting a warning")
    parser.add_argument("--candidate", type=Path, help="Local Markdown chapter for submit")
    parser.add_argument("--lang", choices=("zh", "en"), default="zh")
    parser.add_argument("--provider", help="Use this provider for write/resume. Omit for offline checks.")
    parser.add_argument("--model")
    parser.add_argument("--limit", type=int, help="Maximum chapters for this resume")
    parser.add_argument("--full", action="store_true", help="Include current draft text in status")
    args = parser.parse_args()
    flow = ChapterFlow(args.workspace)
    if args.action in ("submit", "accept") and not args.version:
        parser.error("Supply the version returned with the chapter request or review.")
    if args.action == "submit" and not args.candidate:
        parser.error("Specify --candidate chapter.md")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if args.action == "write" and not args.provider:
        parser.error("Select --provider explicitly to write.")
    provider = None
    if args.provider:
        from harness.config import load_dotenv_safe
        load_dotenv_safe()
        provider = {"provider": args.provider, "model": args.model}
    try:
        if args.action == "request":
            result = flow.request(args.chapter, mode=args.mode, lang=args.lang)
        elif args.action == "resume":
            result = flow.resume(mode=args.mode, lang=args.lang, limit=args.limit, provider_config=provider)
        elif args.action == "status":
            result = flow.status(args.mode)
        else:
            result = flow.step(args.action, mode=args.mode, lang=args.lang, chapter_id=args.chapter,
                               version=args.version or flow.status(args.mode)["version"],
                               provider_config=provider,
                               candidate=args.candidate.read_text(encoding="utf-8-sig") if args.candidate else None)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(str(exc))
    if not args.full:
        for row in result.get("chapters", []):
            row.pop("text")
            row.pop("dependencies")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
