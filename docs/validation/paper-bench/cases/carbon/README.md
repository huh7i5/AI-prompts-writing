# 中美排放核算案例的数据记录

盲测只向作者提供 [brief.md](brief.md)。其中的 CSV 与 [observations.csv](observations.csv) 相同。评分端保留 [truth.json](truth.json) 和 [recompute.py](recompute.py)，后者可在不读取答案的情况下从六条记录独立生成表格。

## 数据出处与许可

感谢 Global Carbon Project 提供 [Global Carbon Budget 2026 国别数据](https://doi.org/10.18160/GCP-2026)，感谢 Our World in Data 处理与发布数据。原始国别工作簿的[文件记录及许可](https://meta.icos-cp.eu/objects/Zwy3Vk45XdhwcM2gGmo2QuPw)列明了领土排放和消费排放两张表。两项指标的定义及 OWID 的加工说明见[领土口径](https://ourworldindata.org/grapher/annual-co2-emissions-per-country)与[消费口径](https://ourworldindata.org/grapher/consumption-co2-emissions)。图表页按吨展示，本案例直接采用 OWID 汇总 CSV 的百万吨单位。

本案例中的数据摘录按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 提供。再利用时请保留 Global Carbon Project 和 Our World in Data 的署名、来源和许可链接，并说明所作改动。这里只筛选了行和列，并将所选记录另存为 UTF-8 CSV。派生统计量由案例脚本计算。

方法依据见 Friedlingstein 等的 [Global Carbon Budget 2026](https://doi.org/10.5194/essd-2026-895)（2026 年 11 月 10 日预印本，第 2.1 节、表 2 和图 5）。其中领土排放采用 Andrew 与 Peters 的 [2026v11 数据](https://doi.org/10.5281/zenodo.23667912)，消费核算更新自 [Peters 等（2011）](https://doi.org/10.1073/pnas.1006388108)。后者用于说明方法，三期观测都来自下述 OWID 快照。

## 提取与复算

2026 年 12 月 14 日读取 [owid/co2-data 固定提交](https://github.com/owid/co2-data/tree/22d9a01321ddec951b36f2bfc66e05dc6ad50ad8)（2026 年 11 月 10 日）。根据[字段说明](https://raw.githubusercontent.com/owid/co2-data/22d9a01321ddec951b36f2bfc66e05dc6ad50ad8/owid-co2-codebook.csv)，从[完整 CSV](https://raw.githubusercontent.com/owid/co2-data/22d9a01321ddec951b36f2bfc66e05dc6ad50ad8/owid-co2-data.csv)按 `iso_code` 选 CHN、USA，按 `year` 选 2000、2010、2022，保留原行序及 `country,year,iso_code,co2,consumption_co2` 五列。上游 CSV 的 SHA-256 为 `300fb68fe6b0d514ed7f5cf773df77d7e24a495438d84b76e2f39eba1584a0f7`。

在此目录用 Python 3 标准库即可离线执行。无参数时打印结果表，`--check` 校验摘录、题面、数值和引文对应关系。所有运算采用十进制数，最后按 `ROUND_HALF_UP` 舍入。

```powershell
python -X utf8 recompute.py
python recompute.py --check
```

如已将原始完整 CSV 下载到本地，还可校验其文件哈希并重新提取子集，与本目录摘录逐字比对。原始文件应保留下载时的换行格式。

```powershell
python recompute.py --check --source ./owid-co2-data.csv
```
