# 自动写作架构图（v2 · 半成品接手与双模式完整版）

[中文图](harness-architecture.png) · [English figure](harness-architecture-en.png) · [README](../README.md#harness)

这张图说明最新完整版框架的三条主线，各分图可单独阅读：

- **a**　[半成品接手](../harness/takeover.py)与[整篇写作](../harness/study.py)：放入半成品草稿、文献材料与可选数据后，先做 **0 Token 本机体检**；遇到实验或材料缺口时按三选一策略分岔（向下暂停输出最小补实验清单，或向右选择「收窄完稿」/「`[待补]` 槽位」），进入 **HITL / 一键速成 · 默认反防御直陈** 起草与精修、独立审读、返修与复审回路，最终交付 Word / LaTeX 与 3 分钟必核清单（仍有冲突时保留问题记录交作者核对）。
- **b**　[网页与本地工作台](../docs/builder/index.html)（后端 [server.py](../harness/server.py)）：统一「接手半成品」「单项任务」「分章写作」三条入口，共用同一套任务执行、本地门禁（反防御直陈 + 数字/三线表保真）与纸笺笔记/导出。
- **c**　[写作技能](../.agents/skills/ai-prompt-writing/SKILL.md)：根据手头材料自动路由至四大专职工位（选题与文献、研究设计、起草与反防御精修、自查与投稿返修）。

两张示意图均先绘制 *Nature Methods* 风格英文母图，再基于英文母图做严格 1:1 中文文字本地化。

## 英文母图提示词

```text
High-resolution landscape (1.8:1 / 16:9) Nature Methods-style flat 2D scientific architecture schematic on pure white background. Very fine dark graphite outlines, crisp filled arrowheads, subtle pastel wash fields (desaturated teal, icy blue, pale lilac, sparse warm rust), clean Helvetica Neue sans-serif typography, no drop shadows, no gradients, no emojis, no overall title/footer. Three lettered panels with plain bold lowercase a, b, c at upper-left corners:

a   Mid-flight takeover & full study (top 58% full width, left to right):
- Inputs with curly brace: "Half draft", "Sources", "Data (optional)" ->
- Teal box "Local triage": downward rust dashed arrow to "Expand experiments (pause)" (stops there); right split into two compact tags "Narrow scope" and "[TBD] slots" reconverging into ->
- Icy blue box "Draft & polish" with crisp caption below: "HITL / Fast-track · Anti-defensive" ->
- Pale lilac box "Independent review" ->
- Pale lilac box "Revision" with one purple feedback arc above returning left to "Independent review" labelled "Recheck" ->
- Far right two separated terminal pills: teal "Word / LaTeX & checklist" (top) and rust "Unresolved conflict" (bottom).

b   Web & local workbench (lower left 50% width):
- Left three streams ("Takeover", "Single task", "Chapter writing" with Ch. 1 / Ch. 2 / Ch. 3 strips) merging into pale blue "Task runner" -> forking to "Local gates" (with checkmarks) and "Notebook & export".

c   Agent skills (lower right 50% width):
- Left pale lilac "Skill router" branching into 4 unconnected rows with tiny line glyphs: "Literature", "Study design", "Draft & polish", "Audit & submit".
```

## 中文本地化替换表

基于英文母图保持版式、配色、线条与图标完全不变，仅做如下文字 1:1 简体中文本地化（Source Han Sans / Noto Sans SC）：

| 面板 | 英文标签 | 中文标签 |
| :--- | :--- | :--- |
| **a** | Mid-flight takeover & full study | 半成品接手与整篇写作 |
| **a** | Half draft / Sources / Data (optional) | 半成品草稿 / 文献材料 / 数据（可选） |
| **a** | Local triage | 本机体检 |
| **a** | Expand experiments (pause) | 补实验（暂停） |
| **a** | Narrow scope / [TBD] slots | 收窄完稿 / [待补] 槽位 |
| **a** | Draft & polish | 起草与精修 |
| **a** | HITL / Fast-track · Anti-defensive | HITL / 一键速成 · 反防御直陈 |
| **a** | Independent review / Revision / Recheck | 独立审读 / 返修 / 复审 |
| **a** | Word / LaTeX & checklist / Unresolved conflict | Word / LaTeX 与 3 分钟清单 / 仍有冲突 |
| **b** | Web & local workbench | 网页与本地工作台 |
| **b** | Takeover / Single task / Chapter writing | 接手半成品 / 单项任务 / 分章写作 |
| **b** | Task runner / Local gates / Notebook & export | 任务执行 / 本地门禁 / 纸笺笔记与导出 |
| **c** | Agent skills / Skill router | 写作技能 / 进度路由 |
| **c** | Literature / Study design / Draft & polish / Audit & submit | 选题与文献 / 研究设计 / 起草与反防御精修 / 自查与投稿返修 |
