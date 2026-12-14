# 论文里的这句话，依据在哪里？

## 先看一句话的意思对不对

本地分章核对和新建的证据记录会提示几种常见的混淆，例如把“差距改变了多少”当成“现在相差多少”。提示要由作者复核。想让独立读者逐句检查，准备一份 Markdown 正文和一份相关的原文或结果。先用下面的命令在本地生成问题，两个输入文件都由你指定。

```sh
python -X utf8 -m harness.meaning --draft paper.md --evidence sources.md --out questions.txt
```

把 `questions.txt` 的完整内容交给读者，按里面的格式把回答保存为 `answers.json`。不要发出未获授权的材料。导入会核对原句编号和摘录，漏答、复用另一版材料的回答、凭空补写原文都会报错。

```sh
python -X utf8 -m harness.meaning --draft paper.md --evidence sources.md --answers answers.json --out report.json
```

也可以在第一条命令末尾加 `--live --model 模型名`，将输出改成新的 `report.json`。此时通过已登录的 Codex CLI 发送材料和每批最多 10 条正文，消耗额度。建议先选一节，配上相关材料。只检查正文片段，跳过标题、代码围栏、以竖线开头的表格行和参考文献。句内缩写和复杂排版可能使分句不准。摘要里的推断、数字单位和证据范围仍需作者审读。[看一次实际测试](validation/meaning/README.md)

## 先用样稿核对两句话

[打开共享单车样稿](https://huh7i5.github.io/AI-prompts-writing/builder/?task=6.2&evidence=sample)。也可以在工作台选 **6.2** 或 **7.4**，进入「直接运行」→「打开样稿」。看样稿无需密钥，也不用点「运行并质检」。

1. 点摘要里的 **1232.3 次**。表 3 比较注册用户在早晚六小时的租借量，用 495 个工作日的日均值减去 230 个非工作日的日均值。展开「试改这句话」，把 725 天改成 655 天。后者要求全天 24 小时都有记录，样本变了。试改只作预览。
2. 点讨论里的 **56%**。对照调查报告 PDF 第 4 页的摘录。受访会员回答的是最近一次出行的目的，这个比例不能推到全系统所有租借。
3. 对照原件后再选「确认依据」。有疑问就「标记待查」。有多个候选时，先看上下文，再决定是否「改用此出处」。换出处后要重新确认。

**如何保存**　样稿和「导入记录」中的选择只留在当前页。离开前从「分享或备份」下载完整备份，下次可导入。备份含原句、摘录和文件信息，请私下保管。只需汇报进度时下载分享摘要，它只列序号、核查状态、作者决定和出处数量，无法恢复原文。

## 在本地打开独立样稿

在仓库根目录用 Python 3 运行。第一条命令复算样稿数据并建立独立工作区，目标目录须为空或尚不存在。重开已有样稿只运行第二条。

```sh
python scripts/build_evidence_example.py --workspace .scratch/bike-demo
python scripts/run_harness.py --workspace .scratch/bike-demo
```

在[本地工作台](http://127.0.0.1:8765/builder/?task=6.2)选 **6.2 → 直接运行 → 本地复核记录**，选择刚生成的记录。这里的决定会写回工作区。可在 `04_drafts/paper.md` 查看全文。用完按 Ctrl+C 停止服务。

## 给本地 Agent 接入自己的材料

另建空目录 `.scratch/my-paper`。以下是虚构练习数据，按表中相对路径新建 UTF-8 文件。**不要覆盖已有文件**。索引命令会替换同名输出，省略 `--out-ledger` 还会改写输入账本。

| 工作区内的文件 | 练习内容 |
| --- | --- |
| `01_literature/texts/q1.txt` | `本次问卷允许受访者选择多个选项。` |
| `01_literature/refs.json` | `{"entries":[{"ref_id":"q1","title":"问卷说明","fulltext_path":"q1.txt"}]}` |
| `02_evidence/results.json` | `{"valid":42}` |
| `04_drafts/paper.md` | `本次问卷允许多选 [@q1]。共收到 42 份有效问卷。` |

### 1. 找到引文对应的段落

仍在仓库根目录运行。正文里的 `[@q1]` 对应账本的 `ref_id`，`fulltext_path` 相对于 `--input` 指定的目录。

```sh
python .agents/skills/paper-topic-literature/scripts/fulltext_indexer.py index --input .scratch/my-paper/01_literature/texts --ledger .scratch/my-paper/01_literature/refs.json --out-ledger .scratch/my-paper/01_literature/02_literature_ledger.json --out-jsonl .scratch/my-paper/01_literature/fulltext_chunks.jsonl
python .agents/skills/paper-topic-literature/scripts/fulltext_indexer.py search --index .scratch/my-paper/01_literature/fulltext_chunks.jsonl --query "问卷"
```

核对 `anchor`、`excerpt` 和原件。扫描版 PDF 提取不到文字时先做 OCR，没有可靠页码时按章节和段号查。建索引不会登记已读。实际读过后可用 [record-read 登记查阅位置](examples/qualitative-review-anchoring.md)。

### 2. 把数字指向结果字段

运行下面的命令取得结果文件的 SHA-256。把输出填入下方 `sha256` 的引号内，将 JSON 保存为工作区的 `03_backbone/evidence_map.json`。

```sh
python -c "from pathlib import Path; from harness.evidence import fingerprint; print(fingerprint(Path('.scratch/my-paper/02_evidence/results.json')))"
```

```json
{
  "schema_version": 1,
  "bindings": [{
    "claim_id": "C1",
    "sentence": "共收到 42 份有效问卷。",
    "sources": [{
      "id": "R1", "title": "问卷汇总", "location": "有效问卷数",
      "path": "02_evidence/results.json", "sha256": "替换为上一步输出",
      "pointer": "/valid", "decimals": 0, "group": "有效问卷", "unit": "份"
    }]
  }]
}
```

`sentence` 连标点都要与稿件一致。`/valid` 选取 JSON 中的数值，`decimals` 指定小数位。此例只核对登记的字段与数字，分组、单位、分母和统计方法仍需人工复核。来源改动后，先查明差异，再重建索引或更新映射，保存新记录。

### 3. 保存并复核

不调用模型也能检查现有稿件。第一条命令按 6.2 保存一份副本，关联原文与数据，跳过常规写作检查。第二条打开本地工作台。

```sh
python -m harness.run_record --workspace .scratch/my-paper --draft 04_drafts/paper.md
python scripts/run_harness.py --workspace .scratch/my-paper
```

记下返回的 `run_id`，按上文打开 6.2 的「本地复核记录」。练习中的多选转述需要人读原文，42 份可以直接对照结果字段。同一句出现多次时，可根据章节和上下文选定位置，再确认依据。下次保存修订稿时，可以给第一条命令加上 `--previous-run 上次运行编号`，沿用原句和来源均未变的复核决定。

如需用模型，先确认材料和工作区摘要可以发给所选服务，再勾选「保存稿件和检查记录」。**7.4** 用「整段粘贴」提交原稿，复核列表对应这份输入。**6.2** 核对最终保留的改稿。

工作台会更新 `04_drafts/` 下同一任务的最新稿，每次另存到 `.harness/runs/<运行编号>/`。若没有 `evidence.json`，先查 `report.json` 的 `evidence_error` 和引文、映射、索引。程序可能漏掉未标引文、未登记的论断。翻译和转述尤其需要核对上下文。

### 可选的模型复核建议

用完整运行编号替换 `RUN_ID`。第一条命令在本地导出原句和最多三段候选原文，跳过数值计算项。外发前先检查 `questions.json` 中的敏感内容。请模型按下方格式返回数组，保存到工作区的 `answers.json` 后再运行第二条。

```sh
python -m harness.review_packet --workspace .scratch/my-paper --run RUN_ID --out .scratch/my-paper/questions.json
python -m harness.review_packet --workspace .scratch/my-paper --run RUN_ID --answers .scratch/my-paper/answers.json --out .scratch/my-paper/reviewed.json
```

```json
[{"id":"照抄问题的 id","candidate":1,"relation":"supports","reason":"原文允许受访者选择多个选项。"}]
```

`candidate` 从 1 开始，`relation` 可填 `supports`、`contradicts` 或 `insufficient`，证据不足时可省略候选编号。记录变化后重新导出，使用新文件名。用「导入记录」查看 `reviewed.json`，模型建议只在这份副本中显示，作者决定保持原样。

[查看验证方法与适用范围](validation/evidence/README.md)
