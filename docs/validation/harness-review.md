# 论文写作工作台的重构与验证

2026 年 12 月 12 日 · 对照版本 [`f131faf`](https://github.com/huh7i5/AI-prompts-writing/tree/f131faf2e28923d3c2549943d3e170acc4daaf19)

一篇论文从结果段改到摘要，最容易丢掉的往往是数字的归属。以[共享单车论文](../examples/capital-bikeshare/paper.md)为例，表 1 中临时用户的工作日差值是 −764.6 次，注册用户是 +1019.2 次。两格对调后，所有数字仍在，合计也正确，文章对两个群体的解释却反了。旧版网页和 Python 检查都放过了这份稿件。

这次先把论文从原始材料传到改稿、核对和保存的过程接通。复制一段提示词依旧是最短的使用路径。需要做整篇论文时，工作台负责传递证据、运行检查、保留版本，作者负责解释结果和裁定材料冲突。

## 实测结果

| 复测内容 | 公开版 | 本次重构 |
| --- | --- | --- |
| 读取[早期工作区的三条研究结论](runs/2026-11-25-bike-sharing/workspace/03_backbone/03_claim_ledger.json) | 只有编号，正文 0/3 | 正文 3/3，连同适用范围、证据位置和复算状态传入 |
| 全文表 1 两个差值对调 | 两端均通过 | 两端均指出“两年合并”行的两个错误列 |
| 完整稿只把 −764.6 改为 +764.6 | 原先只检查数字集合 | 两端均指出一处符号错误 |
| 浏览器查询 DOI 时断网 | 查询 0/1，仍显示通过 | 显示查询失败，保留正文检查结果 |
| 模型只返回半段文字就断开 | 浏览器可能把半稿当作完成稿 | 两端报告中断，未完成的正文不进入成功保存流程 |
| 同一段无关英文交给 12 个评分器 | 11/12 通过 | 0/12 通过 |
| 重新评分 11 月 5 日的 12 份历史回答 | 12/12 通过 | 12/12 通过 |

**表格验证。** 两端在同语润色、去套话和调整自谦表达时，按表头、行标识和列名对齐 Markdown 表格。完整样稿能比对 47 个数值单元格，包括 39 个差值、3 对工作日和非工作日天数、5 个分析样本天数。换列顺序可以重新匹配。重名、缺行或改写了标签时，报告会列出可比数量。此处衡量改稿是否忠于原表。原表计算是否正确，另由样稿的独立脚本从日表和小时表复算。两个错稿各只改了一行，复算脚本和两个入口的判断一致。[双端检查](../../tests/test_table_fidelity.mjs) · [原始数据对照](../../tests/test_table_fidelity.py)

**整篇改稿。** 将全文作为原始材料，设定第一轮返回错列稿，第二轮返回原稿。两个入口都触发修正，第二轮仍带有完整任务和原始材料。本地还传入证据账本，网页则传入已保存的跨章笔记。用 Chrome 从 6.2 的粘贴入口运行，也能看到两轮各核对 47/47 个数值。另模拟模型中途断开，页面给出中断提示，上次成功保存的结果仍可读取。这里用固定回复隔离程序行为，真实模型能否自行改对要另测。[Python 回放](../../tests/test_workspace_evidence.py) · [浏览器回放](../../tests/test_browser_run_integrity.mjs)

**评分器。** 对每个任务各输入一份[历史回答](runs/2026-11-05/README.md)，再输入同一段英文 `Unrelated generic output ` 重复 12 次。两个版本均直接调用各自的 `evaluate_case_output`。旧规则常把“没有命中禁用语”视为通过。现在每题还要交付相应内容，例如 T06 要将方法、表格和摘要分别对应到 102、120 和 200，并指出冲突。无关文本是一个容易识别的对照，12 份历史回答也参与了开发。以上比例只反映这组固定输入，难以据此推断新论文的写作质量。[判定条件](cases.md) · [评分实现](../../harness/eval_runner.py)

## 从哪些实践里借鉴了什么

| 一手资料 | 项目里的取舍 |
| --- | --- |
| [Google DeepMind，科学数据整理与引文核对，2026-12-01](https://deepmind.google/blog/scientific-data-curation-citation-verification-with-google-antigravity/) | 将来源身份、原文位置和论断支持分开。当前按 DOI 精确查书目，账本保留阅读深度与支持说明。逐句阅读和判断仍需作者完成。 |
| [OpenAlex，按标识符检索单条记录](https://help.openalex.org/api/get-single-entities/) | Crossref 查不到时，按 DOI 直接查 OpenAlex，再比较返回值。题名相近只提供候选。自动查询最多 4 条，超出的数量单列。 |
| [Anthropic，长任务的 Harness 设计，2026-03-24](https://www.anthropic.com/research/harness-design-long-running-apps) | 用结构化材料交接任务。修订时只带原任务、证据、保留稿与检查意见。旧版回修把原始材料截在前 2,400 字符，新版完整保留这次请求，长文的上下文开销也会增加。 |
| [Anthropic，如何评测 Agent，2026-01-09](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) · [OpenAI，用运行记录改进 Agent，2026-05-12](https://developers.openai.com/cookbook/examples/agents_sdk/agent_improvement_loop) | 用最终文件和可复现的错稿检查结果。评分器自身安排正反两种输入，运行错误单列，模型服务失败不记作成功纠错。 |
| [Workflow Run RO-Crate，Process Run Crate 0.6](https://www.researchobject.org/workflow-run-crate/profiles/process_run_crate/) | 借鉴输入、执行、产物的关联方式。选择本地保存后，每次运行单独归档稿件和简明 JSON 记录，包含原文与输出的 SHA-256、各轮模型、检查状态、错误代码与保留轮次。使用项目自有格式。 |

## 接下来按什么顺序做

第一项已拆成四次交付，涉及来源版本、原文和数字定位、工作台交互与独立复测。[查看证据溯源开发计划](evidence-plan.md)

| 优先级 | 用户能做什么 | 具体改动和验收方法 |
| --- | --- | --- |
| 1 · 回到原文核对 | 点击一条引用，看到它实际支持的内容 | 将现有全文索引的页码、段落、原文片段及阅读范围关联到主张编号。用同一篇真文献配一条支持句和一条相反的句子，再遮去全文。三种情况分别呈现证据、冲突和证据不足。 |
| 2 · 分章接着写（已上线试用） | 数据更正后，知道哪些章节需要重查 | 按章保存进度。样稿中改动一个小时统计值，八部分中四处需要重查。漏登记的关联仍可能漏查。[复现中断与数据改动](chapters/README.md) · [LangGraph 持久化设计](https://docs.langchain.com/oss/python/langgraph/persistence) |
| 3 · 验证整篇写作质量 | [查看 12 篇原稿、用量和漏报](paper-bench/README.md) | 两个新题各做三对试写。已完成主表复算、书目匹配和同模型匿名评审。尚需真人比较文风和记录实际修稿时间。后续用新题复测，避免将已公开的答案当成未知输入。按研究划分测试集的做法参考 [HER-Bench 预印本，2026-12-06](https://arxiv.org/abs/2612.09903)。 |

决定是否增加独立审稿模型时，先看第三项里的具体错误。如果规则能定位的数字错列仍在发生，就修正数据对齐。遇到结论超出原文、替代解释遗漏这类需要判断的错误，再比较独立审稿能减少多少错误，以及增加多少成本。

## 怎样复现

在仓库根目录运行，使用 Python 3 和 Node.js 22。以下命令均可离线执行。

```sh
python -m harness.eval_runner --mode replay
python -X utf8 -m harness.paper_report --check
python -m unittest discover -s tests
node --test tests/*.mjs
python .agents/skills/ai-prompt-writing/scripts/pipeline_doctor.py selftest
python docs/examples/capital-bikeshare/day_analysis.py --check
python docs/examples/capital-bikeshare/hour_analysis.py --check
python docs/examples/capital-bikeshare/check_paper.py
```

复测评分器时可以加 `--cases T06,T09` 只看两题，或用 `--out-md report.md` 保存对照表。要实际比较模型输出，可在[使用说明](../agent-guide.md)里查看 `--mode compare`，这一步会向所选服务发送请求。
