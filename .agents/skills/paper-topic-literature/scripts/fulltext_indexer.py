#!/usr/bin/env python3
"""Index local sources, find versioned passages and record explicit reading (Station 01).

Indexing alone never changes reading depth or confirms support for a claim.
The optional PDF readers preserve page numbers. The standard library fallback
can extract simple text streams but cannot reconstruct page boundaries.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __name__ == "__main__" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if __name__ == "__main__" and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

INDEX_VERSION = "2"
SUPPORTED_TEXT_EXTS = {".md", ".markdown", ".txt", ".tex", ".html", ".htm", ".rst"}
PAGE_MARKER_REGEX = re.compile(r"^\s*(?:---|===)?\s*(?:page|第)\s*(\d+)\s*(?:页)?\s*(?:---|===)?\s*$", re.IGNORECASE)


def _split_paragraphs(text: str) -> list[str]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    raw_paras = re.split(r"\n\s*\n+", normalized)
    cleaned: list[str] = []
    for p in raw_paras:
        collapsed = re.sub(r"\s+", " ", p).strip()
        if collapsed:
            cleaned.append(collapsed)
    return cleaned


def _extract_pdf_pages_pymupdf(pdf_path: Path) -> tuple[list[tuple[int, str]] | None, str | None]:
    try:
        import pymupdf  # type: ignore
    except ImportError:
        return None, None
    pages: list[tuple[int, str]] = []
    with pymupdf.open(str(pdf_path)) as doc:
        for idx, page in enumerate(doc, start=1):
            pages.append((idx, page.get_text("text") or ""))
    return pages, "pymupdf"


def _extract_pdf_pages_pypdf(pdf_path: Path) -> tuple[list[tuple[int, str]] | None, str | None]:
    reader_cls = None
    backend = None
    try:
        from pypdf import PdfReader  # type: ignore

        reader_cls = PdfReader
        backend = "pypdf"
    except ImportError:
        try:
            from PyPDF2 import PdfReader  # type: ignore

            reader_cls = PdfReader
            backend = "PyPDF2"
        except ImportError:
            return None, None

    reader = reader_cls(str(pdf_path))
    pages: list[tuple[int, str]] = []
    for idx, page in enumerate(reader.pages, start=1):
        pages.append((idx, page.extract_text() or ""))
    return pages, backend


def _extract_pdf_pages_pdftotext(pdf_path: Path) -> tuple[list[tuple[int, str]] | None, str | None]:
    exe = shutil.which("pdftotext")
    if not exe:
        return None, None
    proc = subprocess.run(
        [exe, "-enc", "UTF-8", str(pdf_path), "-"],
        capture_output=True,
        check=False,
        timeout=60,
    )
    if proc.returncode != 0:
        return None, None
    raw = proc.stdout.decode("utf-8", errors="replace")
    raw_pages = raw.split("\f")
    if raw_pages and not raw_pages[-1].strip():
        raw_pages.pop()
    return [(idx, txt) for idx, txt in enumerate(raw_pages, start=1)], "pdftotext"


def _extract_pdf_pages_stdlib(pdf_path: Path) -> tuple[list[tuple[int | None, str]], str]:
    """Best-effort pure Python stdlib text extractor for simple/unencrypted PDF content streams."""
    data = pdf_path.read_bytes()
    streams: list[bytes] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL):
        chunk = m.group(1)
        try:
            streams.append(zlib.decompress(chunk))
        except zlib.error:
            streams.append(chunk)

    extracted_segments: list[str] = []
    for st in streams:
        if b"BT" not in st and b"Tj" not in st and b"TJ" not in st:
            continue
        # Extract literal strings inside (...) before Tj/TJ
        literals = re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*(?:Tj|')", st)
        array_groups = re.findall(rb"\[(.*?)\]\s*TJ", st, re.DOTALL)
        for arr in array_groups:
            literals.extend(re.findall(rb"\(([^()\\]*(?:\\.[^()\\]*)*)\)", arr))
        if literals:
            decoded_parts: list[str] = []
            for raw_lit in literals:
                raw_lit = (
                    raw_lit.replace(rb"\(", b"(")
                    .replace(rb"\)", b")")
                    .replace(rb"\\", b"\\")
                    .replace(rb"\n", b"\n")
                )
                decoded_parts.append(raw_lit.decode("utf-8", errors="ignore"))
            extracted_segments.append(" ".join(decoded_parts))

    combined = "\n\n".join(s.strip() for s in extracted_segments if s.strip())
    if not combined:
        return [], "stdlib-pdf-none"
    return [(None, combined)], "stdlib-pdf"


def extract_document_pages(path: Path) -> tuple[list[tuple[int | None, str]], str]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        for fn in (_extract_pdf_pages_pymupdf, _extract_pdf_pages_pypdf, _extract_pdf_pages_pdftotext):
            try:
                pages, backend = fn(path)
            except Exception:  # Optional libraries use different exception classes for unreadable PDFs.
                continue
            if pages and backend and any(text.strip() for _, text in pages):
                return pages, backend
        return _extract_pdf_pages_stdlib(path)

    raw_text = path.read_text(encoding="utf-8-sig")
    if ext in (".html", ".htm"):
        raw_text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_text, flags=re.DOTALL | re.IGNORECASE)
        raw_text = re.sub(r"</(p|div|li|h[1-6]|tr|br)\s*>", "\n\n", raw_text, flags=re.IGNORECASE)
        raw_text = html.unescape(re.sub(r"<[^>]+>", " ", raw_text))
    elif ext == ".tex":
        raw_text = re.sub(r"(?m)^%.*$", "", raw_text)

    if "\f" in raw_text:
        parts = raw_text.split("\f")
        if not parts[-1].strip():
            parts.pop()
        return [(i, p) for i, p in enumerate(parts, start=1)], "text-formfeed"

    # Detect explicit page markers like "--- Page 2 ---" or "第 2 页"
    pages_dict: dict[int | None, list[str]] = {}
    cur_page = None
    for line in raw_text.splitlines():
        pm = PAGE_MARKER_REGEX.match(line)
        if pm:
            cur_page = int(pm.group(1)) or None
            continue
        pages_dict.setdefault(cur_page, []).append(line)
    return [(pno, "\n".join(lines)) for pno, lines in pages_dict.items()], f"text-{ext.lstrip('.')}"


def _tokenize(text: str) -> set[str]:
    en = {w.lower().replace("−", "-") for w in re.findall(r"[A-Za-z]{2,}|[+−-]?\d+(?:\.\d+)?%?", text)}
    zh_chunks = re.findall(r"[\u4e00-\u9fff]{2,}", text)
    zh_bi: set[str] = set()
    for chunk in zh_chunks:
        zh_bi.add(chunk)
        for i in range(len(chunk) - 1):
            zh_bi.add(chunk[i : i + 2])
    return en | zh_bi


def _norm_key(s: str) -> str:
    return "".join(char for char in s.casefold() if char.isalnum())


def _doc_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for part in iter(lambda: source.read(1 << 20), b""):
            digest.update(part)
    return digest.hexdigest()


def _chunk_id(chunk: dict[str, Any]) -> str:
    # Use an unambiguous sequence rather than concatenating stems or positions.
    identity = [chunk[key] for key in (
        "index_version", "extractor_backend", "relative_path", "file_path",
        "doc_sha256", "page", "section", "para", "chunk_sha256",
    )]
    return hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()


def _index_document(path: Path, root: Path, index_dir: Path) -> tuple[dict, list[dict]]:
    relative = path.relative_to(root).as_posix()
    source = path.resolve()
    doc = {
        "index_version": INDEX_VERSION, "file_name": path.name, "file_stem": path.stem,
        "relative_path": relative, "doc_sha256": None, "extractor_backend": None,
        "file_path": source.relative_to(index_dir).as_posix() if source.is_relative_to(index_dir) else None,
    }
    try:
        if not source.is_relative_to(root):
            raise ValueError("Source points outside the input directory")
        doc["doc_sha256"] = _doc_hash(path)
        pages, doc["extractor_backend"] = extract_document_pages(path)
        if doc["doc_sha256"] != _doc_hash(path):
            raise ValueError("Source changed during extraction")
    except (ValueError, OSError) as exc:
        return {**doc, "status": "ERROR", "error": type(exc).__name__, "chunks_count": 0}, []

    chunks = []
    section = None
    for page_no, text in pages:
        if path.suffix.lower() in {".md", ".markdown"}:
            text = re.sub(r"(?m)^(#{1,6}[ \t]+[^\n]+)$", r"\n\n\1\n\n", text)
        for para_no, paragraph in enumerate(_split_paragraphs(text), start=1):
            heading = re.match(r"^#{1,6}\s+(.+)$", paragraph)
            if heading:
                section = heading[1][:160]
            if page_no is not None:
                locator = f"p.{page_no}, "
            else:
                locator = f"{section}, " if section else ""
            chunk = {
                **doc, "ref_id": None, "page": page_no, "section": section, "para": para_no,
                "anchor": f"[{relative}, {locator}para.{para_no}]",
                "char_count": len(paragraph), "text": paragraph,
                "chunk_sha256": hashlib.sha256(paragraph.encode("utf-8")).hexdigest(),
            }
            chunk["chunk_id"] = _chunk_id(chunk)
            chunks.append(chunk)

    status = "INDEXED" if chunks else ("NEEDS_OCR_OR_PDF_BACKEND" if path.suffix.lower() == ".pdf" else "EMPTY")
    return {
        **doc, "status": status, "chunks_count": len(chunks),
        "pages_count": len(pages) if pages and all(p is not None for p, _ in pages) else None,
        "total_chars": sum(ch["char_count"] for ch in chunks),
        "sample_header": chunks[0]["text"][:500] if chunks else "",
    }, chunks


def _index_state(doc: dict) -> dict:
    return {k: doc[k] for k in ("status", "relative_path", "file_path", "doc_sha256", "index_version",
                                 "extractor_backend", "chunks_count")}


def _sync_ledger(ledger: dict, docs: list[dict], chunks: list[dict]) -> None:
    # Only an explicit path or a unique exact key can propose a source. Never infer
    # a match from a title, a substring or a DOI appearing in a bibliography.
    proposals: dict[str, list[dict]] = {}
    by_stem: dict[str, list[str]] = {}
    passages: dict[str, list[dict]] = {}
    by_path = {doc["relative_path"]: doc for doc in docs}
    for path, doc in by_path.items():
        by_stem.setdefault(_norm_key(doc["file_stem"]), []).append(path)
    for chunk in chunks:
        passages.setdefault(chunk["relative_path"], []).append(chunk)
    for entry in ledger["entries"]:
        rid = _norm_key(entry.get("ref_id", ""))
        known_path = (entry.get("fulltext_path") or entry.get("fulltext_file") or "").replace("\\", "/")
        if known_path:
            matches = [known_path] if known_path in by_path else []
        else:
            matches = by_stem.get(rid, []) if rid else []
        if (not matches and not known_path and not entry.get("fulltext_index")
                and entry.get("url") and entry.get("read_locator")):
            continue  # Preserve directly reviewed online sources outside this local index.
        if entry.get("reading_depth") == "FULLTEXT_READ":
            entry["needs_recheck"] = True
        if len(matches) == 1:
            proposals.setdefault(matches[0], []).append(entry)
        elif matches:
            entry["fulltext_index"] = {"status": "AMBIGUOUS"}
        elif known_path or "fulltext_index" in entry:
            entry["fulltext_index"] = {"status": "MISSING"}

    for path, candidates in proposals.items():
        if len(candidates) != 1:
            for entry in candidates:
                entry["fulltext_index"] = {"status": "AMBIGUOUS"}
            continue
        entry = candidates[0]
        entry["fulltext_index"] = _index_state(by_path[path])
        current_ids = set()
        for chunk in passages.get(path, []):
            chunk["ref_id"] = entry["ref_id"]
            current_ids.add(chunk["chunk_id"])
        if entry.get("reading_depth") == "FULLTEXT_READ":
            entry["needs_recheck"] = not any(
                record.get("chunk_id") in current_ids and record.get("actor") and record.get("recorded_at")
                for record in entry.get("reading_records", [])
            )


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp_path = Path(tmp.name)
    try:
        temp_path.write_text(text, encoding="utf-8")
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def _dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def cmd_index(args: argparse.Namespace) -> int:
    source = Path(args.input).resolve()
    supported = SUPPORTED_TEXT_EXTS | {".pdf"}
    if source.is_file() and source.suffix.lower() in supported:
        files = [source]
        root = source.parent
    elif source.is_dir():
        files = [p for p in sorted(source.rglob("*")) if p.is_file() and p.suffix.lower() in supported]
        root = source
    else:
        raise ValueError("Expected a supported document or a directory")

    index = Path(args.out_jsonl).resolve()
    outputs = [index] + [Path(p).resolve() for p in (args.out_manifest, args.out_ledger or args.ledger) if p]
    if len(set(outputs)) != len(outputs) or set(outputs).intersection(files):
        raise ValueError("Select distinct outputs that do not overwrite the original documents")
    if args.ledger and Path(args.ledger).resolve() in {index, Path(args.out_manifest).resolve()}:
        raise ValueError("The input ledger must not be overwritten by the index or its manifest")
    chunks, docs = [], []
    for path in files:
        doc, passages = _index_document(path, root, index.parent)
        docs.append(doc)
        chunks.extend(passages)

    if args.ledger:
        ledger = json.loads(Path(args.ledger).read_text(encoding="utf-8-sig"))
        _sync_ledger(ledger, docs, chunks)
    summary = {
        "index_version": INDEX_VERSION,
        "indexed_files": sum(doc["status"] == "INDEXED" for doc in docs),
        "total_chunks": len(chunks), "out_jsonl": str(args.out_jsonl),
        "upgraded_to_fulltext_read": [],  # Retained for legacy CLI clients.
        "documents": docs,
    }
    _atomic_write(index, "".join(json.dumps(ch, ensure_ascii=False) + "\n" for ch in chunks))
    if args.ledger:
        _atomic_write(Path(args.out_ledger or args.ledger), _dump(ledger))
    if args.out_manifest:
        _atomic_write(Path(args.out_manifest), _dump(summary))
    print(_dump(summary), end="")
    return 0


def _read_index(path: Path):
    with path.open(encoding="utf-8-sig") as stream:
        for n, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            chunk = json.loads(line)
            if not isinstance(chunk, dict) or not all(
                isinstance(chunk.get(key), str) for key in ("file_name", "anchor", "text")
            ):
                raise ValueError(f"Invalid passage at line {n}")
            if "index_version" not in chunk:
                # Legacy paths could be absolute and page 1 was sometimes fabricated.
                chunk["file_path"] = None
                if chunk.get("page") == 1:
                    chunk["page"] = None
                    chunk["anchor"] = f"[{chunk['file_name']}, para.{chunk.get('para', '?')}]"
            elif (chunk["index_version"] != INDEX_VERSION or
                  hashlib.sha256(chunk["text"].encode("utf-8")).hexdigest() != chunk["chunk_sha256"] or
                  _chunk_id(chunk) != chunk["chunk_id"]):
                raise ValueError(f"Unsupported or inconsistent passage at line {n}. Rebuild the index.")
            yield chunk


def _check_source(chunk: dict, index: Path, hashes: dict) -> bool:
    file = chunk.get("file_path")
    if not file or ":" in file or Path(file).is_absolute() or ".." in Path(file).parts:
        return False
    path = (index.parent / file).resolve()
    if not path.is_relative_to(index.parent) or not path.is_file():
        return False
    if path not in hashes:
        hashes[path] = _doc_hash(path)
    return hashes[path] == chunk["doc_sha256"]


def cmd_record_read(args: argparse.Namespace) -> int:
    """Record the named reader's action, without deciding which claims it supports."""
    index = Path(args.index).resolve()
    ledger_path = Path(args.ledger)
    ledger = json.loads(ledger_path.read_text(encoding="utf-8-sig"))
    entries = [e for e in ledger["entries"] if e.get("ref_id") == args.ref_id]
    if len(entries) != 1 or not args.actor.strip():
        raise ValueError("Specify a unique ref_id and the name of the reader")
    entry = entries[0]
    state = entry.get("fulltext_index", {})
    requested = set(args.chunk_id)
    selected = [ch for ch in _read_index(index) if ch.get("chunk_id") in requested]
    if len(selected) != len(requested) or {ch["chunk_id"] for ch in selected} != requested:
        raise ValueError("Select distinct passages from the current index")
    hashes = {}
    timestamp = datetime.now(timezone.utc).isoformat()
    for ch in selected:
        if (state.get("status") != "INDEXED" or ch.get("ref_id") != args.ref_id or
                any(ch.get(k) != state.get(k) for k in ("doc_sha256", "relative_path", "file_path",
                                                         "index_version", "extractor_backend")) or
                not _check_source(ch, index, hashes)):
            raise ValueError("Source changed or cannot be verified. Check fulltext_path and rebuild the local index.")
        record = {k: ch[k] for k in ("chunk_id", "doc_sha256", "chunk_sha256", "relative_path", "index_version",
                                      "extractor_backend", "page", "para", "section", "anchor")}
        entry.setdefault("reading_records", []).append({**record, "actor": args.actor.strip(), "recorded_at": timestamp})

    entry["reading_depth"] = "FULLTEXT_READ"
    entry["needs_recheck"] = False
    _atomic_write(ledger_path, _dump(ledger))
    print(_dump({"ref_id": args.ref_id, "recorded_at": timestamp, "recorded": len(selected)}), end="")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    index = Path(args.index).resolve()
    if not index.exists():
        print(_dump({"status": "MISSING_INDEX", "total_hits": 0, "top_hits": []}), end="")
        return 1
    query = args.query.strip().lower()
    if not query or args.top_k < 1:
        raise ValueError("Supply a non-empty query and a positive result limit")
    q_tokens = _tokenize(query)
    file_filter = args.file_filter.strip().lower()
    scored = []
    has_chunks = False
    for chunk in _read_index(index):
        has_chunks = True
        if file_filter not in (chunk.get("relative_path") or chunk["file_name"]).lower():
            continue
        text = chunk["text"]
        score = len(q_tokens & _tokenize(text)) + (3.0 if query in text.lower() else 0)
        if score:
            scored.append((score, chunk))
    if not has_chunks:
        raise ValueError("Empty index. Check the extraction report or provide an OCR transcript.")

    scored.sort(key=lambda pair: pair[0], reverse=True)
    hits = []
    hashes = {}
    for score, chunk in scored[:args.top_k]:
        hit = {k: chunk.get(k) for k in (
            "chunk_id", "file_name", "relative_path", "file_path", "ref_id", "anchor", "page", "section",
            "para", "doc_sha256", "chunk_sha256", "index_version", "extractor_backend",
        )}
        hit.update(score=score, excerpt=chunk["text"], needs_recheck=not _check_source(chunk, index, hashes))
        hits.append(hit)
    print(_dump({"status": "OK" if hits else "NO_MATCH", "query": args.query,
                 "total_hits": len(scored), "top_hits": hits}), end="")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Local full-text indexer & page/paragraph anchor searcher.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_idx = sub.add_parser("index", help="Index local PDF/Markdown/TXT full-text papers into anchored chunks.")
    p_idx.add_argument("--input", required=True, help="File or directory containing local full-text files.")
    p_idx.add_argument("--out-jsonl", required=True, help="Put the index above the source folder to allow local version checks.")
    p_idx.add_argument("--out-manifest", default="", help="Optional manifest JSON path.")
    p_idx.add_argument("--ledger", default="", help="Update index status in a literature ledger, preserving reading depth.")
    p_idx.add_argument("--out-ledger", default="", help="Optional path for updated ledger (defaults to --ledger in-place).")

    p_search = sub.add_parser("search", help="Search indexed full-text chunks and retrieve verbatim page/paragraph anchors.")
    p_search.add_argument("--index", required=True, help="Path to fulltext_chunks.jsonl.")
    p_search.add_argument("--query", required=True, help="Keywords or claim to locate inside full texts.")
    p_search.add_argument("--file-filter", default="", help="Optional substring filter on the relative path.")
    p_search.add_argument("--top-k", type=int, default=6, help="Maximum matching chunks to return.")

    p_record = sub.add_parser("record-read", help="Record passages actually read from a verified local file.")
    p_record.add_argument("--index", required=True)
    p_record.add_argument("--ledger", required=True)
    p_record.add_argument("--ref-id", required=True)
    p_record.add_argument("--chunk-id", action="append", required=True, help="Repeat for each passage read.")
    p_record.add_argument("--actor", required=True, help="Author or agent that read the selected passages.")

    args = parser.parse_args()
    try:
        return {"index": cmd_index, "search": cmd_search, "record-read": cmd_record_read}[args.command](args)
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        print(_dump({"status": "ERROR", "error": str(exc), "total_hits": 0, "top_hits": []}), end="")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
