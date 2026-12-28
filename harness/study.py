"""Run a local, evidence-bounded research study or replay the bundled example."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from harness import independent_review, meaning, paper_score, study_assets, study_readiness, takeover
from harness.claim_flags import warning
from harness.config import REPO_ROOT
from harness.evidence import sentences
from harness.orchestrator import build_stage_system_prompt
from harness.reading import GUARD, parse, read, sha, text_field
from harness.study_analysis import analyze
from harness.study_search import discover, rank_sources
from harness.study_session import Session, project_inputs
from harness.tools import WorkspaceToolRuntime

DEMO = REPO_ROOT / "docs/validation/study"
AUTHOR, REVIEWER = "gpt-6.3-astra", "gpt-6.2-astra"
FULL_MIN = 5000
FULL_LENGTH = (f"材料充足时，正文以 {FULL_MIN} 至 7500 个汉字为目标，不计标题、表格和参考文献。"
               "证据有限时允许缩短，指出还需哪些材料。不要重复结论、堆砌背景或编造文献来凑字数。")


def topic(session, project):
    if session.prepare:
        plan = dict(question=project["idea"], query=project["idea"], counter="",
                    search="", alternative="", limits="只检查已提供的材料和数据。")
        session.keep("01_literature/topic.json", plan)
        return plan
    context = dict(idea=project["idea"], library=[m["title"] for m in project["materials"].values()],
                   fields={k: v for k, v in project.get("analysis", {}).items() if k != "csv"})
    if "questions" in project:
        context["questions"] = project["questions"]
    prompt = (GUARD + "将模糊想法收窄为可研究的一个问题，在现有资料和可选的给定指标范围内拟定检索方案。"
              "未知结果不要猜测。只输出 JSON 对象，每个值均为非空字符串。"
              "question 写具体研究问题，query 写中文主要检索词，counter 写中文反证或替代解释检索词，"
              "search 和 alternative 分别写相应的简短英文学术检索式，limits 写证据边界。\n"
              + json.dumps(context, ensure_ascii=False))
    raw, _ = session.call("01-topic", prompt, session.author)
    plan = parse(raw)
    keys = ("question", "query", "counter", "search", "alternative", "limits")
    if not isinstance(plan, dict) or set(plan) != set(keys):
        raise ValueError("选题结果结构不完整。")
    for k in keys:
        text_field(plan, k, 300 if k in ("search", "alternative") else 1200)
    session.keep("01_literature/topic.json", plan)
    return plan


def retrieve(session, project, plan, *, capabilities=None):
    if session.online_search:
        path = "01_literature/leads.json"
        if session.archive:
            raise ValueError("离线回放不使用在线检索。")
        if not session.path(path).exists():
            session.keep(path, discover(plan["search"], plan["alternative"]))
    library = project["materials"]
    hits = rank_sources({k: v["text"] for k, v in library.items()},
                        [plan["query"], plan["counter"], project["idea"], plan["search"], plan["alternative"]])
    if not session.short or "questions" in project:
        report = study_readiness.assess(project, plan, hits, data=capabilities)
        session.keep("02_evidence/readiness.json", report)
        session.keep("02_evidence/readiness.md", study_readiness.markdown(report))
        hits = report["hits"]
    session.keep("01_literature/passages.json", hits)
    if not hits:
        return "", {}
    titles = {r["ref_id"]: library[r["ref_id"]]["title"] for r in hits}
    session.keep("01_literature/02_literature_ledger.json", dict(entries=[
        dict(ref_id=k, title=v, verification_status="USER_PROVIDED") for k, v in titles.items()]))
    excerpts = "\n\n".join(f'[@{r["ref_id"]}] 第 {r["line"]} 行起\n{r["quote"]}' for r in hits)
    sources = "\n".join(f"[@{key}] {title}" for key, title in titles.items())
    return "材料摘录\n\n" + excerpts + "\n\n可用书目\n\n" + sources, titles


def design(session, project, plan, sources):
    spec = {k: v for k, v in project.get("analysis", {}).items() if k != "csv"}
    scope = ("控制在 500 字以内。" if session.short else
             "为常规研究论文安排论证顺序。写清已有研究能回答什么、本文增加哪项比较、如何选材和复核，"
             "为每项分析标明材料出处和限制。描述性研究不必强设零假设，未实施的分析只写为计划。")
    method = ("两组按 groups 顺序逐年相减。区分两种口径的有向差、绝对差及年际变化。"
              "分项增量是算术分解，同源数据的版本比较不等于独立验证。"
              if spec.get("kind") == "panel" else "若有配对指标，程序将逐行计算 left 减 right，请用这个口径。")
    prompt = (GUARD + build_stage_system_prompt("3.1", "zh", anti_defensive=not bool(session.archive)) +
              "\n以研究计划的口吻写简短中文 Markdown。明确可检验的问题、方法、可能推翻判断的结果、"
              "适用边界及正文提纲。" + method +
              "没有给出结果，不预告发现。只用下列资料。" + scope + "\n"
              + json.dumps(dict(question=plan["question"], limits=plan["limits"], analysis=spec),
                           ensure_ascii=False) + "\n\n" + sources)
    outline, _ = session.call("02-design", prompt, session.author)
    session.keep("03_backbone/04_outline.md", outline)
    return outline


def analyze_data(project, csv):
    if csv is None:
        return None
    spec = {k: v for k, v in project["analysis"].items() if k != "csv"}
    if spec.get("kind") == "panel":
        from harness.study_panel import analyze_panel
        return analyze_panel(csv, spec)
    return analyze(csv, spec)


def compute(session, project, csv, sources, *, result=None):
    if csv is not None:
        if result is None:
            result = analyze_data(project, csv)
        session.keep("02_evidence/verified_tables.json", result["verified_tables"])
        session.keep("02_evidence/analysis.md", result["markdown"])
        sources += "\n\n按项目指定指标计算的结果\n\n" + result["markdown"]
        if result.get("charts"):
            figures = study_assets.draw(session, result["charts"])
            block = study_assets.results(result, figures, include_notes=session.prepare)
            session.keep("04_drafts/results.md", block)
            sources += "\n\n本地绘图说明\n" + "\n".join(
                f"图 {i}　{c['title']}。{c['caption']}" for i, c in enumerate(result["charts"], 1))
    session.keep("02_evidence/material.md", sources)
    return sources


def write_draft(session, plan, outline, material):
    panel = session.path("04_drafts/results.md")
    tables = ("结果一节用文字解读每项发现，交代比较对象、单位和差额方向。原始材料里的检索记录和检查状态不写入论文。"
              "题名和讨论要说清分项分解的是哪一项指标的差额增量。区分判断条件与对成因的解释。"
              "在该节独占一行写 <!-- study-results -->，程序会插入核定表格与图注。不要自行写表格、图片路径或图注。"
              if panel.is_file() else
              "材料有计算结果时，将结果表完整原样保留一次，包括表头、行名和全部数字，解释单位及差额方向。")
    scope = ("中文研究短论文，正文约 1500 至 2000 个汉字，" if session.short else
             "常规中文研究论文。" + FULL_LENGTH)
    structure = ("摘要与结论各不超过三句话。" if session.short else
                 "按论证需要在各节下使用三级小标题。摘要写清问题、材料、发现和适用范围。"
                 "引言结合所给文献说明已有研究、尚未解答的问题和本文的贡献。"
                 "方法交代材料选择、比较对象、分析步骤及判断依据，让读者可以复核。"
                 "结果围绕具体问题逐项比较，并检查反例，避免把表格逐行复述。"
                 "讨论将发现与已有研究对照，说明替代解释、证据能区分什么、哪些判断仍需补证。"
                 "结论直接回答研究问题，不把描述性比较写成因果关系。")
    prompt = (GUARD + build_stage_system_prompt("5.1", "zh", anti_defensive=not bool(session.archive)) +
              "\n根据材料完成一篇能独立阅读的" + scope +
              "用清楚自然的学术中文。自拟一级标题，二级标题依次为摘要、引言、材料与方法、结果、讨论、结论、参考文献。"
              + structure + "要回答具体问题，主动检验反例，区分事实、推论和限制。"
              + tables +
              "正文用 [@编号] 引用提供的来源，文末只列引用过的书目，逐行直接复制材料中的书目行。"
              "研究计划仅供参考，不得作为证据。只返回 Markdown 全文。\n\n"
              + plan["question"] + "\n\n" + outline + "\n\n" + material)
    draft, _ = session.call("03-draft", prompt, session.author)
    if panel.is_file():
        draft = study_assets.insert(draft, read(panel))
    session.keep("04_drafts/initial.md", draft)
    return draft


def key_statements(draft, material, extra=()):
    """Read every sentence of the abstract and conclusion, plus local flags elsewhere."""
    result = []
    for s, start in sentences(draft):
        titles = re.findall(r"(?m)^##\s+([^\n]+)", draft[:start])
        if (titles and titles[-1].strip() in ("摘要", "结论")) or warning(s) or s in extra:
            result.append(dict(meaning.question(s, material, start), line=draft.count("\n", 0, start)+1))
    return result


def local_checks(root, draft, titles, *, allow_placeholders=False):
    gate = WorkspaceToolRuntime(root).gate_draft_style(draft, mode="draft")
    if gate["status"] == "ERROR":
        raise ValueError("初稿检查失败，稿件已保留。")
    findings = gate["findings"].copy() + study_assets.check_figures(root, draft)

    def flag(code, message, severity="BLOCKER"):
        findings.append(dict(severity=severity, code=code, detail=message))

    headings = re.findall(r"(?m)^##[ \t]+([^\n]+)$", draft)
    if (not re.match(r"^#\s+\S", draft)
            or [s.strip() for s in headings] != ["摘要", "引言", "材料与方法", "结果", "讨论", "结论", "参考文献"]):
        flag("STRUCTURE", "请核对题名和七节标题。")
    main, _, bib = draft.rpartition("## 参考文献")
    cited = set(re.findall(r"\[@([^\]\n]+)\]", main))
    entries = [s.strip() for s in bib.splitlines() if s.strip()]
    if not cited or not cited <= set(titles) or sorted(entries) != sorted(
            f"[@{k}] {titles[k]}" for k in cited if k in titles):
        flag("REFERENCES", "逐条核对正文引用和文末书目，保留材料提供的完整书目信息。")
    if re.search(r"\[(待补|待作者确认|TBD|AUTHOR CONFIRMATION REQUIRED)", draft):
        flag("MISSING", "稿件中仍有待补信息。", severity="WARN" if allow_placeholders else "BLOCKER")
    for sentence, _ in sentences(draft):
        hint = warning(sentence)
        if hint:
            findings.append(dict(severity="WARN", code="CHECK_MEASURE", detail=hint + sentence))
    return findings


def examine(session, draft, material, titles, *, label="initial", extra=(), allow_placeholders=False):
    prefix = "05_audit/" + label
    local = local_checks(session.root, draft, titles, allow_placeholders=allow_placeholders)
    session.keep(prefix + "-local.json", local)
    result = independent_review.review(draft, material, session.author, session.reviewer,
                                        invoke=session.reader(label + "-reader"))
    session.keep(prefix + "-review.md", independent_review.summary(result))
    session.keep(prefix + "-review.json", result)
    items = key_statements(draft, material, extra)
    if not items:
        raise ValueError("缺少可核对的摘要或结论。")
    rows, receipts = [], []
    for i in range(0, len(items), 10):
        answers, usage = meaning.assess(items[i:i+10], session.reviewer,
                                        invoke=session.reader(f"{label}-meaning-{i//10+1}"))
        rows.extend(answers)
        receipts.extend(usage)
    session.keep(prefix + "-meaning.json", meaning.report(draft, material, rows, receipts))
    unresolved = [r for r in rows if r["relation"] in ("contradicts", "insufficient")]
    report = dict(local=local, reviewer=result["review"], meaning=unresolved, checked=len(rows))
    if not session.short:
        # Use the paper trial's definition of prose. Length is advisory, not a review verdict.
        _, _, body, _, _ = paper_score._parse(draft)
        report["han_chars"] = len(paper_score.HAN.findall(body))
    return report


def revise(session, project, draft, material, report):
    scope = ("摘要和结论各不超过三句话。" if session.short else
             "保留有依据的文献比较、方法细节、结果分析和替代解释。"
             "若原稿论证过简，只用已有证据补足缺口。不要把返修变成全文摘要。" + FULL_LENGTH)
    panel = session.path("04_drafts/results.md")
    if panel.is_file():
        draft = draft.replace(read(panel), study_assets.MARKER)
        scope += ("结果部分保留独占一行的 <!-- study-results -->，由程序插入原表与配图，"
                  "勿在其他位置另写表格、图片链接或图注。")
    prompt = (GUARD + build_stage_system_prompt("9.1", "zh", anti_defensive=not bool(session.archive)) +
              "\n作为作者，结合以下原稿、作者反馈与独立审稿建议逐条复核，只采纳材料支持的修改。"
              "保留准确数字、反例和证据边界。若没有支持某一主张的资料就收窄判断，不虚构未做的工作。"
              "保留原稿标题层级和七节结构、完整的核定表及原始书目格式。"
              + scope + "输出 Markdown 全文，另起一行写 <!-- RESPONSE -->，"
              "之后输出单独的简短中文修改说明，列出修改位置、理由和未解决的问题。"
              "修改说明中不写已投稿或已获采纳。\n\n"
              + json.dumps(dict(manuscript=draft, evidence=material, review=report,
                                feedback=project.get("feedback", "")), ensure_ascii=False))
    raw, _ = session.call("05-revision", prompt, session.author)
    parts = [s.strip() for s in raw.split("<!-- RESPONSE -->")]
    if len(parts) != 2 or not all(parts):
        raise ValueError("返修回复需分开保存正文和修改说明，原始回信已保留。")
    if panel.is_file():
        parts[0] = study_assets.insert(parts[0], read(panel))
    session.keep("04_drafts/revised.md", parts[0])
    session.keep("05_audit/response.md", parts[1])
    return parts[0]


def outcome(report):
    if (any(f["severity"] == "BLOCKER" for f in report["local"])
            or any(r["relation"] == "contradicts" for r in report["meaning"])
            or any(r["kind"] == "contradiction" for r in report["reviewer"]["findings"])):
        return "BLOCKED"
    return "AUTHOR_REVIEW"


def numeric_correction(draft, after, verified):
    """Try at most one uniquely anchored change. No model-written prose is substituted."""
    errors = [f for f in after["reviewer"]["findings"] if f["kind"] == "contradiction"]
    if len(errors) != 1 or after["local"] or after["meaning"] or not verified:
        return None
    error, = errors
    old, new = error["quote"], error["revision"]
    if draft.count(old) != 1 or old not in {s for s, _ in sentences(draft)} or "[@" in old:
        return None
    number = re.compile(r"(?<![\w.])([+\-−]?\d+(?:\.\d+)?)", flags=re.ASCII)
    a, b = number.split(old), number.split(new)
    if a[::2] != b[::2] or len(a) != len(b):
        return None
    changes = [(x, y) for x, y in zip(a[1::2], b[1::2]) if x != y]
    if len(changes) != 1:
        return None
    # Both values must be actual entries from the same numeric column. The
    # proposed source must be an entire unique row from the computed table.
    previous, replacement = changes[0]
    matches = [(row[table["key"]], col) for table in verified["tables"] for row in table["rows"]
               if error["evidence"] == "| " + " | ".join(row.values()) + " |"
               for col in table["numeric"] if row[col] == replacement
               and any(r[col] == previous for r in table["rows"])]
    if len(matches) != 1:
        return None
    return dict(line=error["line"], before=old, after=new, evidence=error["evidence"],
                reason=error["reason"])


def length_note(result):
    versions = [("初稿", result["initial"]), ("返修稿", result["revised"])]
    if result["rechecked"] is not None:
        versions.append(("局部修正稿", result["rechecked"]))
    counts = "，".join(f'{name} {data["han_chars"]} 字' for name, data in versions)
    note = "正文汉字数（不计标题、表格和参考文献）　" + counts + "。"
    if versions[-1][1]["han_chars"] < FULL_MIN:
        note += (f"当前稿件未到 {FULL_MIN} 字。请检查比较依据、方法说明和讨论是否完整。"
                 "材料足以回答问题时可保留较短篇幅。")
    return note


def finish(session, initial, revised, before, after, *, corrected=None, rechecked=None):
    selected = corrected if corrected is not None else revised
    last = rechecked if rechecked is not None else after
    state = outcome(last)
    result = dict(status=state, initial_sha256=sha(initial), revised_sha256=sha(revised),
                  initial=before, revised=after, rechecked=rechecked, selected_sha256=sha(selected),
                  calls=list(session.receipts),
                  tokens={k: sum(r["usage"].get(k, 0) for r in session.receipts.values())
                          for k in ("input_tokens", "cached_input_tokens", "output_tokens")})
    session.keep("05_audit/result.json", result)
    if state == "AUTHOR_REVIEW":
        session.keep("04_drafts/paper.md", selected)
        if session.path(study_assets.INDEX).exists():
            study_assets.package(session, "paper.md")
    status = ("检测到冲突，请核对后再使用。返修稿留作排查，不写入工作台正文。"
              if state == "BLOCKED" else "已生成返修稿，等待作者复核。")
    lines = ["# 研究记录", "", status, "",
             "[选题和检索词](01_literature/topic.json) · [研究方案](03_backbone/04_outline.md) · "
             "[证据](02_evidence/material.md)", "",
             "[初稿](04_drafts/initial.md) · [审稿](05_audit/initial-review.md) · "
             "[修改说明](05_audit/response.md) · [返修稿](04_drafts/revised.md) · "
             "[复审](05_audit/final-review.md)", "",
             "| 版本 | 本地提示 | 审稿意见 | 逐句核对 | 冲突或证据不足 |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for label, data in (("初稿", before), ("返修稿", after), ("局部修正稿", rechecked)):
        if data is None:
            continue
        lines.append(f'| {label} | {len(data["local"])} | {len(data["reviewer"]["findings"])} | '
                     f'{data["checked"]} | {len(data["meaning"])} |')
    if not session.short:
        lines.extend(["", length_note(result)])
    if session.path("02_evidence/readiness.md").exists():
        lines.extend(["", "[逐题检查材料](02_evidence/readiness.md)"])
    if session.path(study_assets.INDEX).exists():
        lines.extend(["", "[复算结果与配图](04_drafts/results.md) · [逐年明细](02_evidence/experiments.json)"])
        if state == "AUTHOR_REVIEW":
            lines.extend(["", f"[查看含图全文]({study_assets.PREVIEW}) · [下载论文、图片和绘图数据]({study_assets.PACKAGE})"])
    if corrected is not None:
        lines.extend(["", "[局部修正稿](04_drafts/corrected.md) · [修正前后](05_audit/correction.json) · "
                      "[再次审读](05_audit/corrected-review.md)"])
    lines.extend(["", "逐句核对覆盖摘要、结论、触发本地口径提示的句子及局部修正句。独立审稿人另读全文。"
                  "没有提示的地方仍需核对。", "", "## 返修后请复核", ""])
    for f in last["local"]:
        lines.append("- " + str(f.get("detail") or f.get("code")))
    for r in last["meaning"] + last["reviewer"]["findings"]:
        lines.append(f'- 第 {r["line"]} 行　{r["reason"]}')
    tag = "corrected" if corrected is not None else "final"
    lines.extend(["- " + last["reviewer"]["challenge"], "",
                  f"[逐句记录](05_audit/{tag}-meaning.json) · [全部检查及用量](05_audit/result.json)"])
    session.keep("README.md", "\n".join(lines))
    return result


def prepare_report(session, project, data):
    lines = ["# 本地研究记录", "", project["idea"], "",
             "[逐题核对材料](02_evidence/readiness.md) · [文字依据和计算](02_evidence/material.md)"]
    if data and data.get("charts"):
        study_assets.package(session, "results.md")
        lines.extend(["", f"**[浏览器打开图表和计算结果]({study_assets.PREVIEW})** · "
                      "[Markdown](04_drafts/results.md) · "
                      f"[下载图文包]({study_assets.PACKAGE})", "",
                      "[变量与缺失值](02_evidence/profile.json) · [各年度和版本](02_evidence/experiments.json) · "
                      "[绘图数据](02_evidence/figures.json)"])
    elif data:
        lines.extend(["", "[配对差额表](02_evidence/analysis.md)"])
    lines.extend(["", "这一步只在本地整理材料并复算已指定的分析。没有调用模型或生成论文。"])
    session.keep("README.md", "\n".join(lines))
    return dict(status="PREPARED")


def run(session, project, csv, *, plan_only=False, mode="hitl", gap_policy="require_evidence"):
    if mode not in takeover.EXECUTION_MODES:
        raise ValueError(f"不支持的执行模式：{mode}（可选 hitl / fast）。")
    if gap_policy not in ("require_evidence", "narrow_to_existing", "placeholder_draft"):
        raise ValueError(f"不支持的缺口策略：{gap_policy}。")
    plan = topic(session, project)
    data = analyze_data(project, csv)
    if data and "profile" in data:
        session.keep("02_evidence/profile.json", data["profile"])
        session.keep("02_evidence/experiments.json", data["experiments"])
    capabilities = data.get("capabilities", {"comparison": True}) if data else {}
    sources, titles = retrieve(session, project, plan, capabilities=capabilities)
    report_path = session.path("02_evidence/readiness.json")
    report = parse(read(report_path)) if report_path.is_file() else None
    gap_steps: list[str] = []
    if report and report["gaps"] and (sources or "questions" in project):
        profile = data.get("profile", {}) if data else {}
        gap_steps = list(report["gaps"])
        if profile.get("unavailable"):
            gap_steps.append(profile["unavailable"])
        for item in profile.get("candidate_components", []):
            columns = "、".join(item["columns"])
            gap_steps.append(f"在 {item['matched_rows']} 行中，{columns} 的合计与第一项指标相符。"
                             "核对单位和口径后再决定是否填入 components。")
        if gap_policy == "require_evidence":
            session.keep("next-project.json", project)
            session.keep("README.md", "# 还需补充材料\n\n[逐题检查](02_evidence/readiness.md)\n\n"
                         + "\n".join("- " + step for step in gap_steps))
            return dict(status="NEEDS_EVIDENCE", gaps=gap_steps,
                        gap_policy_choices=["require_evidence", "narrow_to_existing", "placeholder_draft"])
        session.keep("02_evidence/scope_policy.json", dict(mode=mode, gap_policy=gap_policy, gaps=gap_steps))
        sources += "\n\n" + takeover.build_policy_directive(gap_policy, mode=mode, gaps=gap_steps)
    elif mode == "fast" or gap_policy != "require_evidence":
        session.keep("02_evidence/scope_policy.json", dict(mode=mode, gap_policy=gap_policy, gaps=[]))
        sources += "\n\n" + takeover.build_policy_directive(gap_policy, mode=mode)
    if not sources and not (session.prepare and data and report and report["status"] == "READY"):
        session.keep("next-project.json", project)
        return dict(status="NEEDS_SOURCES", question=plan["question"])
    if project.get("questions"):
        sources += "\n\n需逐项回答的问题（检索命中不代表观点成立）\n" + study_readiness.markdown(report)
    if session.prepare:
        compute(session, project, csv, sources, result=data)
        return prepare_report(session, project, data)
    outline = design(session, project, plan, sources)
    if plan_only:
        return dict(status="DESIGN", question=plan["question"])
    material = compute(session, project, csv, sources, result=data)
    allow_placeholders = gap_policy == "placeholder_draft"
    initial = write_draft(session, plan, outline, material)
    before = examine(session, initial, material, titles, allow_placeholders=allow_placeholders)
    revised = revise(session, project, initial, material, before)
    after = examine(session, revised, material, titles, label="final", allow_placeholders=allow_placeholders)
    verified = parse(read(session.path("02_evidence/verified_tables.json"))) if csv is not None else None
    change = numeric_correction(revised, after, verified)
    if change:
        corrected = revised.replace(change["before"], change["after"], 1)
        session.keep("05_audit/correction.json", change)
        session.keep("04_drafts/corrected.md", corrected)
        rechecked = examine(session, corrected, material, titles, label="corrected", extra=[change["after"]],
                            allow_placeholders=allow_placeholders)
        result = finish(session, initial, revised, before, after, corrected=corrected, rechecked=rechecked)
    else:
        result = finish(session, initial, revised, before, after)
    if mode == "fast" or gap_policy != "require_evidence":
        final_text = read(session.path("04_drafts/corrected.md")) if change else revised
        triage_stub = dict(sample_sizes=[], dois_detected=[])
        session.keep("05_audit/3min_checklist.md", takeover.build_3min_checklist(
            triage_stub, final_text=final_text, gap_policy=gap_policy, mode=mode, extra_items=gap_steps))
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    inputs = p.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--demo", action="store_true", help="Offline replay of public materials and model responses")
    inputs.add_argument("--project", type=Path, help="Project JSON with local reading materials")
    inputs.add_argument("--idea", help="Start with just a question. Stop before writing when evidence is absent")
    p.add_argument("--workspace", type=Path, required=True)
    p.add_argument("--author-model", default=AUTHOR)
    p.add_argument("--reviewer-model", default=REVIEWER)
    p.add_argument("--plan-only", action="store_true")
    p.add_argument("--prepare", action="store_true",
                   help="Offline evidence check, analysis and figures from a project. No model calls.")
    p.add_argument("--short", action="store_true",
                   help="Write a 1500–2000 Han character short paper. Live studies default to 5000–7500 when supported.")
    p.add_argument("--mode", default="hitl", choices=("hitl", "fast"),
                   help="Execution mode: hitl (author checkpoints) or fast (one-click completion + 3-min checklist).")
    p.add_argument("--gap-policy", default="require_evidence",
                   choices=("require_evidence", "narrow_to_existing", "placeholder_draft"),
                   help="How to handle evidence gaps: require_evidence (stop & plan) | narrow_to_existing | placeholder_draft.")
    p.add_argument("--live", action="store_true", help="Send supplied materials to your logged-in Codex CLI")
    p.add_argument("--discover", action="store_true", help="Send search terms to OpenAlex and Crossref")
    args = p.parse_args()
    if sum((args.demo, args.live, args.prepare)) != 1 or args.discover and not args.live:
        p.error("请选用离线回放 --demo、本地检查 --prepare 或模型写作 --live。只有 --live 能联网检索。")
    if args.prepare and (not args.project or args.plan_only or args.short):
        p.error("本地检查请用 --project 搭配 --prepare，无需 --short 或 --plan-only。")
    if args.demo and (args.author_model, args.reviewer_model) != (AUTHOR, REVIEWER):
        p.error("示例仅回放已有模型记录。")
    if args.idea is not None:
        project, csv = dict(idea=args.idea.strip(), materials={}), None
        text_field(project, "idea")
    else:
        project, csv = project_inputs(DEMO / "project.json" if args.demo else args.project)
    session = Session(args.workspace, project, csv, args.author_model, args.reviewer_model,
                      archive=DEMO if args.demo else None, online_search=args.discover, short=args.demo or args.short,
                      prepare=args.prepare)
    result = run(session, project, csv, plan_only=args.plan_only, mode=args.mode, gap_policy=args.gap_policy)
    status = result["status"]
    if args.discover:
        print(parse(read(session.path("01_literature/leads.json")))["reason"])
    if status == "PREPARED":
        print("已完成本地检查。", args.workspace / "README.md")
        if session.path(study_assets.PREVIEW).exists():
            print("用浏览器打开图文预览。", session.path(study_assets.PREVIEW))
    elif status == "NEEDS_EVIDENCE":
        print("还需补充材料，暂停写作。", args.workspace / "README.md")
        print("\n".join(result["gaps"]))
        print("可选下一步：1) 补齐材料/实验后选新目录重跑；"
              "2) 加 --gap-policy narrow_to_existing 仅据现有材料收窄完稿；"
              "3) 加 --gap-policy placeholder_draft 留 [待补] 槽位先出完整初稿。")
        raise SystemExit(2)
    elif status == "NEEDS_SOURCES":
        target = args.project or (args.workspace / "next-project.json")
        print("没有可引用的匹配材料，已停在检索。请补充材料后另选目录继续。", target)
        if args.prepare:
            raise SystemExit(2)
    elif status == "DESIGN":
        print("研究设计已保存。去掉 --plan-only 继续。")
    else:
        if not session.short:
            print(length_note(result))
        print(status, args.workspace / "README.md")
        if status == "BLOCKED":
            raise SystemExit(2)


if __name__ == "__main__":
    main()
