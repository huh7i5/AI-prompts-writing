# 复算中美排放差距

[读论文](../04_drafts/revised.md) · [35 年逐年数据](annual.csv) · [查看原来的三期短稿](../README.md)

2006 至 2008 年，按领土算是中国排放量较高，按消费算是美国较高。对照 [2007 和 2008 年的差距](switch.svg)，可以看到两国排序没有变，改用消费口径对差距大小的影响却换了方向。

## 本地核对

在仓库根目录运行。只需 Python 3.10 或更新版本，不联网，也不会调用模型。

```sh
python -X utf8 docs/validation/study/annual/analysis.py --check
python -X utf8 docs/validation/study/annual/figures.py --check
```

第一条命令核验三份摘录的文件指纹、年份和计算关系，对照[最初的六条观测](../observations.csv)，再从国别数值复算正文的四张表。第二条从主版本重画[图 1](gap.svg)和[图 2](switch.svg)，按字节核对。去掉绘图命令的 `--check` 可重新保存两幅图。这些检查不评价论文论证或引文是否充分。

## 每一列怎么读

每行是一年。四列国别数值来自同一版原始 CSV，单位均为百万吨二氧化碳。样本取中国和美国的两个指标都有值的所有年份。数据未经插值、跨版本拼接或单位换算。

| 列名 | 含义 |
| --- | --- |
| `china_t`、`usa_t` | 中国、美国的领土排放，原字段为 `co2` |
| `china_c`、`usa_c` | 中国、美国的消费排放，原字段为 `consumption_co2` |
| `T`、`C` | 两种口径分别计算中国减美国，正值表示中国较高 |
| `B` | T 减 C，等于美国净调整额减中国净调整额 |
| `A` | C 的绝对值减 T 的绝对值，正值表示改用消费口径使差距扩大 |
| `china_net`、`usa_net` | 各国的消费排放减领土排放，含与所有贸易伙伴的联系 |

表 1 选取交叉前后及原研究的年份。表 2 比较起止年份。表 3 限定三个版本共同覆盖的 1990—2022 年。表 4 限用主版本的完整居中窗口。三年窗口对 2007 年取 2006—2008 年，五年窗口取 2005—2009 年。程序用十进制运算，输出表格时保留三位小数。

## 从公开原文件重新核算

感谢 Global Carbon Project 发布全球碳预算，感谢 Our World in Data（OWID）整理[国别排放数据](https://github.com/owid/co2-data)。下面每一行对应一次独立发布。三份摘录按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 提供。再利用请保留出处、许可和改动说明。本案例筛选国家代码 CHN 和 USA，将同年记录并列，并增加上述六列计算结果。

| 发布版本 | 本地摘录 | OWID 原文件 | 对应国别数据 |
| --- | --- | --- | --- |
| 2026 年 11 月 | [1990—2024](annual.csv) | [22d9a01](https://raw.githubusercontent.com/owid/co2-data/22d9a01321ddec951b36f2bfc66e05dc6ad50ad8/owid-co2-data.csv) | [GCP 2026](https://doi.org/10.18160/GCP-2026) |
| 2025 年 11 月 | [1990—2023](2025.csv) | [a569ebb](https://raw.githubusercontent.com/owid/co2-data/a569ebb8d1ed3bc5e26e251d8911a65fe84f5bb6/owid-co2-data.csv) | [GCP 2025](https://doi.org/10.18160/GCP-2025) |
| 2024 年 11 月 | [1990—2022](2024.csv) | [8726b7e](https://raw.githubusercontent.com/owid/co2-data/8726b7ecd9e8739269843bc9f2db8407a3ad4a49/owid-co2-data.csv) | [GCP 2024](https://doi.org/10.18160/GCP-2024) |

按发布年份将上表三个原文件分别保存为 `owid-2024.csv`、`owid-2025.csv` 和 `owid-2026.csv`。文件可放在任意目录。以下示例假定三个文件放在仓库根目录的 `.scratch` 中。

```sh
python -X utf8 docs/validation/study/annual/analysis.py --check --source 2024=.scratch/owid-2024.csv --source 2025=.scratch/owid-2025.csv --source 2026=.scratch/owid-2026.csv
```

也可以只指定一个版本。程序先比对 [analysis.py](analysis.py) 中的 SHA-256，再从指定的原文件提取两国全部配对年份并核对每一列。请保留下载时的原始字节，电子表格软件重新保存可能改变文件指纹。

[主版本字段说明](https://raw.githubusercontent.com/owid/co2-data/22d9a01321ddec951b36f2bfc66e05dc6ad50ad8/owid-co2-codebook.csv)和[全球碳预算方法](https://doi.org/10.5194/essd-2026-895)给出了来源和范围。本文用两项国别排放总量之差定义净调整额，并未复现原始工作簿的贸易转移表。三个发布版本共享数据来源，不能视作三组相互独立的观测。
