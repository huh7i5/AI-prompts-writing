# 接手写到一半的论文项目（HITL 协同与一键速成指南）

绝大多数真实论文并不是从一张白纸开始的——你手头往往已经有半截 Word/Markdown 草稿、几份实验数据 CSV、几篇 PDF 文献，或者导师与审稿人的批注。

**`AI-prompts-writing` 的核心主线就是接手这类“写到一半的半成品论文”**：本机先做 0 Token 免费体检，清晰列出已有章节、缺失章节、数字冲突与防御腔债务，再由你选择路线与执行模式，稳妥完稿并导出排版规范的三线表 Word（`.docx`）或 LaTeX（`.tex`）。

---

## 一、 核心分岔：遇到实验或材料缺口时三选一

系统绝不替你编造未跑过的实验或假数字，也不再简单死板报错退出，而是把路线选择权交给作者：

| 缺口策略 | 界面名称 | 系统动作 | 适合谁 |
| :--- | :--- | :--- | :--- |
| **`expand_experiment`** | **补实验 / 补数据后再写** | 停在无依据章节前，输出最小可执行补实验/补数据行动清单并保存断点；补回真实数据后仅复查受影响章节 | 严肃期刊投稿、审稿要求补对照/稳健性检验 |
| **`narrow_to_existing`** | **仅据现有材料收窄完稿** | 冻结现有材料为完整证据边界，自动收窄超纲主张，把未覆盖条件平静、一次性写入方法/讨论局限，直接成稿导出 | 课程论文、数据已锁定不再补采的半成品、结题报告 |
| **`placeholder_draft`** | **留 `[待补]` 槽位先出完整初稿** | 立即生成结构完整、行文流畅的整篇稿件，缺失数字/实验显式标为 `[待补：具体项]`，后续有数直接替换 | 实验还在跑、明天先交导师或中期初稿 |

---

## 二、 两种执行模式：HITL 严谨协同 vs. 一键速成（Fast-Track）

| 维度 | HITL 人机协同（期刊 / 硕博大论文） | 一键速成 Fast-Track（课程论文 / 快速初稿） |
| :--- | :--- | :--- |
| **中途交互** | 每个关键步骤暂停展示正文与门禁状态，支持补充意见重跑、确认继续或随时中断续写 | 开跑前选定一次缺口策略（默认 `仅据现有材料收窄完稿`），全程零打断自动跑完 |
| **去 AI 味与反防御** | 默认开启，阻断叠甲免责、多层保留词与套话并自动定向回修 | 默认开启，后台自动完成去 AI 味与反防御直陈精修 |
| **学术诚信底线** | 不造假数据、不造假 DOI、保留不利指标权衡与单层必要限定词 | **同样绝不造假数据与假 DOI**（靠收窄主张或留槽位顺畅完稿） |
| **交付物** | 分步已核对章节 + 纸笺笔记 + 三线表 Word / LaTeX | 直接下载三线表 Word / LaTeX + **《交稿前 3 分钟必核清单》** |

---

## 三、 两种上手方式（纯网页零安装 & 本地 Python CLI）

### 方式 1：纯网页零安装（打开即用）

1. 直接打开 **[在线工作台 · 接手半成品](https://huh7i5.github.io/AI-prompts-writing/builder/?lang=zh&takeover=1)**（或在工作台点击工具栏 **「接手半成品」**）；
2. 导入你手头的多个 `.docx / .pdf / .csv / .md / .txt` 文件或粘贴半成品草稿（首次体验可点 **「载入半成品样例」**）；
3. 点 **「开始本机体检」**（文件留在浏览器内存，0 Token 消耗），选择 **执行模式**（`HITL` / `一键速成`）和 **缺口策略**（三选一）：
   - **没有 API Key**：点 **「免 Key 复制接手提示词包」**，整段贴进 DeepSeek / ChatGPT / Claude 即可按你的体检结论与策略续写；
   - **自带 API Key**：点 **「开始 HITL 逐关完稿」** 或 **「一键速成完稿」**，跑完直接下载 `takeover_manuscript.docx` / `.tex` 与《3 分钟必核清单》。

### 方式 2：本地 Python CLI（完整工作区接管与断点续写）

```bash
# 1. 先对本地半成品文件夹做 0 Token 离线体检（只读，不改动原文件）
python -X utf8 scripts/takeover_paper.py inspect --input ./my_half_paper

# 2a. HITL 模式初始化工作区（例如先输出补实验清单，补齐后再续写）
python -X utf8 scripts/takeover_paper.py init \
  --input ./my_half_paper \
  --workspace .scratch/my-paper \
  --mode hitl \
  --gap-policy expand_experiment

# 2b. 一键速成模式初始化工作区（仅据现有材料收窄完稿）
python -X utf8 scripts/takeover_paper.py init \
  --input ./my_half_paper \
  --workspace .scratch/my-fast-paper \
  --mode fast \
  --gap-policy narrow_to_existing

# 3. 启动本地增强工作台继续逐章或一键完稿
python -X utf8 scripts/run_harness.py --workspace .scratch/my-paper
```

使用 `harness.study` 全自动整篇研究流时，同样支持直接指定模式与缺口策略：

```bash
# 遇证据缺口时不再硬停，按「仅据现有材料收窄完稿」一键跑通并生成 05_audit/3min_checklist.md
python -X utf8 -m harness.study \
  --project project.json \
  --workspace .scratch/my-study-narrow \
  --live \
  --mode fast \
  --gap-policy narrow_to_existing
```

---

## 四、 逻辑透视台（`y = x` 偏离曲线 + 四级下钻 + 逐句 Diff）

无论你是刚导入半成品还是刚跑完一轮完稿，都可以直接打开 **[在线工作台 · 逻辑透视台](https://huh7i5.github.io/AI-prompts-writing/builder/?lang=zh&xray=1)**（或在 CLI 运行 `python -X utf8 scripts/xray_paper.py inspect --input draft.md --bib refs.bib`）：

- **可视化 `y = x` 逻辑曲线**：横轴为文章行进进度，虚线 `y = x` 为理想推进基线；**向上凸出（朱砂红）**代表前置章节超前下结论或空降未定义黑话，**向下凹陷（靛蓝）**代表段间承接断层、罗列跨层次或证据空心。
- **四级逐层下钻**：在 `一级标题 H1 → 二级标题 H2 → 三级标题 H3 → 段落级 P` 间自由缩放，点击曲线上任意异常点直接定位对应段落与病灶明细。
- **`.bib / .ris` 文献术语白名单**：导入 Zotero / EndNote 导出的文献库，自动放行领域真实术语，避免误伤专有名词。
- **逐句红绿 Diff 与补实验增量回填**：选中任意病灶或粘贴新跑出的 CSV 数据后，支持 BYOK 单点精修或免 Key 复制提示词回填；系统自动核查数字与引文零漂移，采纳后曲线平滑回拉至 `y = x` 附近。
