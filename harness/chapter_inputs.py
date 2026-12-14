"""Lossless Markdown chapter boundaries and chapter-local evidence fingerprints."""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

from harness.evidence import CLAIMS, LITERATURE, MAP, CITE, digest, document, fingerprint
from harness.tools import WorkspaceSandboxError, WorkspaceToolRuntime
from harness.verified_tables import CONFIG as TABLES


_KINDS = {
    "abstract": ("摘要", "中文摘要", "英文摘要", "abstract", "summary"),
    "intro": ("引言", "绪论", "前言", "研究背景", "研究问题", "introduction", "intro", "background"),
    "methods": ("数据与方法", "材料与方法", "资料与方法", "研究设计", "研究方法", "方法", "方法论",
                "methods", "method", "methodology", "materials and methods", "data and methods"),
    "results": ("结果", "研究结果", "研究发现", "实证结果", "分析结果", "结果与分析",
                "results", "result", "findings"),
    "discussion": ("讨论", "分析与讨论", "结果讨论", "discussion"),
    "conclusion": ("结论", "结语", "总结", "结论与展望", "总结与展望", "conclusion", "conclusions"),
    "appendix": ("附录", "致谢", "参考文献", "数据与复现", "数据可用性", "appendix", "references",
                 "bibliography", "acknowledgments", "acknowledgements", "data availability"),
}
_COMBINED = {
    "结果与讨论": ("results", "discussion"),
    "结果和讨论": ("results", "discussion"),
    "研究结果与讨论": ("results", "discussion"),
    "results and discussion": ("results", "discussion"),
    "findings and discussion": ("results", "discussion"),
    "讨论与结论": ("discussion", "conclusion"),
    "讨论和结论": ("discussion", "conclusion"),
    "discussion and conclusions": ("discussion", "conclusion"),
    "discussion and conclusion": ("discussion", "conclusion"),
    "discussion, limitations and conclusion": ("discussion", "conclusion"),
    "核心实证 / 拓展研究与综合讨论": ("results", "discussion"),
    "研究设计与研究一": ("methods", "results"),
}
_PRESET_KINDS = {
    "前置": "abstract", "前置部分": "abstract", "abstract and keywords": "abstract",
    "引言与研究问题": "intro", "研究设计与材料方法": "methods",
    "methodology and experimental setup": "methods", "综述范围与检索策略": "methods",
    "results and tables": "results", "核心结果与分析": "results",
    "文献筛选结果与质量评价": "results", "分主题对比综合与方法争论": "discussion",
    "研究空白、局限与未来议程": "conclusion", "总结与展望": "conclusion",
}
_PREFIX = re.compile(
    r"^(?:第\s*[一二三四五六七八九十百零〇两\d]+\s*[章节篇]|[一二三四五六七八九十百]+[、.]|[ivxlcdm]+\.\s+|"
    r"(?:chapter\s+)?\d+(?:\.\d+)*(?=\s|[.:、\u3400-\u9fff]|$))[\s.:、-]*"
)


def _normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _name(title):
    return _PREFIX.sub("", _normalized(title)) or _normalized(title)


def _kinds(title):
    name = _name(title).replace(" & ", " and ")
    short = re.split(r"\s*[:(]", name, maxsplit=1)[0]
    if short in _COMBINED:
        return _COMBINED[short]
    if short in _PRESET_KINDS:
        return (_PRESET_KINDS[short],)
    for kind, aliases in _KINDS.items():
        if short in aliases:
            return (kind,)
    return ("general",)


def _matches(chapter, target):
    # A precise numbered target stays precise even when other chapters have the same title.
    name = _normalized(target)
    title = _normalized(chapter["title"])
    if name == chapter["id"] or name == title:
        return True
    if re.fullmatch(r"\d+(?:\.\d+)*", name):
        return re.match(r"(?:第\s*|chapter\s+)?" + re.escape(name) + r"(?!\d)", title) is not None
    if re.fullmatch(r"第[一二三四五六七八九十百零〇两\d]+[章节篇]|chapter \d+", name):
        return title.startswith(name) and not title[len(name):len(name)+1].isdigit()
    if _PREFIX.match(name):
        return False
    generic = re.sub(r"[_-]\d+(?:\.\d+)*$", "", name).replace("_", " ")
    return _name(title) in (name, generic) or any(generic in _KINDS.get(kind, ()) for kind in _kinds(title))


def _markdown_lines(text, *, require_closed=False):
    """Skip fenced code, which can contain example headings and unrelated citations."""
    pos = 0
    fence = ""
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n").lstrip("\ufeff")
        marker = re.match(r" {0,3}(`{3,}|~{3,})", body)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence) and not body[marker.end():].strip():
                fence = ""
        elif not fence:
            yield pos, body
        pos += len(line)
    if fence and require_closed:
        raise ValueError("请先闭合 Markdown 代码块。 / Close the fenced code block before continuing.")


def split_markdown(text: str, *, level: int | None = None) -> tuple[str, list[dict]]:
    """Return front matter and lossless chapters. Pin a level when checking a single response."""
    headings = []
    for pos, body in _markdown_lines(text, require_closed=True):
        match = re.match(r" {0,3}(#{1,2})[ \t]+(.+)", body)
        if match:
            title = re.sub(r"\s+#+\s*$", "", match[2]).strip()
            if not title:
                raise ValueError("Chapter headings need a title.")
            headings.append((len(match[1]), pos, body, title))
    if level is None:
        level = 1 if sum(item[0] == 1 for item in headings) > 1 else 2
    elif level not in (1, 2) or any(item[0] < level for item in headings):
        raise ValueError("Unexpected heading level.")
    headings = [item for item in headings if item[0] == level]
    if not headings:
        raise ValueError("Add a Markdown heading (## Title) for each chapter.")
    names = Counter(_name(item[3]) for item in headings)
    labels = Counter(_normalized(item[3]) for item in headings)
    parts = []
    seen = set()
    for i, (_, start, heading, title) in enumerate(headings):
        end = headings[i+1][1] if i+1 < len(headings) else len(text)
        raw = text[start:end]
        key = _name(title)
        if names[key] > 1:
            key = _normalized(title)
        if labels[_normalized(title)] > 1:
            key += "\n" + raw.strip()
        chapter_id = "ch-" + digest(key.encode())[:12]
        if chapter_id in seen:
            raise ValueError("Identical chapters are ambiguous. Give each a distinct title.")
        seen.add(chapter_id)
        kinds = _kinds(title)
        parts.append(dict(id=chapter_id, title=title, heading=heading, raw=raw, kind=kinds[0],
                          needs_results=bool(set(kinds) & {"results", "discussion", "conclusion", "abstract"})))
    return text[:headings[0][1]], parts


def _hash(value):
    return digest(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode())


def _rows(record, key):
    rows = record.get(key, [])
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"Invalid {key} list.")
    return rows


def _strings(row, key):
    values = row.get(key, [])
    if not isinstance(values, list) or not all(isinstance(v, str) and v for v in values):
        raise ValueError(f"Invalid {key} list.")
    return values


def _by_id(record, key, field):
    unique = {}
    for row in _rows(record, key):
        item = row.get(field)
        if not isinstance(item, str) or not item or item in unique:
            raise ValueError(f"Missing or duplicate {field}.")
        unique[item] = row
    return unique


def _relative(value, base=""):
    # Never accept absolute, parent, UNC or Windows drive/stream paths from ledgers.
    if not isinstance(value, str) or not value:
        raise ValueError("A source requires a relative path.")
    relative = Path(value.replace("\\", "/"))
    if relative.is_absolute() or ":" in value or ".." in relative.parts or not relative.parts:
        raise WorkspaceSandboxError("Expected a workspace-relative file.")
    if base and relative.parts[0] != base:
        relative = Path(base) / relative
    return relative.as_posix()


def _locations(location):
    """Understand both 'results.json#/field' and the study's 'results.json: a, b.c'."""
    if not isinstance(location, str):
        raise ValueError("source_location must be text.")
    for clause in re.split(r"[;；]|\s+&\s+", location):
        value = re.sub(r"^underlying\s+", "", clause.strip(), flags=re.I)
        if re.match("https?://", value, re.I):
            continue
        match = re.match(r"([^,，#]+?\.(?:json|csv(?:\.gz)?|tsv|svg|txt|md|pdf))(?=$|[\s,#:，])", value, re.I)
        if not match:
            continue  # The location can also be a descriptive note, not a file.
        path = _relative(match[1], "02_evidence")
        tail = value[match.end():].strip()
        pointers = []
        if path.lower().endswith(".json"):
            if re.match(r"^[#:]\s*/", tail):
                pointers = re.findall(r"(?:^#|^:|\s|,)(/[^,;\s()]+)", tail)
            elif tail.startswith(":"):
                names = re.sub(r"\s+\(.*?\)", "", tail[1:]).strip().split(",")
                if all(re.fullmatch(r"[\w.-]+", name.strip()) for name in names):
                    pointers = ["/" + name.strip().replace(".", "/") for name in names]
        yield path, pointers


def _field(data, pointer):
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise ValueError("Expected a JSON pointer.")
    for key in pointer[1:].split("/"):
        key = key.replace("~1", "/").replace("~0", "~")
        data = data[int(key)] if isinstance(data, list) and key.isdecimal() else data[key]
    return data


class _Inputs:
    def __init__(self, rt):
        self.rt = rt
        ledger = document(rt, CLAIMS)
        self.claims = _by_id(ledger, "claims", "claim_id")
        self.evidence = _by_id(ledger, "evidence_items", "evidence_id")
        self.references = _by_id(document(rt, LITERATURE), "entries", "ref_id")
        self.bindings = _rows(document(rt, MAP), "bindings")
        self.hashes = {}
        self.results = {}

    def bind(self, chapter, output=""):
        text = "\n".join(line for _, line in _markdown_lines(chapter["raw"] + "\n" + output))
        # Use explicit IDs as whole tokens, not substrings of other IDs or filenames.
        tokens = set(re.findall(r"[A-Za-z][A-Za-z0-9_-]*", CITE.sub("", text)))
        claims = set()
        for key, claim in self.claims.items():
            statement = claim.get("claim_text") or claim.get("statement") or ""
            if not isinstance(statement, str):
                raise ValueError("Expected a claim statement.")
            if (key in tokens or (statement and statement in text)
                    or any(_matches(chapter, target) for target in _strings(claim, "target_sections"))):
                claims.add(key)
        evidence_ids = tokens.intersection(self.evidence)
        refs = set(CITE.findall(text))
        dependencies = {}
        missing = set()
        context = []
        fields = {}

        def track(path, pointers=()):
            file = self.rt.safe_path(path)
            if not file.is_file():
                missing.add(f"Missing file: {path}")
                return
            if not pointers:
                if path not in self.hashes:
                    self.hashes[path] = fingerprint(file)
                dependencies[path] = self.hashes[path]
                return
            if path not in self.results:
                try:
                    self.results[path] = json.loads(file.read_bytes())
                except ValueError:
                    missing.add(f"Invalid JSON: {path}")
                    return
            for pointer in pointers:
                if not isinstance(pointer, str):
                    raise ValueError("Expected a JSON pointer.")
                label = path + "#" + pointer
                try:
                    value = _field(self.results[path], pointer)
                except (KeyError, TypeError, IndexError):
                    missing.add(f"Missing field: {label}")
                    continue
                if value is None:
                    missing.add(f"Missing field: {label}")
                    continue
                dependencies[label] = _hash(value)
                if type(value) in (int, float):
                    fields[label] = value

        # No table values in the writer's context. Recheck chapters with pipe tables
        # if the reference file is added, removed, or changed after review.
        if "|" in text and self.rt.safe_path(TABLES).is_file():
            track(TABLES.as_posix())

        selected = set()
        for i, entry in enumerate(self.bindings):
            if (not isinstance(entry.get("sentence"), str) or not entry["sentence"]
                    or not isinstance(entry.get("claim_id"), str) or not entry["claim_id"]):
                raise ValueError("Expected claim_id and sentence in evidence_map.json.")
            if not _rows(entry, "sources"):
                raise ValueError("Expected evidence sources in evidence_map.json.")
            if entry["sentence"] in text or any(_matches(chapter, t) for t in _strings(entry, "target_sections")):
                selected.add(i)
                if entry["claim_id"] in self.claims:
                    claims.add(entry["claim_id"])
        for key in sorted(claims):
            claim = self.claims[key]
            dependencies["Claim " + key] = _hash({k: v for k, v in claim.items() if k != "target_sections"})
            evidence_ids.update(_strings(claim, "bound_evidence_ids"))
            refs.update(_strings(claim, "bound_literature_ref_ids"))
            context.append(f"{key} [{claim.get('support_level', 'UNKNOWN')}] {claim.get('claim_text') or claim.get('statement', '')}"
                           f"\nScope: {claim.get('scope_and_limitations') or 'unspecified'}"
                           f"\nAlternatives: {claim.get('unexcluded_alternative_explanations') or 'unspecified'}")

        mapped = set()
        for i, entry in enumerate(self.bindings):
            direct = i in selected
            for source in _rows(entry, "sources"):
                sid = source.get("id")
                if not isinstance(sid, str) or not sid:
                    raise ValueError("Expected a source ID in evidence_map.json.")
                if not (direct or entry.get("claim_id") in claims or sid in evidence_ids or sid in tokens):
                    continue
                mapped.add(sid)
                if source.get("ref_id"):
                    if not isinstance(source["ref_id"], str):
                        raise ValueError("Expected a reference ID.")
                    refs.add(source["ref_id"])
                binding = _hash([entry.get("claim_id"), entry.get("sentence"), sid])[:12]
                # Compare live JSON fields independently, but keep any explicitly registered
                # document hash. Re-pinning an entire source warrants another author check.
                dependencies[f"Binding {sid} ({binding})"] = _hash([source, entry.get("checks")])
                if source.get("path"):
                    selectors = ([source["pointer"]] if source.get("pointer") else [])
                    selectors += _strings(source, "subtract") + _strings(source, "counts")
                    track(_relative(source["path"]), selectors)
                for item in _rows(source, "inputs"):
                    track(_relative(item.get("path")))
                summary = [f"{key}: {source[key]}" for key in ("group", "denominator", "unit", "scope") if source.get(key)]
                if summary:
                    context.append(f"{sid} · " + " · ".join(summary))
        evidence_ids.update(mapped)

        for key in sorted(evidence_ids):
            if key not in self.evidence:
                if key not in mapped:
                    missing.add(f"Missing evidence: {key}")
                continue
            item = self.evidence[key]
            dependencies["Evidence " + key] = _hash(item)
            location = item.get("source_location", "")
            for path, pointers in _locations(location):
                track(path, pointers)
            context.append(f"{key} [{item.get('recomputation_status', 'UNKNOWN')}] {location}"
                           f"\nLimitations: {item.get('known_limitations_or_deviations') or 'unspecified'}")
        for key in sorted(refs):
            ref = self.references.get(key)
            if ref is None:
                missing.add(f"Missing reference: {key}")
                continue
            dependencies["Reference " + key] = _hash(ref)
            index = ref.get("fulltext_index") or {}
            if not isinstance(index, dict):
                raise ValueError("Invalid fulltext_index.")
            if index.get("file_path"):
                track(_relative(index["file_path"], "01_literature"))
            elif not index and ref.get("fulltext_path"):
                filename = _relative(ref["fulltext_path"])
                track(filename if filename.startswith("01_literature/") else "01_literature/pdfs/" + filename)
            status = ref.get("verification_status", "UNKNOWN")
            depth = "NEEDS_RECHECK" if ref.get("needs_recheck") else ref.get("reading_depth", "UNKNOWN")
            context.append(f"[@{key}] [{status}, {depth}] {ref.get('title', '')}")
            if status in {"API_VERIFIED", "PRIMARY_SOURCE_VERIFIED"} and depth in {"ABSTRACT_READ", "FULLTEXT_READ"}:
                context.append(f"Notes: {ref.get('supported_claims_notes') or 'unspecified'}\n"
                               f"Scope: {ref.get('limits') or 'unspecified'}")
        context.extend(f"{key} = {value}" for key, value in fields.items())
        # Never send a partial record where a qualification might be truncated.
        brief = []
        room = 6000
        for line in dict.fromkeys(context):
            if len(line) + 2 <= room:
                brief.append(line)
                room -= len(line) + 2
        return dict(chapter, dependencies=dependencies, claims=sorted(claims), evidence_ids=sorted(evidence_ids),
                    context="\n\n".join(brief), missing=sorted(missing))


def _preset_outline(text):
    """Extract the actual chapters from Station 02's outline, excluding its two checklists."""
    if not text.lstrip("\ufeff").startswith("# 论文分章大纲（预设："):
        return text
    headers = [(pos, line) for pos, line in _markdown_lines(text) if line.startswith("## ")]
    if not headers or not headers[0][1].startswith("## 章节安排与证据绑定"):
        return text
    if any(line.strip() not in ("## 本论文类型专项自查清单", "## 待补齐缺口清单")
           for _, line in headers[1:]):
        raise ValueError("预设大纲请用三级标题（###）分章。 / Use ### for chapters in a preset outline.")
    start = headers[0][0]
    end = headers[1][0] if len(headers) > 1 else len(text)
    title = re.search(r"(?m)^- \*\*暂定题目\*\*：(.+)$", text[:start])
    name = title[1].strip() if title else ""
    heading = "# " + name + "\n\n" if name and "{{" not in name else ""
    body = re.sub(r"\n---\s*$", "\n", text[start:end])
    starts = [pos for pos, line in _markdown_lines(body) if line.startswith("### ")]
    if not starts:
        raise ValueError("大纲缺少三级章节标题。 / Expected ### chapter titles.")
    return heading + "".join(body[pos+1:stop] for pos, stop in zip(starts, starts[1:] + [len(body)]))


def plan(rt: WorkspaceToolRuntime, *, outline=False) -> dict:
    path = "03_backbone/04_outline.md" if outline else "04_drafts/paper.md"
    text = rt.safe_path(path).read_bytes().decode("utf-8")
    preamble, chapters = split_markdown(_preset_outline(text) if outline else text)
    inputs = _Inputs(rt)
    title = next((s for s in preamble.splitlines() if s.lstrip("\ufeff").startswith("# ")), "")
    if (preamble.replace(title, "", 1).strip("\ufeff \t\r\n")
            or CITE.search(title) or "![" in title or re.search(r"\[(?:待补|TBD)", title, re.I)):
        # Preserve free text before chapter one, but do not silently export unchecked notes.
        chapters.insert(0, dict(id="ch-frontmatter", title="篇首说明 / Front matter",
                                heading="", raw=preamble, kind="appendix", needs_results=False))
        preamble = ""
    return dict(path=path, title=title, preamble=preamble, chapters=[inputs.bind(chapter) for chapter in chapters])


def rebind(rt: WorkspaceToolRuntime, chapter: dict, output: str) -> dict:
    """Recompute from current sources, preserving references in the original chapter."""
    return _Inputs(rt).bind(chapter, output)
