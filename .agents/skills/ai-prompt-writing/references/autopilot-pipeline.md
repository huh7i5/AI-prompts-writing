# 端到端全自动论文流水线编排规程（Writer vs. Reviewer 对抗闭环）

当用户提供了工作区目录（或原料包：`raw_data.csv`、本地文献 PDF 文件夹、研究简报）并要求**“按端到端流水线推进整篇论文直到打包交付”**时，总控 Agent（`ai-prompt-writing`）按本规程执行自动化接力与多角色盲审闭环。

---

## 一、 核心流水线五步接力协议

```text
原料入厂 (PDFs + raw_data.csv + brief)
  ├──► Station 01 (paper-topic-literature)
  │      1. lit_search_verify.py 查核真实 API 题录与摘要 -> 02_literature_ledger.json + verified_refs.bib
  │      2. fulltext_indexer.py 为本地全文建立索引 -> fulltext_chunks.jsonl，保留文件版本和页段位置
  │      3. 阅读原文后用 record-read 登记实际读过的段落，再逐项核对论断与适用范围
  ├──► Station 02 (paper-design-evidence)
  │      1. init_workspace.py 初始化工作区 01_literature .. 06_submission
  │      2. stats_and_plot.py 对 raw_data.csv 跑确定性统计检验 + 生成 SVG 矢量图与图注 -> 写回 RECOMPUTED_LOCAL 证据
  │      3. 锁定 03_backbone/03_claim_ledger.json 与 04_outline.md -> 过 design_evidence_gate.py
  ├──► Station 03 (paper-draft-polish)
  │      1. 依据 03_claim_ledger.json、04_outline.md 及已核对的原文撰写 04_drafts/*.md。页码不可靠时标注章节和段号
  │      2. 过 style_and_draft_gate.py（去 AI 套话、去空泛自谦、核查数字保真）
  ├──► 对抗盲审闭环 (Blind Reviewer #2 <-> Station 04 联动返修)
  │      1. 拉起独立上下文的 Reviewer 子代理（只喂成稿 + 文献账本 + 主张账本 + 统计输出，不继承撰稿人思考过程）
  │      2. 逐条审出事实冲突、论证跳跃、替代解释遗漏 -> 写入 05_audit/reviewer_feedback.md
  │      3. 调用 Station 04（9.2 联动同步改稿）与 check_numbers.py 逐一修正并同步摘要/表格/结论
  └──► 全站联检 & 成品编译打包
         1. 运行 python scripts/pipeline_doctor.py run-gates --workspace <dir> 确认全部硬门禁 PASS
         2. 运行 export_manuscript.py 打包导出 06_submission/manuscript.docx 与 manuscript.tex
```

---

### 分章写作与中断恢复

在完整仓库里运行且存在 `harness/chapters.py` 时，长稿可以逐章保存。单独安装 Skill 的用户仍可按上面的流程工作。

1. 从大纲写用 `--mode outline`，修改已有的 `04_drafts/paper.md` 用 `--mode paper`。在仓库根目录运行 `python -X utf8 -m harness.chapters status --workspace <dir> --mode <mode>`，查看未完成的章节。已核对的章节无需重写。
2. 把命令中的 `status` 换成 `request`，加上 `--chapter <id>`。仅把返回的 `prompt`、`material`、`context` 交给写作者。将一章正文另存为 Markdown，保留原有标题。
3. 将 `request` 换成 `submit`，保留工作区、模式与章节编号，加上 `--candidate <file> --version <version>`。版本取自同一次请求。若版本失效，重新读取材料并核对差异。每提交一章再取下一章。
4. 数据变动后用 `recheck` 复查受影响的章节。遇到缺失材料、来源冲突或待确认内容，给作者看具体原句和依据。不要替作者确认。全部通过后用 `export` 合并，把返回的稿件路径交给后续审读流程。合并成功不代表完成全文审查。

## 二、 上下文隔离对抗盲审规则（如何防止“自己审自己放水”）

1. **信息隔离原则**：若当前宿主支持 `invoke_subagent`（子代理），必须指派一个独立子代理扮演 **“严格但建设性的领域审稿人（Reviewer #2）”**。
2. **输入清单限定**：只向审稿子代理传入：
   - `04_drafts/*.md`（待审文稿）；
   - `01_literature/02_literature_ledger.json`（核对有无歪曲文献或超摘要深度推断）；
   - `03_backbone/03_claim_ledger.json` 与 `02_evidence/*_stats.json`（核对数字、条件限制与不利权衡是否全部保留）；
   - `05_audit/` 下确定性脚本输出的报告。
3. **打回与收敛条件**：
   - 最多执行 **2 轮“审稿挑刺 → 联动返修”闭环**；
   - 若审稿人要求补充目前工作区完全没有的新实验或新受试者数据，**严禁伪造补做**——由 Station 04 写入未决清单与审稿回复信预案，待人类作者实地补齐数据；
   - 仅当 `pipeline_doctor.py run-gates` 返回 `"overall_status": "PASS"`（或无 `BLOCKER` 级别故障）时，才允许进入最终 `.docx`/`.tex` 编译导出。

---

## 三、 半成品接手分岔与双模式（HITL vs. Fast-Track）

接手写到一半的论文目录时，先执行 `python scripts/takeover_paper.py inspect --input <dir>`（零 Token 本地体检）盘点已有/缺失章节、数字冲突与证据缺口，再按用户需求明确两条维度：

1. **缺口处理三选一（Gap Policy）**：
   - `expand_experiment`（补实验 / 补数据后再写）：输出最小可执行补实验清单（`02_evidence/supplemental_experiment_plan.md`）并暂停强写，待作者补齐真实数据后运行 `chapters.py recheck` 仅复查受影响章节；
   - `narrow_to_existing`（仅据现有材料收窄完稿）：冻结当前材料为完整边界，自动将超纲主张收窄至现有证据支撑范围，不编造新实验，直接成稿导出；
   - `placeholder_draft`（留 `[待补]` 槽位先出完整初稿）：立即写出连贯完整骨架稿，缺失数字与未运行实验显式标为 `[待补：具体项]`，方便后续直接替换。
2. **执行模式二选一（Execution Mode）**：
   - **HITL 人机协同模式（期刊 / 硕博大论文 / 审稿返修）**：在缺口选路、原始样本量冲突、每章审读异议以及作者署名/资助/伦理/隐私声明处暂停，交由人类作者确认后继续；
   - **Fast-Track 一键速成模式（课程论文 / 文献报告 / 赶初稿 DDL）**：开跑前锁定一次缺口策略（默认 `narrow_to_existing`），全程零中途打断跑完所缺章节与默认反防御去 AI 味精修，交付 `06_submission/manuscript.docx`（或 `.tex`）并附 `05_audit/3min_checklist.md`（《交稿前 3 分钟必核清单》）。两种模式均严守不编造数据、不编造假 DOI 底线。
