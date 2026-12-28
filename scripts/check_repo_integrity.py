#!/usr/bin/env python3
"""Repository integrity checker for CI and local pre-push verification.

Checks:
1. All 9 README*.md files contain all 43 tasks and zero broken local links.
2. Key docs (docs/agent-guide.md, docs/validation/harness-benchmark.md) have zero broken local links.
3. docs/builder/index.html preserves PROMPT_DATA canonical SHA256, has zero <svg> icons and zero banned symbols.
4. Every docs/builder/lib/*.js, inline builder <script>, and scripts/cf_worker_proxy.js passes `node --check`.
5. Pure-JS generated .docx passes Python zipfile CRC + full XML well-formedness verification.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
EXPECTED_PROMPT_SHA256 = "2481cc852059647427cbd335160a787b4552339e35b60ac91693f083eaa0757f"
BANNED_SYMBOLS = ("⚙", "⚠", "🎓", "→")


def _check_markdown_links(md_path: pathlib.Path) -> None:
    txt = md_path.read_text(encoding="utf-8")
    for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", txt):
        if link.startswith(("http://", "https://", "mailto:")):
            continue
        target = (md_path.parent / link).resolve()
        assert target.exists(), f"Broken local link in {md_path.relative_to(REPO_ROOT)}: {link}"


def main() -> int:
    # 1. All 9 READMEs: 43 tasks + zero broken links
    readmes = sorted(REPO_ROOT.glob("README*.md"))
    assert len(readmes) == 9, f"Expected 9 README*.md files, found {len(readmes)}"
    for rm in readmes:
        txt = rm.read_text(encoding="utf-8")
        tasks = set(re.findall(r"(?m)(?:^#{3,4}\s+|<summary><strong>)(\d+\.\d+)\b", txt))
        assert len(tasks) == 43, f"{rm.name} has {len(tasks)} tasks != 43"
        _check_markdown_links(rm)

    for extra_doc in (
        REPO_ROOT / "docs" / "agent-guide.md",
        REPO_ROOT / "docs" / "takeover-guide.md",
        REPO_ROOT / "docs" / "validation" / "harness-benchmark.md",
    ):
        if extra_doc.exists():
            _check_markdown_links(extra_doc)

    # 2. Builder HTML invariants
    html_path = REPO_ROOT / "docs" / "builder" / "index.html"
    html = html_path.read_text(encoding="utf-8")
    assert "<svg" not in html, "Unexpected <svg> element in docs/builder/index.html"
    for sym in BANNED_SYMBOLS:
        assert sym not in html, f"Banned decorative symbol {sym!r} found in docs/builder/index.html"

    m = re.search(r"const PROMPT_DATA = (\{.*?\});", html, re.S)
    assert m, "PROMPT_DATA missing in docs/builder/index.html"
    sha = hashlib.sha256(
        json.dumps(json.loads(m.group(1)), ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    assert sha == EXPECTED_PROMPT_SHA256, f"PROMPT_DATA SHA256 mismatch: {sha}"

    # 3. JS syntax checks via Node
    lib_dir = REPO_ROOT / "docs" / "builder" / "lib"
    js_files = sorted(lib_dir.glob("*.js"))
    assert len(js_files) >= 6, f"Expected >= 6 builder lib JS files, found {[f.name for f in js_files]}"
    for jsf in js_files:
        r = subprocess.run(["node", "--check", str(jsf)], capture_output=True, text=True)
        assert r.returncode == 0, f"{jsf.name} syntax error: {r.stderr}"

    inline_scripts = [s for s in re.findall(r"<script(?:\s+[^>]*)?>(.*?)</script>", html, re.S) if s.strip()]
    assert len(inline_scripts) >= 1, "No inline <script> found in docs/builder/index.html"
    for i, script_body in enumerate(inline_scripts):
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write(script_body)
            tp = pathlib.Path(tf.name)
        try:
            r = subprocess.run(["node", "--check", str(tp)], capture_output=True, text=True)
            assert r.returncode == 0, f"Inline script #{i} syntax error: {r.stderr}"
        finally:
            tp.unlink(missing_ok=True)

    cf_proxy = REPO_ROOT / "scripts" / "cf_worker_proxy.js"
    if cf_proxy.exists():
        r_cf = subprocess.run(
            ["node", "--input-type=module", "--check"],
            input=cf_proxy.read_text(encoding="utf-8"),
            capture_output=True,
            text=True,
        )
        assert r_cf.returncode == 0, f"cf_worker_proxy.js syntax error: {r_cf.stderr}"

    # 4. Pure-JS OOXML .docx integrity check via Python zipfile + XML parser
    with tempfile.TemporaryDirectory() as tmp:
        out_docx = pathlib.Path(tmp) / "integrity.docx"
        exporter_path = str(lib_dir / "export_docx_tex.js")
        gen_js = (
            f"const fs=require('fs'), ex=require({exporter_path!r});"
            "const b=ex.buildDocxBytes({title:'CI 核验',markdown:'# 引言\\n\\n正文 **288** 份。\\n\\n| 组别 | 均分 |\\n|---|---|\\n| 对照 | 75.2 |'});"
            f"fs.writeFileSync({str(out_docx)!r}, Buffer.from(b));"
        )
        r_doc = subprocess.run(["node", "-e", gen_js], capture_output=True, text=True)
        assert r_doc.returncode == 0, f"DOCX generation failed: {r_doc.stderr}"
        with zipfile.ZipFile(out_docx, "r") as zf:
            assert zf.testzip() is None, "DOCX ZIP CRC check failed"
            names = set(zf.namelist())
            assert {"[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml"}.issubset(names)
            for nm in names:
                ET.fromstring(zf.read(nm))

    print(
        f"REPO_INTEGRITY_OK (9 READMEs x 43 tasks, {len(js_files)} lib JS, PROMPT_DATA SHA256 verified, OOXML DOCX valid)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
