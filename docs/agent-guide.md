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

# 本地文献逐段页码建库与检索（生成 [file, p.X, para.Y] 锚点）
python .agents/skills/paper-topic-literature/scripts/fulltext_indexer.py index --input ./sources --out-jsonl ./chunks.jsonl
python .agents/skills/paper-topic-literature/scripts/fulltext_indexer.py search --index ./chunks.jsonl --query "检索词"
```

---

## 六、 自带 API Key 运行（BYOK Harness 与 T01–T12 自动评测）

如果你没有安装 Claude Code / Codex，只想用自己的 **DeepSeek / SiliconFlow / OpenRouter / Kimi / Qwen / OpenAI / Ollama** API Key 直接在本框架内运行（自动带阶段诊断、11 项确定性门禁脚本、最多 2 轮自动回修、样本量冲突暂停确认、逐行 Diff 与 Word/LaTeX 导出）：

```bash
# 1. 可选：在仓库根目录创建 .env（已被 .gitignore 忽略，不会提交）
#    DEEPSEEK_API_KEY=sk-xxxx

# 2. 一行启动本地零依赖 BYOK Harness 工作台（仅监听 127.0.0.1，自动打开浏览器）
python scripts/run_harness.py --workspace ./paper_workspace --preset thesis_zh

# 3. 使用任意 BYOK 模型对 12 个固定边界用例（T01-T12）做 Raw vs Harness A/B 对比评测并输出报告
python -m harness.eval_runner --provider deepseek --model deepseek-chat --mode compare --out-md eval_compare.md

# 4. 离线运行本地 Mock SSE 端到端测试套件（Python + 纯网页 JS，零联网、零费用）
python tests/test_harness.py
node tests/test_browser_harness.mjs
```

- **纯网页全功能引擎（零安装、零 Python）**：打开在线工作台切至 `直接运行`，填好 DeepSeek / SiliconFlow / OpenRouter Key 即可在浏览器内自动运行**分阶段动态系统规则、Hedge-Stripping 防删限定词与去 AI 味门禁、隔离上下文自动回修与反振荡回滚、生成后自动 CrossRef DOI 核验、跨章「纸笺笔记」数字联动、本地 `.docx/.csv` 导入与真 Word/LaTeX 导出**（Key 仅存浏览器会话，不经过作者服务器）。若目标接口存在浏览器 CORS 限制，可部署仓库附带的 [`scripts/cf_worker_proxy.js`](../scripts/cf_worker_proxy.js) 或使用上方本地 `run_harness.py`。

> 真实联网检索依赖宿主网络权限；所有脚本在缺省环境下自动降级并标明边界。投稿或提交盲审前，请务必复核最终数值、引文原文及目标期刊/院校的 AI 披露要求。
