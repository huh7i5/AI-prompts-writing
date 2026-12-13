# 做文献综述时，怎样查回原文

一篇访谈研究发现，医生经常跳过电子病历中的弹窗提示。这个结论能用来描述所有基层医疗机构吗？先查清论文访谈了谁，有哪些机构没有纳入。

下面沿用教学材料中的两个编号，说明怎样核对调查对象和适用范围。示例中的研究和数字只供练习，引用真实研究时请核对原文。

---

## 一、找到对应的原文

先在[文献账本](../../.agents/skills/paper-topic-literature/templates/02_literature_ledger.schema.json)中登记文献编号 `chen2023fieldwork` 和 `taylor2024policy`，再把两份材料放入 `sources` 文件夹。示例中的 `chen2023_fieldwork.md` 有两页，`taylor2024_policy.md` 有一页。Markdown 中的页码来自单独成行的 `--- Page 1 ---` 等标记。没有可靠页码时，按章节和段号定位。

```bash
python .agents/skills/paper-topic-literature/scripts/fulltext_indexer.py index \
  --input ./sources --out-jsonl ./fulltext_chunks.jsonl --ledger ./02_literature_ledger.json

python .agents/skills/paper-topic-literature/scripts/fulltext_indexer.py search \
  --index ./fulltext_chunks.jsonl --query "警报 疲劳 跳过 弹窗 24 名 城区 农村" --top-k 3
```

以下节选两条命中结果。完整结果还会列出文件和段落的指纹、片段编号 `chunk_id` 以及提取方式。建索引时保留原有的阅读记录。

```json
{
  "query": "警报 疲劳 跳过 弹窗 24 名 城区 农村",
  "total_hits": 2,
  "top_hits": [
    {
      "score": 3.0,
      "anchor": "[chen2023_fieldwork.md, p.1, para.1]",
      "excerpt": "通过对某市 3 家社区卫生中心共 24 名全科医生的半结构化访谈，作者指出基层电子病历弹窗警告平均每天触发 42 次，导致约三分之二的常规提示被直接跳过。"
    },
    {
      "score": 2.0,
      "anchor": "[chen2023_fieldwork.md, p.2, para.1]",
      "excerpt": "研究同时交代该观察仅涵盖城区三家站点，农村乡镇卫生院因接诊节奏不同未纳入比较，因此外推范围有限。"
    }
  ]
}
```

---

## 二、读过后登记，再决定能写到哪一步

第一段给出访谈人数，第二段限定了地区。两段都读过后，替换下面的片段编号和阅读者，记录实际查阅范围。另一份材料按同样步骤核对。

```bash
python .agents/skills/paper-topic-literature/scripts/fulltext_indexer.py record-read \
  --index ./fulltext_chunks.jsonl --ledger ./02_literature_ledger.json \
  --ref-id chen2023fieldwork --chunk-id "第一页的片段编号" --chunk-id "第二页的片段编号" --actor "阅读者"
```

`FULLTEXT_READ` 只说明查阅过正文中的具体段落。若文件被替换，旧记录仍然保留，需重新建索引并核对改动。

> 一项访谈研究记录了医生跳过弹窗提示的情况。受访的 24 名全科医生都来自三家城区社区卫生中心，研究没有纳入农村乡镇卫生院 [@chen2023fieldwork]。另一项研究分析了 2018 至 2023 年的 18 份市政政策档案，发现重新设计弹窗并配合分诊护士预筛后，提示被跳过的比例有所下降 [@taylor2024policy]。

---

## 三、检查引用编号和阅读范围

```bash
python .agents/skills/paper-topic-literature/scripts/lit_gate_check.py \
  --draft ./review_para.md --mode related-work --ledger ./02_literature_ledger.json
```

完成两份材料的阅读登记后，可以检查草稿中的引用。下面给出通过时的输出格式。

```json
{
  "mode": "related-work",
  "status": "PASS",
  "blocker_count": 0,
  "warn_count": 0,
  "findings": []
}
```

`PASS` 表示脚本没有发现规则覆盖的问题。作者仍要核对每个观点的依据。例如这里的访谈仅覆盖三家城区机构，无法据此推断农村乡镇卫生院的情况。
