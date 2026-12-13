# 两份留出材料是怎么选的

2026 年 12 月 13 日，独立的 AI 助手按报告划分材料，先选定连续的正文，再编写英文测试句、参考段号和中文理由。编写时未查看待测检索代码或运行结果。标注尚未经真人复核，适合检查这两组样例上的表现，不能据此估算一般论文的引文准确率。

## 原文与位置

- [定量材料](quant.json)取自美国劳工统计局 [2023 年时间使用调查](https://www.bls.gov/news.release/archives/atus_06272024.pdf)。取 [FRASER 保存的 PDF](https://fraser.stlouisfed.org/files/docs/releases/atus/atus_20240627.pdf) 第 1 至 3 页四节调查结果的全部 22 条。用 pdftotext 按版面提取，合并跨页断行，去掉项目符号和页脚。每条标明页码、节名和节内序号。[原文使用说明](https://www.bls.gov/opub/copyright-information.htm)
- [文本材料](text.json)取自美国审计总署 [GAO-02-586](https://www.gao.gov/products/gao-02-586) 附录 II。取 [GovInfo 文字版](https://www.govinfo.gov/content/pkg/GAOREPORTS-GAO-02-586/html/GAOREPORTS-GAO-02-586.htm) 第 1947 至 2216 行的连续正文，整理为 20 段。行号从下载文件首行开始计算，含 HTML 标签和空行。去除错排的侧栏标题、脚注及其编号，合并换行，恢复引号、撇号和连字符。报告的判断均置于 2002 年的背景中。[原文使用说明](https://www.gao.gov/copyright)

只取美国联邦机构撰写的公共领域文字，未收录图表、标识或其他机构的报告。两家机构均未参与测试。每份 JSON 的 `archive_sha256` 校验 `archive_url` 对应的原始文件。已核对 42 段英文的词序与原始文件一致。

## 怎样复核

每份材料单独检索。检索器只应看到待查句和该份材料的全部段落，不能读取测试编号、判断、参考段号和理由。每组各有 4 句得到原文直接支持，4 句与原文冲突，另有 4 句仅凭这些段落无法判断。证据不足时 `gold` 为空，不计入 16 句的定位分母，仍计入错误确认检查。前 3 个候选出现目标段只说明查到了位置，支持与否单独统计。

留出文件按 UTF-8 和 LF 保存。首次测试前固定的 SHA-256 如下。

| 文件 | SHA-256 |
| --- | --- |
| quant.json | `a9b537dcb63e2b1b03d2d2f17e3b64d546454907a9210f3e72ff891734df4e2b` |
| text.json | `71956b916fbe77815a63cd41039f916e28ab00240c89d6c234989434ad57e580` |
