# 一份排放数据，三个研究问题

[研究问题和材料](project.json) · [204 条国别记录](emissions.csv) · [原论文](../04_drafts/revised.md) · [换成自己的项目](../../../study-guide.md)

三个版本的公开数据里，中美排放量按生产地算和按消费地算，能得到相同的判断吗？下面的图由本地程序直接从 CSV 生成。程序只按项目中指定的口径比较，没有预填结论或指定转折年份。

## 哪几年，两种算法给出的排序不同？

图中差额按中国减美国计算。2006 至 2008 年，蓝线在零以上，橙线在零以下。按领土排放，中国较高。按消费排放，美国较高。

![两条差额曲线在 2006 年和 2009 年先后转正](figures/trend.png)

## 差距转向时，哪些分项变化最大？

2007 年，消费口径下两国相差更多。2008 年，领土口径下两国相差更多。程序选取第一次出现这种变化的相邻两年，再看领土排放差额增加的 719.242 百万吨来自哪些分项。

![煤炭、石油等六个来源对领土排放差额变化的贡献，单位为百万吨二氧化碳](figures/contribution.png)

煤炭和石油合计占这次增量的 **94.78%**。煤炭项主要来自中国排放增加，石油项主要来自美国排放减少。分母是两国领土排放差额的增量。用这些数字无法判断政策或技术各自发挥了多大作用。

再用旧版数据核对转折年份。把消费排放的绝对差距减去领土排放的绝对差距，三个版本的结果都从正变负。只看两条曲线的升降方向，无法确定哪一项差距更大。

| 数据发布年份 | 2007 年差距之差（百万吨） | 2008 年差距之差（百万吨） |
| --- | ---: | ---: |
| 2024 | 236.826 | -1242.743 |
| 2025 | 204.946 | -1243.083 |
| 2026 | 125.198 | -1321.333 |

## 换一版数据，判断会变吗？

每个格子都把当年与前一年作比较。带叉号的格子表示一种口径下两国的绝对差距扩大，另一种口径下却缩小。三版数据共同覆盖 1990 至 2022 年，对应 32 个年度区间。

![三版数据中以 1992、1994、2006、2007、2008 年为终点的五个区间均出现相反判断，2021 年因版本而异](figures/agreement.png)

三个版本里有 5 个区间始终出现分歧。2020 至 2021 年的比较还会受到数据修订影响。按消费口径，2024 版的差距扩大 44.846 百万吨，2025、2026 版则分别缩小 97.507 和 38.879 百万吨。三个版本沿用同一数据体系，只能检查更新历史数据的影响。

## 在电脑上复算

在仓库根目录运行。需要 Python 3.10 或更新版本。首次安装依赖要联网，后两条命令可以离线运行，不需要模型账号。

```sh
python -m pip install -r requirements-research.txt
python -X utf8 -m harness.study --project docs/validation/study/research/project.json --workspace .scratch/emissions --prepare
python -X utf8 -m harness.study_assets --workspace .scratch/emissions
```

用浏览器打开 `.scratch/emissions/06_submission/preview.html`。图片已嵌入，单独复制这个文件也能查看。要编辑配图，可解压同目录的 `research.zip`，里面有 Markdown、PNG、矢量 SVG 和绘图数值。分享前请检查文字和图中是否含有不宜公开的内容。

| 想核对什么 | 工作目录中的文件 |
| --- | --- |
| 每道题找到了哪些原文和其他解释 | `02_evidence/readiness.md` |
| 原文具体内容和出处 | `01_literature/passages.json` |
| 缺失值、未使用的列和候选分项 | `02_evidence/profile.json` |
| 逐年比较、分项加总和跨版本结果 | `02_evidence/experiments.json` |
| 数值核对表和图表清单 | `02_evidence/verified_tables.json`、`02_evidence/figures.json` |

图文校验检查文件是否一致、图能否被 Markdown 识别、该核对的表值是否完整。核对原始数据时，请从同一份 CSV 另选目录重新计算。更换字体或绘图库版本可能改变图片的文件指纹。

## 换成自己的问题

复制 [project.json](project.json) 和 [emissions.csv](emissions.csv) 到同一个目录。每次更改输入后请另选工作目录。

1. **明确每个问题需要的材料。** `queries` 中的每一项是一组检索词，同组词要出现在同一段，命中任一组即可。`counter` 用来查反例和其他解释。只命中反例不能替代主要依据。程序按材料编号和行号定位，不把在线检索到的题录当作读过的文献。
2. **选取比较对象。** `analysis.kind` 填 `panel`。在 `group` 列中选定两个 `groups`，顺序决定谁减谁。`time` 为连续整数年份。`left` 和 `right` 是两项可比指标，项目作者要确认单位一致。只有一个数据版本时删去 `version`、`primary` 和问题中对 `versions` 的要求。
3. **选择要分解的区间。** `components` 列出组成第一项指标的分项。`focus` 设为 `switch` 时选两项绝对差距大小关系首次互换的区间，设为 `largest` 时选第一项组间差额变化幅度最大的区间。指定区间资料不足时不换年份。默认 `auto` 在可分解区间里优先找首次互换，否则选变动最大的区间。只核算数值构成，不检验因果。
4. **检查是否可以起草。** 每题的 `requires` 可组合 `sources`（原文段落）、`comparison`（可比结果）、`components`（已完成分项分解）、`versions`（多版本共同期比较）。缺任一项，程序列出缺口。找到段落只表示材料可供核对，仍需作者判断它能否支持结论。
5. **决定是否用模型写作。** 将命令中的 `--prepare` 换为 `--live`，工作目录换为 `.scratch/emissions-paper`。这一步需要登录 Codex CLI，会把选定的材料、分析结果和文稿发给模型，详见[使用说明](../../../study-guide.md)。通过检查后，图文包内的主文件会变为 `paper.md`。

想试试程序能否自行发现分项，可以在副本中删掉 `analysis.components`，保留第二题的分项要求。程序会提出可加总的候选列，并停下来提醒你核实含义。它不会凭加总相等就认定几列具有相同单位。若多于八个待选数值列，程序只试所有列合计。缺失值不按零处理。

## 数据和方法

本例使用 Global Carbon Project 发布、Our World in Data 整理的[三份固定版本](../annual/README.md)。按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用。保留中美两项指标同时有值的年份，增加六个领土排放分项和版本列，未填补缺失值。项目中的中文材料为注明出处的教学笔记。分项数值取自原文件，2025、2026 版中国早期合计有 8 个火炬燃烧值为空，涉及这些值的区间不做分项分解。

从原文件核对摘录时，按[下载说明](../annual/README.md)保存三份 CSV，在仓库根目录运行下列命令。

```sh
python -X utf8 docs/validation/study/research/extract.py .scratch/owid-2024.csv .scratch/owid-2025.csv .scratch/owid-2026.csv
```

逐题检索借鉴 [PaperQA2](https://github.com/Future-House/paper-qa#paperqa2-algorithm) 先收集资料再组织回答的做法，沿用仓库的本地段落索引。分析用 [pandas](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.pivot.html) 按年份和组名配对，用十进制数运算。图表由 [Matplotlib](https://matplotlib.org/stable/api/_as_gen/matplotlib.figure.Figure.savefig.html) 绘制，预览用 [markdown-it-py](https://markdown-it-py.readthedocs.io/en/latest/using.html) 解析。以上工具只用于本地研究流程，直接复制提示词无需安装。
