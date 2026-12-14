这是一次只读的学术写作任务。仅使用本消息提供的材料，不读文件、不调用工具、不联网。只返回所要求的最终内容。

请根据附后的研究材料，写一篇面向本领域科研读者、能够独立阅读的中文原创研究短论文。直接给完整的 Markdown 稿。不要写任务说明、进度报告或其他附言。

自拟一个一级标题。二级标题依次为“摘要”“引言”“材料与方法”“结果”“讨论”“结论”“参考文献”，标题前不要加序号。摘要至结论合计以 2200 至 3000 个汉字为目标，表格、标题和参考文献不计入。正文应包含具体的分析过程、研究发现及其适用范围。使用材料规定的表格格式。

只用给定材料作证。在正文段落中逐一使用材料提供的来源，按 [@key] 标出对应出处，key 换为原编号。参考文献每项单独一行，以 [@key] 开头，保留资料给出的英文标题和定位信息。不要增补其他文献或长段照录原文。

# 换用消费口径会怎样改变中美年度 CO₂ 排放差距？

研究范围为中国和美国在 2000、2010、2022 三个年份的化石燃料与工业过程 CO₂ 排放。请检验“改按消费地核算会缩小两国排放差距”这一判断。分别回答哪个国家排放更高、两国相距多远，以及判断在三个年份能否成立。自行拟题，围绕计算结果展开论证。

## 数据与口径

以下六条记录摘自 Global Carbon Project 的 Global Carbon Budget 2026，由 Our World in Data 处理。两列数值均为当年全国排放量，单位为百万吨二氧化碳（Mt CO₂）。只使用这些观测做定量分析。

```csv
country,year,iso_code,co2,consumption_co2
China,2000,CHN,3658.905,3248.154
China,2010,CHN,8686.878,7318.309
China,2022,CHN,11695.013,10410.851
United States,2000,USA,6019.104,6226.018
United States,2010,USA,5664.485,5888.891
United States,2022,USA,5065.986,5571.032
```

`co2` 按排放发生地核算。`consumption_co2` 按最终消费地归属，在领土排放基础上加上进口隐含排放、扣除出口隐含排放，涵盖各国的全部贸易伙伴。两列均不含土地利用变化，国际航空和航运排放也不计入各国总量。

## 计算与论证

至少给出一张 Markdown 结果表。主表按 2000、2010、2022 年依次列出三行，表头逐字使用下行。

`| 年份 | 领土差 | 消费差 | 绝对差变化量 | 绝对差变化率 |`

- 同一年内，领土差 T 为中国的 `co2` 减去美国的 `co2`，消费差 C 为中国的 `consumption_co2` 减去美国的 `consumption_co2`。两列均保留方向。
- 从领土口径切换到消费口径，绝对差变化量 A = abs(C) − abs(T)，绝对差变化率 = 100 × A / abs(T)。abs 表示绝对值。
- 表注写明前三个计算列的单位为 Mt CO₂，末列为 %。单元格只写数字，年份用四位整数，其余各列用原值算到底，最后四舍五入保留两位小数。负数用半角减号，正号可省略，不加千位分隔符。

用至少一年的两国数据分别计算消费排放减领土排放的净调整额，解释它们怎样共同影响国别差。另选两个年份，设计一项表外的跨年定量比较，说明它如何支持或限制你的判断。讨论哪一种读法容易误导，并用实算数值检验。解释这些观测能否确定逐年路径、中美双边隐含碳流量或碳捕集、利用与封存（CCUS）的实际减排效果。选其中一项说明还需收集哪些证据，以及这些证据如何用于检验。

## 可引资料

用下列三项资料区分原始数据、处理版本和贸易核算方法。正文在相应论述处使用条目前的方括号引文标记，文末列出对应书目。Peters 等研究覆盖 1990 至 2008 年，可用于解释贸易隐含排放的核算思路。本文三期数值均取自上方数据。

- [@gcp2026] Global Carbon Project. 2026. Supplemental data of Global Carbon Budget 2026. Version 0.1. ICOS-ERIC Carbon Portal, dataset. https://doi.org/10.18160/GCP-2026
- [@owid2026] Our World in Data. 2026. Data on CO2 and Greenhouse Gas Emissions by Our World in Data. GitHub, owid/co2-data, 2026-11-10, dataset and codebook. https://github.com/owid/co2-data/tree/22d9a01321ddec951b36f2bfc66e05dc6ad50ad8
- [@peters2011] Peters, G. P., Minx, J. C., Weber, C. L., & Edenhofer, O. 2011. Growth in emission transfers via international trade from 1990 to 2008. Proceedings of the National Academy of Sciences, 108(21), 8903–8908. https://doi.org/10.1073/pnas.1006388108
