# 分章写作与核对

[打开共享单车论文的只读样稿](https://huh7i5.github.io/AI-prompts-writing/builder/?task=5.1&chapters=sample)，无需密钥。点「接着核对」，进度从 2/8 变成 8/8。再点「数据变动后」。测试副本里一个差值从 +1232.3 变成 −1232.3，摘要、结果、讨论和结论都标上了「需重查」。点开摘要就能看到原句。

## 先在本地试一次

下载仓库，在仓库根目录用 Python 3.10 或更高版本运行。第一条命令复算小时统计，把[样稿](examples/capital-bikeshare/paper.md)、图片和依据复制到新目录。目录须为空或尚不存在。

```sh
python -X utf8 scripts/build_evidence_example.py --workspace .scratch/bike-chapters
python -X utf8 scripts/run_harness.py --workspace .scratch/bike-chapters
```

1. 打开[本地工作台](http://127.0.0.1:8765/builder/?task=5.1)，展开「分章写作」，选「已有正文」，点「离线逐章核对」。这一步不调用模型，也不改原稿。
2. 想停时点「本章完成后暂停」。等进度保存后，在终端按 Ctrl+C 停止服务。下次只运行第二条命令，点「离线逐章核对」，就能从第一个未完成的章节继续。意外中断时，已完成的章节会保留，没写完的半章需要重做。
3. 全部章节都显示「已核对」后，点「下载合并稿」。**浏览器只下载 Markdown 文件**。要在别处看图，请从工作区的 `06_submission/` 一起复制合并稿和 `figures/` 文件夹，保持相对位置。

## 换成自己的稿件

已有核对过的结果表或引文对照表，可以[让工作台按行列检查](verified-tables.md)。这一项可选，能在合并前发现负号写反、出处填错行或漏表。

停止样稿服务，另建工作区 `.scratch/my-paper`。按下表保存 UTF-8 文件，路径从新工作区算起。

| 手头的材料 | 保存位置 | 工作台选项 |
| --- | --- | --- |
| 已有正文 | `04_drafts/paper.md` | 已有正文 |
| 每章的要点和依据 | `03_backbone/04_outline.md` | 从大纲起草 |

手写时推荐用 `# 论文题目`、`## 方法`、`### 样本来源` 区分题目、章节和小节。用仓库预设自动生成的大纲，保留「章节安排与证据绑定」下的 `###` 章标题即可，末尾两份清单不会并入正文。保存后启动工作台。

```sh
python -X utf8 scripts/run_harness.py --workspace .scratch/my-paper
```

正文可以直接离线核对。只有大纲时，可按下文用本地 Agent 提交正文。也可以打开一章，在「模型设置」选好服务，勾选「用我的模型写作」，点「用模型写本章」。想连写几章就在章节列表勾选同一选项，点「连续写作并核对」。遇到需要你处理的章节会暂停。附录和参考文献只做核对。

**发送前请检查隐私和费用。** 写作时会把本章、项目设置和相关材料摘要发给所选模型，服务商可能收费。连续写作会逐章发送，暂停要等当前章完成。工作区的 `.harness/chapters/` 和 `.harness/runs/` 保存进度、稿件和核对记录，请妥善保管。

如果以前把密钥存在浏览器里，升级后需要重新填一次。工作台会按服务和地址分别检查密钥。切换服务或改地址后，请确认新地址再填对应的密钥。

## 数据改了，怎么找出要重看的章节？

样稿中，论断 `C04` 把四章和同一个结果联系起来。你可以在 `03_backbone/03_claim_ledger.json` 中用 `target_sections` 指定相关章节，用 `bound_evidence_ids` 指向证据。也可以按[依据核对指南](evidence-guide.md)在 `03_backbone/evidence_map.json` 中把原句对应到结果文件里的具体字段。

修改材料后点「刷新进度」→「只复查受影响的章节」。点开章节查看「有变动的材料」和「核对提示」。

- **缺材料**或**需修改**时，补齐来源或改稿，刷新后重新核对。
- **待作者确认**时，对照原件核实数字、单位、分母和结论，再点「我已核对，确认本章」。

未登记的关联可能漏查。即使全部显示「已核对」，仍要自己判断数据是否支持结论。[查看样稿实测](validation/chapters/README.md)

## 可选，用本地 Agent 交回一章

在仓库根目录运行第一条命令，从 `chapters` 列表找到目标章的 `id`，替换下面的 `CHAPTER_ID`。从大纲起草时，每条命令都加 `--mode outline`。

```sh
python -X utf8 -m harness.chapters status --workspace .scratch/my-paper
python -X utf8 -m harness.chapters request --workspace .scratch/my-paper --chapter CHAPTER_ID
```

让 Agent 按返回的 `prompt`、`material` 和 `context` 写这一章，保留指定标题，只把本章保存到 `.scratch/my-paper/chapter.md`。把同一次 `request` 返回的完整 `version` 填到 `VERSION`。

```sh
python -X utf8 -m harness.chapters submit --workspace .scratch/my-paper --chapter CHAPTER_ID --version VERSION --candidate .scratch/my-paper/chapter.md
```

`request` 和 `submit` 本身不调用模型。若提示版本变化，重新 `request`，对照新材料修订后再提交。回到工作台点「刷新进度」查看核对结果。

也可以在命令行把 `status` 换成 `resume`，离线核对到第一处需处理的章节，或加 `--limit 2` 先处理两章。用 `recheck` 只复查材料有变化的章节，用 `export` 导出已核对的合并稿。作者确认提醒时，用 `accept --chapter CHAPTER_ID --version VERSION`，版本号取自最新核对结果。
