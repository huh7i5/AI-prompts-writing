"""Build local, versioned sentence-to-source links without executing workspace code."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import re
from difflib import SequenceMatcher
from pathlib import Path

from harness.claim_flags import warning
from harness.retrieval import PassageIndex, compare
from harness.tools import SCRIPT_PATHS

INDEX = "01_literature/fulltext_chunks.jsonl"
LITERATURE = "01_literature/02_literature_ledger.json"
CLAIMS = "03_backbone/03_claim_ledger.json"
MAP = "03_backbone/evidence_map.json"
CITE = re.compile(r"(?<![\w.])@([\w.:-]+)")
REF_MARK = re.compile(r"(?:\[[^\]\n]*\])?\[@[^\]\n]+\]")
STALE = "来源版本变化或文件缺失，请核对原件后重新建立关联。"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def fingerprint(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def document(rt, path):
    target = rt.safe_path(path)
    if not target.exists():
        return {}
    data = json.loads(target.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Expected an object in " + str(path))
    return data


def sentences(text):
    in_references = False
    in_fence = False
    for row in re.finditer(r"(?m)^[^\r\n]+", text):
        content = row[0].strip()
        if content.startswith(("~~~", "```")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if content.startswith("#"):
            in_references = bool(re.fullmatch(r"#+\s*(?:参考文献|references|bibliography)", content, re.I))
            continue
        if in_references or content.startswith("|") or re.match(r"\[[^\]]+\]:\s*", content):
            continue
        # A trailing Markdown citation belongs to the preceding sentence, never to a URL definition.
        for match in re.finditer(r".+?(?:[。！？]|[.!?](?=\s|$)|$)(?:\s*(?:·\s*)?" + REF_MARK.pattern + r")*", row[0]):
            line = match[0].strip()
            if line:
                yield line, row.start() + match.start() + len(match[0]) - len(match[0].lstrip())


def anchor(text, sentence, start):
    end = start + len(sentence)
    headings = re.findall(r"(?m)^#{1,6}\s+(.+)$", text[:start])
    return dict(sentence=sentence, start=start, end=end, section=headings[-1] if headings else "",
                prefix=text[max(0, start-40):start], suffix=text[end:end+40])


def locate(text, prior):
    """Use context only to break exact ties. A near match never inherits confirmation."""
    sentence = prior["sentence"]
    # A new qualifier or negation can keep the entire old sentence as a substring.
    lines = list(sentences(text))
    matches = [pos for line, pos in lines if line == sentence]
    if len(matches) > 1:
        contextual = [pos for pos in matches
                      if text[:pos].endswith(prior.get("prefix", ""))
                      and text[pos+len(sentence):].startswith(prior.get("suffix", ""))]
        if len(contextual) != 1:
            return {}, "ambiguous", "同一句出现多次，请选择具体段落。"
        matches = contextual
    if matches:
        return anchor(text, sentence, matches[0]), "", ""
    best, approximate = .55, {}
    distinctive = []
    for line, start in lines:
        if prior.get("locator") and prior["locator"] in line:
            distinctive.append(anchor(text, line, start))
        if len(line) > 4 * len(sentence):
            continue
        score = SequenceMatcher(None, sentence, line, autojunk=False).ratio()
        if score > best:
            best, approximate = score, anchor(text, line, start)
    if len(distinctive) == 1:
        approximate = distinctive[0]
    changed = approximate.get("sentence", "")
    for rule in prior.get("checks", []):
        if changed and not any(token in changed for token in rule["required"]):
            return approximate, "stale", rule["reason"]
    return approximate, "stale", "原句已改动，需重查。" if changed else "原句已删除或无法定位。"


def pointer(data, path):
    if not path.startswith("/"):
        raise ValueError("Expected JSON pointer")
    for key in path[1:].split("/"):
        key = key.replace("~1", "/").replace("~0", "~")
        data = data[int(key)] if isinstance(data, list) and key.isdecimal() else data[key]
    if type(data) not in (int, float) or not math.isfinite(data):
        raise ValueError("Expected finite number")
    return data


def mapped_source(rt, spec, sentence):
    """Read a pinned local excerpt or a numeric JSON selector, never a command."""
    source = {k: spec[k] for k in ("id", "title", "scope", "location", "url", "ref_id",
                                    "verification_status", "reading_depth", "read_locator") if k in spec}
    source.update(status="insufficient", reason="缺少可核对的原文。", quote="")
    if not spec.get("path"):
        return source
    relative = spec["path"]
    if Path(relative).is_absolute() or ".." in Path(relative).parts or ":" in relative:
        raise ValueError("Use workspace-relative sources")
    path = rt.safe_path(relative)
    source.update(path=relative, sha256=spec.get("sha256", ""))
    if not path.is_file() or fingerprint(path) != source["sha256"]:
        return dict(source, status="stale", reason=STALE)
    if "pointer" not in spec:
        if path.suffix.lower() not in (".md", ".txt"):
            raise ValueError("Use an indexed text passage or a Markdown/TXT excerpt")
        quote = spec.get("quote", "")
        if not quote or quote not in path.read_text(encoding="utf-8-sig"):
            return source
        status, reason = compare(sentence, quote)
        return dict(source, quote=quote, status=status, reason=spec.get("reason") or reason)
    if path.suffix.lower() != ".json":
        raise ValueError("Numeric selectors require JSON")
    data = document(rt, relative)
    value = pointer(data, spec["pointer"])
    decimals = spec.get("decimals", 1)
    if type(decimals) is not int or not 0 <= decimals <= 12:
        raise ValueError("Invalid decimal places")
    result = f"{value:.{decimals}f}"
    formula = f"{value} ≈ {result}"
    denominator = spec.get("denominator", "")
    if spec.get("subtract"):
        left, right = [pointer(data, key) for key in spec["subtract"]]
        if not math.isclose(left-right, value, abs_tol=1e-9, rel_tol=1e-12):
            return dict(source, status="contradicts", reason="两组均值相减与结果字段不符。")
        formula = f"{left} − {right} = {value} ≈ {result}"
    if spec.get("counts"):
        counts = [pointer(data, key) for key in spec["counts"]]
        if counts != spec.get("expected_counts"):
            return dict(source, status="contradicts", reason="分组样本数与登记值不同。")
    calculation = dict(group=spec["group"], unit=spec["unit"], denominator=denominator,
                       formula=formula, pointer=spec["pointer"], script=spec.get("script", ""),
                       inputs=spec.get("inputs", []), recomputed_at=spec.get("recomputed_at", ""))
    for item in calculation["inputs"]:
        dep = rt.safe_path(item["path"])
        if not dep.is_file() or fingerprint(dep) != item["sha256"]:
            return dict(source, status="stale", reason=STALE)
    # A narrative minus (e.g. 少 187.1) must be explicitly recorded, not inferred.
    marker = spec.get("marker", result)
    literal = re.search(r"(?<![+\-−\d.])" + re.escape(marker) + r"(?!\d|\.\d)", sentence)
    negative = any(token in marker for token in ("−", "-", "少", "低", "less", "lower"))
    if literal and re.search(r"(?:少|少租|减少|降低|下降|低于|minus|less|lower|[−-])\s*$",
                             sentence[:literal.start()], re.I):
        negative = True
    correct = literal and result.lstrip("-") in marker and ((value < 0) == negative)
    return dict(source, calculation=calculation, quote=source["location"] + " · " + result,
                status="supports" if correct else "contradicts",
                reason="结果字段与原句中的数值一致。请核对分组和单位。" if correct else "数字或方向与结果字段不符。")


def load_index(rt):
    path = rt.safe_path(INDEX)
    if not path.exists():
        return [], "MISSING_INDEX"
    try:
        # Use the same legacy migration, schema and integrity checks as Station 01.
        spec = importlib.util.spec_from_file_location("apw_index", SCRIPT_PATHS["fulltext_indexer"])
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        chunks = list(module._read_index(path))
    except (KeyError, TypeError, ValueError, OSError):
        return [], "ERROR"
    return chunks, "OK" if chunks else "EMPTY"


def indexed_source(rt, row, sentence, refs, hashes):
    text = row["text"]
    ref_id = row.get("ref_id") or ""
    ref = refs.get(ref_id, {})
    source = dict(id=row.get("chunk_id") or digest(text.encode()), ref_id=ref_id,
                  title=ref.get("title") or row.get("file_name") or ref_id,
                  location=row.get("anchor") or row.get("section") or "页码待核对",
                  quote=text, sha256=row.get("doc_sha256", ""), chunk_sha256=row.get("chunk_sha256", ""),
                  reading_depth=ref.get("reading_depth", ""), read_locator=ref.get("read_locator", ""),
                  verification_status=ref.get("verification_status", ""), url=ref.get("url", ""),
                  scope=ref.get("limits", ""), status="stale", reason="旧索引或原件不可用，请重新建索引。")
    file = row.get("file_path")
    if str(row.get("index_version")) != "2" or not file or Path(file).is_absolute() or ".." in Path(file).parts or ":" in file:
        return source
    path = rt.safe_path(Path(INDEX).parent / file)
    source["path"] = path.relative_to(rt.workspace).as_posix()
    if path not in hashes:
        hashes[path] = fingerprint(path) if path.is_file() else ""
    if (not hashes[path] or hashes[path] != source["sha256"]
            or digest(text.encode()) != source["chunk_sha256"]):
        return dict(source, reason=STALE)
    binding = ref.get("fulltext_index") or {}
    if any(binding.get(key) and binding[key] != row.get(key) for key in ("doc_sha256", "relative_path")):
        return dict(source, reason=STALE)
    statement = REF_MARK.sub("", sentence).replace(" · ", " ").strip().replace(" .", ".")
    reads = [r for r in ref.get("reading_records", []) if r.get("chunk_id") == source["id"]
             and r.get("doc_sha256") == source["sha256"]]
    source["read_locator"] = " · ".join(
        f"{r['actor']} / {r['recorded_at']} / {r['anchor']}" for r in reads) or "本段没有查阅记录。"
    if not reads and source["reading_depth"] == "FULLTEXT_READ":
        source["reading_depth"] = "本文献有全文阅读标记，本段待核对。"
    source["status"], source["reason"] = compare(statement, text)
    if ref_id and source["status"] == "supports" and (ref.get("needs_recheck") or
            ref.get("verification_status") not in {"API_VERIFIED", "PRIMARY_SOURCE_VERIFIED"}):
        source.update(status="pending", reason="原句匹配，文献身份或原有阅读记录仍需核对。")
    return source


def link(key, claim_id, position, sources, **extra):
    primary = sources[0] if sources else {}
    states = {s["status"] for s in sources}
    status = primary.get("status", "insufficient")
    reason = primary.get("reason", "缺少可核对的原文。")
    if {"supports", "contradicts"} <= states:
        status, reason = "pending", "多个候选片段对同一陈述给出相反结果，请核对。"
    return dict(id=key, claim_id=claim_id, **position, status=status, reason=reason,
                source_id=primary.get("id", ""), sources=sources, decision=None, history=[], **extra)


def build(rt, text: str, run_id: str, *, subject="draft", draft_sha256=None):
    """Prefer explicit bindings; otherwise find cited, ledger-backed and numerical sentences."""
    bindings = document(rt, MAP).get("bindings", [])
    refs = {r["ref_id"]: r for r in document(rt, LITERATURE).get("entries", []) if isinstance(r, dict) and r.get("ref_id")}
    ledger = document(rt, CLAIMS)
    items = {r["evidence_id"]: r for r in ledger.get("evidence_items", []) if isinstance(r, dict) and r.get("evidence_id")}
    claims = {r.get("claim_text") or r.get("statement"): r for r in ledger.get("claims", []) if isinstance(r, dict)}
    chunks, index_status = load_index(rt)
    index = PassageIndex(chunks)
    scoped = {}
    hashes = {}
    links = []
    occupied = set()
    registered = {entry["sentence"] for entry in bindings}
    for i, entry in enumerate(bindings):
        if not entry.get("sentence") or not entry.get("sources"):
            raise ValueError("Incomplete evidence binding")
        position, issue, reason = locate(text, entry)
        if issue and position.get("sentence") in registered:
            # A related claim has its own binding. Do not treat it as a revision.
            continue
        if not position:
            if issue != "ambiguous":
                continue
            position = dict(sentence=entry["sentence"], section="", prefix="", suffix="", start=-1, end=-1)
        occupied.add(position["start"])
        candidates = [mapped_source(rt, s, position["sentence"]) for s in entry["sources"]]
        if len({s["id"] for s in candidates}) != len(candidates):
            raise ValueError("Duplicate source identifiers")
        row = link(f"m{i}", entry["claim_id"], position, candidates, checks=entry.get("checks", []))
        if entry.get("example_sentence"):
            row["example_sentence"] = entry["example_sentence"]
        for rule in row["checks"]:
            if not issue and not any(word in position["sentence"] for word in rule["required"]):
                issue, reason = "stale", rule["reason"]
        if issue:
            row.update(status=issue, reason=reason, original_sentence=entry["sentence"])
        if issue == "ambiguous":
            row["positions"] = [anchor(text, line, start) for line, start in sentences(text)
                                if line == entry["sentence"]]
            occupied.update(place["start"] for place in row["positions"])
        links.append(row)
    for sentence, start in sentences(text):
        if start in occupied:
            continue
        claim = claims.get(sentence) or {}
        cited = list(dict.fromkeys(CITE.findall(sentence) + (claim.get("bound_literature_ref_ids") or [])))
        if not cited and not claim and not (chunks and re.search(r"\d", sentence)) and not warning(sentence):
            continue
        for ref in cited or [None]:
            if ref and ref not in scoped:
                scoped[ref] = PassageIndex([c for c in chunks if c.get("ref_id") == ref])
            hits = scoped.get(ref, index).search(REF_MARK.sub("", sentence))
            sources = [indexed_source(rt, hit, sentence, refs, hashes) for hit in hits]
            if len({s["id"] for s in sources}) != len(sources):
                # A legacy index may reuse a file stem as its passage key.
                for i, source in enumerate(sources):
                    source.update(id=f"legacy-{i}", status="stale", reason="旧片段编号重复，请重新建索引。")
            if ref and not sources:
                metadata = refs.get(ref, {})
                sources.append(dict(id=ref, ref_id=ref, title=metadata.get("title", ref), quote="",
                                    location=metadata.get("read_locator", ""), url=metadata.get("url", ""),
                                    verification_status=metadata.get("verification_status", ""),
                                    reading_depth=metadata.get("reading_depth", ""), status="insufficient",
                                    reason="缺少可核对的原文。"))
            if not ref:
                for eid in claim.get("bound_evidence_ids", []):
                    item = items.get(eid, {})
                    sources.append(dict(id=eid, title=eid, location=item.get("source_location", ""), quote="",
                                        status="insufficient", reason="只有结果位置，需登记结果字段。"))
            row = link(f"a{len(links)}", claim.get("claim_id") or ref or "", anchor(text, sentence, start), sources)
            if not hits and index_status == "ERROR":
                row.update(status="insufficient", reason="索引读取失败，请检查全文索引。")
            elif not hits and index_status == "OK" and ref:
                row["reason"] = "索引中没有匹配这条引文的片段。"
            links.append(row)
    for row in links:
        hint = warning(row["sentence"])
        if hint and row["status"] in {"pending", "insufficient", "supports"}:
            if row["status"] == "supports":
                row["status"] = "pending"
            row["reason"] = hint + " " + row["reason"]
    return dict(schema_version=1, run_id=run_id, revision=0, subject=subject,
                draft_sha256=draft_sha256 or digest(text.encode()), subject_sha256=digest(text.encode()),
                index_status=index_status, links=links)
