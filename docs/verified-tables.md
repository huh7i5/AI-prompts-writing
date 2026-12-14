# 让工作台对照你核过的表

数据已经算好，改稿时担心负号被删、数字放错行，或引文被归到另一篇文献，可以把核对过的值单独存一份。只需 Python 3.10 或更新版本。**本地核对不调用模型，不修改稿件。**

## 先用一篇真实试稿

在仓库根目录运行下面的命令。它会核对[试稿的主表](validation/paper-bench/runs/carbon-1-harness/round-1.md)与[独立复算的 12 个数值](validation/paper-bench/checks/carbon/02_evidence/verified_tables.json)。

```sh
python -X utf8 -m harness.verified_tables --workspace docs/validation/paper-bench/checks/carbon --draft docs/validation/paper-bench/runs/carbon-1-harness/round-1.md
```

复制稿件到另一个文件，将 2000 年的领土差从 `-2360.20` 改成 `2360.20`，再把命令末尾的文件路径换成副本。程序会指出行号、年份、列名、核定值和稿中值。还可以查看[按原文和出处核对的例子](validation/paper-bench/checks/speeches/02_evidence/verified_tables.json)。

## 换成自己的数据

在论文工作区的 `02_evidence` 文件夹里创建 `verified_tables.json`，按下面的格式填入已确认的数值或文字。推荐直接从分析结果导出，保留一份能追查的原始记录。用待检查的稿件生成核定表会把原有错误一起带入。

```json
{
  "schema_version": 1,
  "tables": [{
    "name": "站点流量",
    "key": "站点",
    "numeric": ["增量"],
    "required": true,
    "rows": [
      {"站点": "甲", "增量": "-2.00", "来源": "[@north]"},
      {"站点": "乙", "增量": "1000", "来源": "[@south]"}
    ]
  }]
}
```

- `name` 是发出提示时用的表名。程序用列名找到表，再用 `key` 指定的那一列找到每行。表内的行和列可以重新排序。
- `rows` 只列需要核对的行和列，每行字段须相同。未指定的单元格不检查。需要区分单位时，把单位写入列名或单独列出。
- `numeric` 列按数值精确比较，`−2` 与 `-2.00` 算作相同。请先按论文规定的精度舍入核定值。文字列逐字核对，允许单元格外层加粗等简单排版。
- `required` 表示整篇必须包含这张表。本地工作台默认只检查能按列名定位的表。单独运行上面的命令时，所有登记表都必须找到，核对不通过会返回非零退出码。

## 在本地工作台使用

将文件保存在当前工作区，写初稿或润色时开启检查。值不符时，工作台会列出冲突，交给作者处理。自动修补不会把这份文件中的核定值作为纠错信息发送给模型。若原稿或写作材料已含相同数据，调用模型写作时仍会发送这些材料。

[分章写作](chapter-guide.md)时各章只核对出现的表。核定文件有变动时，含管道符的章节会提示重查。导出合并稿时再次核对整篇，包括必须出现的表。纯网页端和直接复制提示词的方式不会读取本地文件。

程序支持常见的 Markdown 竖线表格。图片、合并单元格、正文叙述和引文的真实含义仍需另查。比如[这份试稿](validation/paper-bench/README.md)的主表数值全部正确，讨论却混淆了差距和差距变化量。
