"""Rank supplied passages locally. Optional web discovery produces leads only."""
from __future__ import annotations

import json
import re
import subprocess
import sys

from harness.retrieval import PassageIndex
from harness.tools import SCRIPT_PATHS


def _paragraphs(ref_id, text):
    """Keep original line endings and skip headings, which are not evidence by themselves."""
    start, lines = 1, []
    for number, raw in enumerate(text.splitlines(keepends=True), 1):
        line = raw.strip()
        if not line or re.match(r"^#{1,6}\s+", line):
            if lines:
                yield dict(ref_id=ref_id, line=start, text="".join(lines).strip())
                lines.clear()
        else:
            if not lines:
                start = number
            lines.append(raw)
    if lines:
        yield dict(ref_id=ref_id, line=start, text="".join(lines).strip())


def rank_sources(files: dict[str, str], queries: list[str], *, limit=6) -> list[dict]:
    """Give each query a turn to select its next unseen hit, without padding the list."""
    if (not isinstance(files, dict) or not isinstance(queries, list)
            or any(not isinstance(q, str) for q in queries) or type(limit) is not int or limit < 0):
        raise ValueError("请提供材料字典、检索词列表和非负整数上限。")
    passages = []
    for ref_id, text in files.items():
        if (not isinstance(ref_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}", ref_id)
                or not isinstance(text, str)):
            raise ValueError("每份材料须提供简短的英文或数字编号和原文。")
        passages.extend(_paragraphs(ref_id, text))
    index = PassageIndex(passages)
    queues = [iter(index.search(q, limit=limit)) for q in dict.fromkeys(queries) if q.strip()]
    result, seen = [], set()
    while len(result) < limit:
        before = len(result)
        for queue in queues:
            for hit in queue:
                key = hit["ref_id"], hit["line"]
                if key not in seen:
                    seen.add(key)
                    result.append(dict(ref_id=key[0], line=key[1], quote=hit["text"]))
                    break
            if len(result) == limit:
                break
        if len(result) == before:
            break
    return result


def _candidate(entry):
    if not isinstance(entry, dict):
        raise ValueError("Invalid metadata")
    title, doi, year = entry.get("title"), entry.get("doi"), entry.get("year")
    tag, sources = entry.get("polarity_tag"), entry.get("sources_matched")
    if (not isinstance(title, str) or not title.strip()
            or (doi is not None and not isinstance(doi, str))
            or (year is not None and type(year) is not int)
            or tag not in ("PRIMARY_QUERY", "COUNTER_OR_ALT_QUERY")
            or not isinstance(sources, list) or not sources
            or any(source not in ("openalex", "crossref") for source in sources)):
        raise ValueError("Invalid metadata")
    return dict(title=title, year=year, doi=doi, polarity_tag=tag, sources_matched=sources)


def discover(query: str, counter_query: str) -> dict:
    """Call the existing search CLI on explicit request. Never archive raw diagnostics."""
    def error(reason):
        return dict(status="ERROR", reason=reason, candidates=[])

    if any(not isinstance(q, str) or not q.strip() or len(q) > 300 or not q.isprintable()
           for q in (query, counter_query)):
        raise ValueError("主检索词和反向检索词均须为 1 到 300 个可打印字符。")
    args = [sys.executable, "-B", "-X", "utf8", str(SCRIPT_PATHS["lit_search_verify"]), "search",
            "--query=" + query, "--counter-query=" + counter_query,
            "--sources", "openalex,crossref", "--max-results", "4"]
    try:
        proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=55)
    except subprocess.TimeoutExpired:
        return error("在线检索超时，可稍后重试。")
    except OSError:
        return error("无法启动检索脚本，请检查本地安装。")
    if proc.returncode:
        return error("检索脚本未成功完成。")
    try:
        data = json.loads(proc.stdout)
        if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
            raise ValueError("Invalid ledger")
        if data.get("capability_state") != "ONLINE_API_VERIFIED":
            return error("未收到可用的在线检索结果，请检查网络或服务状态。")
        candidates = [_candidate(row) for row in data["entries"]]
    except (ValueError, TypeError):
        return error("在线检索返回的数据格式异常。")
    if data.get("source_diagnostics"):
        return dict(status="PARTIAL", reason="部分检索请求失败。已有题录仅供查找原文。", candidates=candidates)
    if not candidates:
        return dict(status="NO_MATCH", reason="检索已完成，未找到匹配的题录。", candidates=[])
    return dict(status="OK", reason="题录仅供查找原文，引用前请核实内容。", candidates=candidates)
