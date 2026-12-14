# AI Agent 1+4 写作套件与命令行手册

本文档面向希望把 **AI-prompts-writing** 装进 Claude Code、Codex、Cursor、Antigravity、OpenCode 或 WorkBuddy 自动运行的用户，集中收录安装方式、内置论文预设、脚本参数与权威源头 LaTeX / Word 导出命令。

> 如果你只需要零安装直接复制提示词，请直接打开[在线写作工作台](https://huh7i5.github.io/AI-prompts-writing/builder/)或返回[首页 README](../README.md)。

---

## 一、 跨宿主一键安装（零第三方依赖）

克隆仓库后运行内置 Python 3 标准库安装脚本（自动复制 `.agents/skills/` 下全部 5 个工位，并调用 `pipeline_doctor.py selftest` 完成本地回归校验）：

```bash
# 首次安装（支持 claude / codex / cursor / antigravity / opencode / project）
python scripts/install_skill.py install --host codex

# 核查已安装工位并跑通 5 个 Skill 全部自检
python scripts/install_skill.py verify --host codex

# 安全升级（自动备份已有旧目录）
python scripts/install_skill.py update --host codex --backup-existing

# 卸载本套件
python scripts/install_skill.py uninstall --host codex
```

- **项目级自动发现**：也可直接将 `.agents/skills/` 下的 5 个文件夹复制到你的论文项目 `.agents/skills/` 目录；单装 `ai-prompt-writing` 亦可独立运行。
- **Codex 远程安装**：在对话中发送 `$skill-installer 请安装 https://github.com/huh7i5/AI-prompts-writing/tree/main/.agents/skills/ai-prompt-writing 中的技能。`
- **WorkBuddy**：将 `.agents/skills/ai-prompt-writing`（及按需使用的 `paper-*` 目录）压缩后通过「技能 → 添加技能 → 上传技能」导入。

---

## 二、 1+4 工位架构与内置脚本

```mermaid
flowchart LR
    Raw["任意手头材料<br>想法 / PDF / CSV / 初稿 / 审稿意见"] --> Router["ai-prompt-writing 智能总控<br>1.诊断阶段 · 2.给建议 · 3.调度工位"]
    Router --> S1["1 选题与全文锚定"]
    Router --> S2["2 大纲、统计与出图"]
    Router --> S3["3 起草与去AI味"]
    Router --> S4["4 审计与导出.docx/.tex"]
```

| 工位 | 职责 | 内置零依赖脚本 |
| :--- | :--- | :--- |
| [ai-prompt-writing](../.agents/skills/ai-prompt-writing/SKILL.md) | **总控路由**：判断所处阶段（`PRE_STUDY` / `IN_PROGRESS` / `POST_RESULTS`）、先给写作建议再调度四工位 | `pipeline_doctor.py`（`diagnose` / `run-gates` / `selftest`） |
| [paper-topic-literature](../.agents/skills/paper-topic-literature/SKILL.md) | **1 号工位**：选题收敛、OpenAlex/CrossRef/arXiv 元数据核验、PDF 全文页码锚定 | `lit_search_verify.py`、`fulltext_indexer.py`、`lit_gate_check.py` |
| [paper-design-evidence](../.agents/skills/paper-design-evidence/SKILL.md) | **2 号工位**：多文体工作区建库、大纲与证据账本、CSV 统计复算与矢量 SVG 出图 | `init_workspace.py`、`design_evidence_gate.py`、`stats_and_plot.py` |
| [paper-draft-polish](../.agents/skills/paper-draft-polish/SKILL.md) | **3 号工位**：按锁定的主张账本分章起草、去 AI 套话与反防御修辞、数值保真扫描 | `style_and_draft_gate.py` |
| [paper-audit-submission](../.agents/skills/paper-audit-submission/SKILL.md) | **4 号工位**：跨章样本量冲突排查、审稿意见同步、校样核对、Word & LaTeX 导出 | `check_numbers.py`、`audit_submission_gate.py`、`export_manuscript.py` |

---

## 三、 内置论文预设（`init_workspace.py --preset`）

```bash
# 中文硕博学位大论文（按 GB/T 7713.1 生成多章大纲与跨章闭环自查）
python .agents/skills/paper-design-evidence/scripts/init_workspace.py init \
  --workspace ./paper_workspace --preset thesis_zh --discipline "计算机科学" --title "你的论文题目"

# 其余可选预设：general | journal_en | journal_zh | thesis_zh | review
# 查看当前工作区进度与下一步建议
python .agents/skills/ai-prompt-writing/scripts/pipeline_doctor.py diagnose --workspace ./paper_workspace
```

| 预设 | 适用场景 | 核心内置规则 |
| :--- | :--- | :--- |
| `general` | 通用跨学科论文 | 问题驱动结构与跨节数值同步提示 |
| `journal_en` | 英文期刊 / 会议小论文 | 紧凑单篇贡献结构，推荐对接 `ieee` / `elsarticle` |
| `journal_zh` | 中文核心期刊论文 | 中英文摘要一致 + GB/T 7714 顺序编码参考文献 |
| `thesis_zh` | 中文硕博学位大论文 | 按 **GB/T 7713.1** 组织前置→多章正文→致谢成果，强调第 1 章创新点到末章闭合与跨章口径同步 |
| `review` | 文献综述 / 系统综述 | 默认匹配 `FOCUSED_REVIEW`，要求明确检索时间窗与纳入排除标准，不虚报系统综述 |

---

## 四、 Word 排版与权威源头 LaTeX / 高校模板导出（`export_manuscript.py`）

- **Word `.docx`（零第三方库）**：自动嵌入 PNG/JPEG 插图、规范学术三线表（顶/底 1.5pt、表头下 0.75pt、无竖线）、居中页脚页码，大论文自动章前分页。
- **10 套已核实上游源头 `.tex` 档案**（不擅自复制受版权/商标限制的第三方 `.cls` 或校徽文件，详见[权威模板来源清单](../.agents/skills/paper-audit-submission/references/verified-latex-templates.md)与[适配规程](../.agents/skills/paper-audit-submission/references/04-latex-and-thesis-templates.md)）：

```bash
# 1. 开箱即编期刊与国标多章大论文（ctexart / article / ctexbook / ieee / elsarticle）
python .agents/skills/paper-audit-submission/scripts/export_manuscript.py \
  --workspace ./paper_workspace --tex-template ctexbook --out-tex ./paper_workspace/06_submission/main.tex

# 2. 对接高校官方目录结构（thuthesis 清华 / pkuthss 北大 / sjtuthesis 上交 / ustcthesis 中科大）
python .agents/skills/paper-audit-submission/scripts/export_manuscript.py \
  --workspace ./paper_workspace --tex-template thuthesis --out-tex ./paper_workspace/06_submission/thuthesis-main.tex

# 3. 任意自带本校或目标期刊模板（BYO）：先只读探测，再安全注入正文，不破坏原封面与盲审配置
python .agents/skills/paper-audit-submission/scripts/export_manuscript.py --inspect-tex ./my_school_template
python .agents/skills/paper-audit-submission/scripts/export_manuscript.py \
  --workspace ./paper_workspace --template-tex ./my_school_template/main.tex --out-tex ./paper_workspace/06_submission/adapted.tex
```

---

## 五、 常用质检脚本速查

```bash
# 全套件 5 个 Skill 回归自检
python .agents/skills/ai-prompt-writing/scripts/pipeline_doctor.py selftest

# 跨章样本量与指标冲突扫描
python .agents/skills/paper-audit-submission/scripts/check_numbers.py --inputs ch1.md ch3.md

# 本地文献逐段建库与检索。只有提取器能确定页码时才显示页码。
python .agents/skills/paper-topic-literature/scripts/fulltext_indexer.py index --input ./sources --out-jsonl ./chunks.jsonl
python .agents/skills/paper-topic-literature/scripts/fulltext_indexer.py search --index ./chunks.jsonl --query "检索词"
```

---

## 六、 自带 API Key 运行（BYOK Harness 与 T01–T12 自动评测）

**写到一半想接着写？** 在本地工作台展开「分章写作」。已有正文可以直接离线核对。用本地 Agent 时，每次只取一章，交回稿件后再取下一章。[分章写作、暂停和复查](chapter-guide.md) · [两章试写记录](validation/chapters/README.md)

直接复制提示词可以跳过本节。用自己的模型改稿时，工作台会按任务检查输出，遇到需要修正的问题，默认最多再试两轮。你可以对照原文查看改动。

本地运行 6.2 润色或 7.4 引用核查时，勾选「保存稿件和检查记录」后，可从关联的句子打开结果字段或原文片段。[试用样稿和自己的材料](evidence-guide.md) · [查看验证记录](validation/evidence/README.md)

```bash
# 1. 可选：在仓库根目录创建 .env（已被 .gitignore 忽略，不会提交）
#    DEEPSEEK_API_KEY=sk-xxxx

# 2. 一行启动本地零依赖 BYOK Harness 工作台（仅监听 127.0.0.1，自动打开浏览器）
python scripts/run_harness.py --workspace ./paper_workspace --preset thesis_zh

# 3. 使用任意 BYOK 模型对 12 个固定边界用例（T01-T12）做 Raw vs Harness A/B 对比评测并输出报告
python -m harness.eval_runner --provider deepseek --model deepseek-chat --mode compare --out-md eval_compare.md

# 4. 离线复测评分器和两个运行入口
python -m harness.eval_runner --mode replay
python -m unittest discover -s tests
node --test tests/*.mjs
```

**在线工作台**　打开「直接运行」，选择模型并填写密钥。浏览器会把材料发给所选模型服务。开启检查后，网页会自动查正文中前 4 个不同的 DOI，另列超出上限的数量。书目匹配后，还需阅读原文，判断它是否支持你的论断。若模型接口限制浏览器直连，可使用上面的本地启动命令。

**本地工作台**　勾选「保存稿件和检查记录」后，每次运行会在工作区 `.harness/runs/<运行编号>/` 里留下 `draft.md` 和 `report.json`。同一任务的最新稿也写到 `04_drafts/`。报告中可查看各轮检查结果、最后保留的轮次、表格核对范围和文件摘要。若显示 `BLOCKED`，这份候选稿还有问题需要处理。[查看复测过程](validation/harness-review.md)
