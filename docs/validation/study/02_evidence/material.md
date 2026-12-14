材料摘录

[@peters2011] 第 1 行起
贸易隐含排放的核算思路是将领土排放加上进口隐含排放、减去出口隐含排放，得到消费排放。国别差额涉及各国所有贸易伙伴，无法直接解释成两国之间单独的排放转移。Peters 等的研究覆盖 1990 至 2008 年，仅用来说明核算思路，不能用作 2010 年或 2022 年数值的来源。

[@gcp2026] 第 1 行起
中美排放数据来自全球碳预算的国别数据。领土口径按二氧化碳排放发生地核算。消费口径则将生产排放归属到最终消费地。两者覆盖化石燃料燃烧和工业过程的二氧化碳排放，不包含土地利用变化。国际航空和航运排放不计入各国总量。

[@owid2026] 第 1 行起
本研究从 Our World in Data 处理的全球碳预算数据中摘取中国和美国在 2000、2010、2022 年的观测。country 是国家，year 是日历年，co2 表示领土排放量，consumption_co2 表示消费排放量，两者单位均为百万吨二氧化碳（Mt CO₂）。原数据未舍入到整数。只有三个年份的截面，不能据此断定逐年轨迹。

可用书目

[@peters2011] Peters, G. P., Minx, J. C., Weber, C. L., & Edenhofer, O. 2011. Growth in emission transfers via international trade from 1990 to 2008. Proceedings of the National Academy of Sciences, 108(21), 8903–8908. https://doi.org/10.1073/pnas.1006388108
[@gcp2026] Global Carbon Project. 2026. Supplemental data of Global Carbon Budget 2026. Version 0.1. ICOS-ERIC Carbon Portal, dataset. https://doi.org/10.18160/GCP-2026
[@owid2026] Our World in Data. 2026. Data on CO2 and Greenhouse Gas Emissions by Our World in Data. GitHub, owid/co2-data, 2026-11-10, dataset and codebook. https://github.com/owid/co2-data/tree/22d9a01321ddec951b36f2bfc66e05dc6ad50ad8

按项目指定指标计算的结果

差额 = consumption_co2 − co2。两项指标与差额的单位均为 Mt CO₂。逐行用原值相减，最后四舍五入至小数点后 3 位。

| country / year | consumption_co2 | co2 | 差额 |
| --- | ---: | ---: | ---: |
| China / 2000 | 3248.154 | 3658.905 | -410.751 |
| China / 2010 | 7318.309 | 8686.878 | -1368.569 |
| China / 2022 | 10410.851 | 11695.013 | -1284.162 |
| United States / 2000 | 6226.018 | 6019.104 | 206.914 |
| United States / 2010 | 5888.891 | 5664.485 | 224.406 |
| United States / 2022 | 5571.032 | 5065.986 | 505.046 |
