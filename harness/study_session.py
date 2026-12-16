"""Immutable local study checkpoints. An offline replay never calls a model."""
from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from harness.independent_review import distinct
from harness.reading import ask, parse, read, sha, text_field
from harness.study_readiness import validate_questions


def encode(value):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    return (value.rstrip() + "\n").encode()


def project_inputs(path):
    project = parse(read(path))
    if not isinstance(project, dict) or set(project) - {"idea", "materials", "analysis", "feedback", "questions"}:
        raise ValueError("请使用 idea、materials 和可选的 questions、analysis、feedback 字段。")
    if "questions" in project:
        validate_questions(project["questions"])
    text_field(project, "idea")
    materials = project.get("materials")
    if not isinstance(materials, dict):
        raise ValueError("materials 应是以文献编号为键的对象。")
    for key, item in materials.items():
        if (not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,63}", key)
                or not isinstance(item, dict) or set(item) != {"title", "text"}):
            raise ValueError("请使用简短的文献编号及 title、text。")
        if text_field(item, "title") != item["title"] or len(item["title"].splitlines()) != 1:
            raise ValueError("书目应写在一行。")
        text_field(item, "text", 100000)
    if "feedback" in project:
        text_field(project, "feedback", 8000)
    csv = None
    if "analysis" in project:
        spec = project["analysis"]
        if not isinstance(spec, dict):
            raise ValueError("analysis 应提供 CSV 和配对列。")
        filename = text_field(spec, "csv")
        base = path.resolve().parent
        data = (base / filename).resolve()
        if (Path(filename).is_absolute() or ".." in Path(filename).parts or ":" in filename
                or data.suffix.lower() != ".csv" or not data.is_relative_to(base)):
            raise ValueError("CSV 必须位于项目文件目录内。")
        csv = data.read_text(encoding="utf-8-sig")
    return project, csv


class Session:
    def __init__(self, root, project, csv, author, reviewer, *, archive=None, invoke=ask, online_search=False,
                 short=None, prepare=False):
        distinct(author, reviewer)
        self.author, self.reviewer = author.strip(), reviewer.strip()
        self.root, self.archive = root.resolve(), archive
        self.short = (archive is not None) if short is None else short
        self.prepare = prepare
        if prepare and (archive or online_search):
            raise ValueError("本地分析不使用联网检索或回放。")
        self.invoke, self.online_search = invoke, online_search
        self.receipts = {}
        self.root.mkdir(parents=True, exist_ok=True)
        manifest = dict(schema_version=1, author=self.author, reviewer=self.reviewer,
                        project_sha256=sha(encode(project).decode()), csv_sha256=sha(csv) if csv else None,
                        online_search=online_search, mode="replay" if archive else "live")
        # Pre-existing short runs, including the demo, have no format field.
        if not self.short:
            manifest["paper_format"] = "standard"
        if prepare:
            manifest["mode"] = "prepare"
        prior = self.path("study.json")
        if prior.is_file():
            saved = parse(read(prior))
            if not isinstance(saved, dict) or saved.get("paper_format") != manifest.get("paper_format"):
                raise ValueError("工作目录的论文篇幅模式不同。旧短稿用 --short 继续，切换篇幅请另选目录。")
            if saved.get("mode") != manifest["mode"]:
                raise ValueError("本地分析、模型写作和回放需要各自的工作目录。")
        elif any(self.root.iterdir()):
            raise ValueError("请选择新的工作目录，已有文件不会覆盖。")
        self.keep("study.json", manifest)

    def path(self, name):
        path = self.root / name
        if path.resolve() != path or not path.is_relative_to(self.root):
            raise ValueError("工作区文件路径无效。")
        return path

    def keep(self, name, value):
        path = self.path(name)
        content = value if isinstance(value, bytes) else encode(value)
        if path.exists():
            if path.read_bytes() != content:
                raise ValueError(f"{name} 与当前输入或生成结果不同，请使用新目录。")
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        # Expose only a complete file, and never replace an author's existing file.
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            tmp = Path(stream.name)
            stream.write(content)
        try:
            os.link(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)

    def call(self, name, prompt, model):
        if self.prepare:
            raise ValueError("本地分析不会调用模型。")
        if not re.fullmatch("[a-z0-9_-]+", name):
            raise ValueError("步骤名称无效。")
        filename = f"calls/{name}.json"
        local = self.path(filename)
        if self.archive or local.is_file():
            source = self.archive / filename if self.archive else local
            record = parse(read(source))
            text, receipt = record["text"], record["receipt"]
        else:
            text, receipt = self.invoke(prompt, model)
        if (receipt["model"] != model or receipt["prompt_sha256"] != sha(prompt)
                or receipt["response_sha256"] != sha(text)):
            raise ValueError(f"{name} 的模型、输入或存档发生变化，不能复用。")
        self.keep(filename, dict(text=text, receipt=receipt))
        self.receipts[name] = receipt
        return text, receipt

    def reader(self, name):
        return lambda prompt, model: self.call(name, prompt, model)
