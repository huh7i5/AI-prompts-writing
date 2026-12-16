"""Bind generated figures to their input data and verify the manuscript that travels with them."""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import re
import zipfile
from pathlib import Path

from harness.reading import parse, read
from harness.verified_tables import check_verified_tables

INDEX = "02_evidence/figures.json"
PACKAGE = "06_submission/research.zip"
PREVIEW = "06_submission/preview.html"
FORMATS = ("png", "svg")
MARKER = "<!-- study-results -->"


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def draw(session, charts):
    """Store canonical chart data once. Drafts and exports use the same relative links."""
    from harness.study_figures import render
    entries = []
    for chart in charts:
        key = chart["id"]
        if not re.fullmatch(r"[a-z][a-z0-9-]*", key) or any(e["id"] == key for e in entries):
            raise ValueError("每张图需要唯一的英文标识。")
        images = render(chart)
        checksums = {}
        for ext in FORMATS:
            session.keep(f"04_drafts/figures/{key}.{ext}", images[ext])
            checksums[ext] = _digest(images[ext])
        entries.append(dict(id=key, chart=chart, sha256=checksums))
    session.keep(INDEX, dict(schema_version=1, figures=entries))
    return entries


def blocks(entries):
    for number, item in enumerate(entries, 1):
        key, chart = item["id"], item["chart"]
        yield (f"![图 {number}](figures/{key}.png)\n\n"
               f"**图 {number}　{chart['title']}**　{chart['caption']}")


def results(analysis, entries, *, include_notes=True):
    """Pair each verified table with the plot of the corresponding experiment."""
    tables = analysis["verified_tables"]["tables"]
    if len(tables) != len(entries) or len(tables) != len(analysis["table_markdown"]):
        raise ValueError("结果表和绘图清单无法逐项对应。")
    sections = ["# " + analysis["title"]] if include_notes else []
    for n, (table, rows, block) in enumerate(zip(tables, analysis["table_markdown"], blocks(entries)), 1):
        if include_notes:
            sections.extend(["## " + entries[n-1]["chart"]["title"], analysis["sections"][n-1]])
        sections.extend([f"**表 {n}　{table['name']}**", rows, block])
    if analysis.get("credit"):
        sections.append("**数据来源**　" + analysis["credit"])
    return "\n\n".join(sections)


def insert(draft, block):
    """Only the local renderer writes numeric tables, figure paths and captions."""
    before, head, rest = draft.partition("\n## 结果\n")
    body, end, after = rest.partition("\n## 讨论\n")
    if not head or not end:
        return draft  # The normal section and table gates will report this.
    if body.count(MARKER) == 1:
        body = body.replace(MARKER, "\n" + block + "\n")
    else:
        body = body.rstrip() + "\n\n" + block + "\n"
    return before + head + body.rstrip() + "\n" + end + after


def _files(entries):
    seen = set()
    for entry in entries:
        key = entry["id"]
        if key in seen or not re.fullmatch(r"[a-z][a-z0-9-]*", key) or key != entry["chart"]["id"]:
            raise ValueError("图表清单标识无效。")
        seen.add(key)
        for suffix in FORMATS:
            yield f"figures/{key}.{suffix}", entry["sha256"][suffix]


def _parser():
    try:
        from markdown_it import MarkdownIt
    except ImportError as exc:
        raise ValueError("图文预览需要 markdown-it-py。请安装 requirements-research.txt。") from exc
    return MarkdownIt("commonmark", {"html": False}).enable("table")


def preview(files, filename):
    """Render a portable, script-free page. Embed only verified, local PNGs."""
    parser = _parser()
    tokens = parser.parse(files[filename].decode("utf-8"))
    for token in tokens:
        for item in token.children or []:
            if item.type == "image":
                name = item.attrGet("src")
                if name not in files or not name.endswith(".png"):
                    raise ValueError("预览只允许使用清单中的本地 PNG。")
                item.attrSet("src", "data:image/png;base64," + base64.b64encode(files[name]).decode("ascii"))
    title = "论文预览" if filename == "paper.md" else "研究结果与配图"
    content = parser.renderer.render(tokens, parser.options, {})
    header = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'">
<style>
body{margin:auto;max-width:900px;padding:32px 5% 64px;font:17px/1.85 system-ui,sans-serif;color:#1a3442;overflow-wrap:anywhere}
h1,h2,h3{line-height:1.4;margin:1.6em 0 .6em}h1{font-size:1.8em;margin-top:0}
table{width:100%;border-collapse:collapse;font-size:.94em;font-variant-numeric:tabular-nums}
th,td{padding:.38em .65em;border-bottom:1px solid #cfdee2;text-align:left}
th{background:#ecf4f6}img{display:block;max-width:100%;height:auto;margin:1.7em auto .3em}
img,table,tr{break-inside:avoid}p:has(img),h1,h2,h3{break-after:avoid}
a{color:#126884}pre{white-space:pre-wrap}strong{color:#0e586c}
@media(max-width:600px){body{font-size:15px}table{display:block;overflow:auto}th,td{white-space:nowrap}}
@media print{body{font-size:11pt;padding:0}}
</style>"""
    return (header + f"<title>{title}</title><main>" + content + "</main></html>\n").encode()


def check_figures(root, draft):
    """Return blockers if images are stale, missing, moved, duplicated or unregistered."""
    index = root / INDEX
    errors = []

    def flag(message):
        errors.append(dict(code="STUDY_FIGURE", severity="BLOCKER", detail=message))

    if not index.exists():
        if "](figures/" in draft or (root / "04_drafts/results.md").exists():
            flag("找不到绘图清单。")
        return errors
    entries = parse(read(index))["figures"]
    expected = [f"figures/{e['id']}.png" for e in entries]
    visible = re.sub(r"<!--.*?(?:-->|\Z)", "", draft, flags=re.S)
    refs = [item.attrGet("src") for token in _parser().parse(visible)
            for item in token.children or [] if item.type == "image"]
    if not entries or refs != expected or MARKER in draft or any(visible.count(b) != 1 for b in blocks(entries)):
        flag("请逐一核对结果中的图、顺序、图注和路径。")
    for name, digest in _files(entries):
        file = root / "04_drafts" / name
        if file.resolve() != file or not file.is_file() or _digest(file.read_bytes()) != digest:
            flag(f"图片缺失或与计算时不同。{name}")
    return errors


def _payload(root, filename):
    """Restrict the bundle to results, plots and plotting values. No prompts, library or raw CSV."""
    if filename not in ("paper.md", "results.md"):
        raise ValueError("未识别的研究稿件。")
    path = root / "04_drafts" / filename
    draft = read(path)
    issues = check_verified_tables(root, draft, require_all=True) + check_figures(root, draft)
    if issues:
        raise ValueError(issues[0]["detail"])
    files = {filename: path.read_bytes(), "figures.json": (root / INDEX).read_bytes()}
    entries = parse(read(root / INDEX))["figures"]
    for name, digest in _files(entries):
        data = (root / "04_drafts" / name).read_bytes()
        if _digest(data) != digest:
            raise ValueError(f"打包时图片发生了变化。{name}")
        files[name] = data
    return files


def package(session, filename):
    files = _payload(session.root, filename)
    session.keep(PREVIEW, preview(files, filename))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as output:
        for name, data in files.items():
            output.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
    session.keep(PACKAGE, buffer.getvalue())
    verify(session.root)


def verify(root):
    root = Path(root).resolve()
    with zipfile.ZipFile(root / PACKAGE) as archive:
        names = archive.namelist()
        mode = parse(read(root / "study.json"))["mode"]
        expected = _payload(root, "results.md" if mode == "prepare" else "paper.md")
        if (root / PREVIEW).read_bytes() != preview(expected, "results.md" if mode == "prepare" else "paper.md"):
            raise ValueError("单页预览与正文或配图不一致。")
        if sorted(names) != sorted(expected) or any(archive.read(k) != v for k, v in expected.items()):
            raise ValueError("交付包内的文稿、图或绘图数据与工作区不一致。")
    return len(parse(read(root / INDEX))["figures"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    try:
        print(f"已核对交付包中的正文、结果表和 {verify(parser.parse_args().workspace)} 张图。")
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        parser.error(str(error))
