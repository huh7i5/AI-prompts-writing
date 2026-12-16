# 在本地从想法写到返修稿

改一段话可以直接用[首页提示词](../README.md)。想从选题写到返修，可以先看[中美排放研究全文](validation/study/04_drafts/revised.md)，也可以从下面任一步开始。命令均在仓库根目录运行，需要 Python 3.10 或更新版本。

## 我想先试试分析和画图

先看[中美排放样例的三张图](validation/study/research/README.md)。如果要在本地复算，首次安装分析工具后可以离线运行，不需要模型账号。

```sh
python -m pip install -r requirements-research.txt
python -X utf8 -m harness.study --project docs/validation/study/research/project.json --workspace .scratch/my-analysis --prepare
```

用浏览器打开 `.scratch/my-analysis/06_submission/preview.html`。这一个文件就包含全部配图。要编辑图片，可以解压同目录的 `research.zip`。程序会逐题检查材料，缺少指定的依据时会列出缺口，停在写作前。

## 我想看一次改稿回放

```sh
python -X utf8 -m harness.study --demo --workspace .scratch/my-first-study
```

打开生成的 `.scratch/my-first-study/README.md`，对照初稿、审稿意见和修改结果。这条命令离线回放[三期短稿](validation/study/README.md)，不使用账号或模型额度。完整论文另行补入逐年数据和文献，可单独[复算图表](validation/study/annual/README.md)。

## 我只有一个想法

实际写作使用已登录的 Codex CLI。下方示例沿用试写时的模型名。如果你的账号没有对应型号，用 `--author-model` 和 `--reviewer-model` 指定你能使用的两个不同模型。模型名称不同不能保证判断彼此独立。

```sh
python -X utf8 -m harness.study --idea "我想研究中美碳排放和贸易的关系" --workspace .scratch/topic --live
```

打开 `.scratch/topic/01_literature/topic.json`，里面有一个具体问题、检索词、另一种可能的解释和证据边界。没有材料时，流程停在这一步，另存一份 `next-project.json` 供你填入材料。

希望同时查找论文题录，可以在这条命令中加 `--discover`，使用一个新的工作目录。程序把生成的英文检索词提交到 OpenAlex 和 Crossref，结果保存在 `01_literature/leads.json`。查到题录后，先读原文、确认书目信息和可支持的结论，再把材料填入项目文件。只有项目里提供的材料和实际计算结果会进入写作证据。

## 我已经有材料了

最方便的做法是复制[样例项目](validation/study/project.json)和[配套 CSV](validation/study/observations.csv)到自己的项目文件夹。把项目文件保存为 `project.json`。第一次可以只改研究问题，先看到选题和研究设计。

| 字段 | 怎么填 |
| --- | --- |
| `idea` | 用你自己的话写想解决的问题。 |
| `materials` | 每份材料取一个简短编号，例如 `study1`，其中 `title` 填完整书目，`text` 填核对过的原文摘录或明确标明来源的笔记。段落用空行分隔。 |
| `questions` | 可选。把题目拆成几个可回答的问题，为每题填写要找的原文、其他解释和必须完成的比较。程序会分题检索，记录出处和缺口。见[填表示例](validation/study/research/README.md)。 |
| `analysis` | 可选。简单比较用 `key` 指定唯一行键，逐行算 `left` 减 `right`。按年比较两个组可用 `kind: panel`。CSV 路径从项目文件所在目录算起。只做文本比较时删掉整个字段。 |
| `feedback` | 可选。写下你或导师希望怎样修改。流程会把这些意见和独立审稿结果一起交给写作者。 |

```sh
python -X utf8 -m harness.study --project project.json --workspace .scratch/my-study --live --plan-only
```

检查 `03_backbone/04_outline.md`。没有匹配到任何材料时，程序保留检索记录，暂停写作。补充或修改输入后请换一个工作目录。输入不变时，去掉 `--plan-only`，沿用目录即可继续。

```sh
python -X utf8 -m harness.study --project project.json --workspace .scratch/my-study --live
```

默认按常规研究论文起草。材料充足时，正文目标为 5,000 至 7,500 个汉字，不计标题、表格和参考文献。返修时会保留方法细节、文献比较和证据支持的解释。稿件偏短时，报告会提醒你检查论证是否完整。证据有限时允许保留短稿。

**只想试写短稿**，或要接着旧版的短稿写，在命令末尾加 `--short`，目标为 1,500 至 2,000 个汉字。试写和常规论文请分开使用工作目录。从 `--plan-only` 继续时要沿用同一篇幅设置。

**隐私和用量**　只有 `--live` 才调用模型。研究想法、书目信息、选中的材料、计算表、稿件和反馈会按步骤发给指定模型。一次完整试写会多次调用模型。先去掉姓名、保密内容和无权外发的信息。模型仍能看到你留在正文里的身份线索。工作目录保存生成内容和检查记录，请私下保管。

## 跑完看哪里

打开工作目录里的 `README.md`。网络中断后运行同一条命令，已经保存且输入一致的步骤会复用。若已保存的模型回答格式有误，程序保留原始回答并停止。检查 `calls/` 后用新目录重新试，不要直接编辑旧记录。

- **AUTHOR_REVIEW** 表示有一份可交给作者复核的 `04_drafts/paper.md`。可以用[分章工作台](chapter-guide.md)继续修改。没有自动投稿或替你确认文献。
- **BLOCKED** 表示还有冲突。打开 `05_audit/` 核对意见、原句和计算表。程序保留候选稿，不交给分章工作台。
- **NEEDS_SOURCES** 表示还需要能回答问题的材料。在线候选题录不会自动变成引文。

- **NEEDS_EVIDENCE** 表示至少一道题缺少必要依据。打开工作目录的 `README.md` 看缺什么，回到原项目修改材料或研究问题，换个工作目录再试。

用同一份项目文件从本地分析转到模型写作时，请把 `--prepare` 换成 `--live`，并选新的工作目录。年度比较的表和图片由本地程序放入初稿与返修稿。模型负责解释结果。出现能按表行核对的单个数字冲突时，最多再局部修正一次并复审。写作时重点逐句检查摘要与结论，另有独立的全文审读。要逐句检查其他章节，见[正文和证据核对](evidence-guide.md)。
