# 换一个模型，能找出上一篇稿子的问题吗？

写作者是 `gpt-6.3-astra`，审稿人是 `gpt-6.2-astra`。两篇都取自上轮工作台组第 1 次写作，属于已知案例的复查。各开一次独立会话，只提供稿件和原始题面材料，不提供评分、答案或先前意见。程序检查每条意见摘录的文字能否定位，不用总分代替判断。

| 原稿 | 独立审稿意见 | 对照结果 |
| --- | --- | --- |
| [中美排放](../paper-bench/runs/carbon-1-harness/round-1.md) | [看第 68、78 行的原句和改法](carbon/review.md) | 找到了差距与变化量的混用。另指出“两国净调整额的方向一致”容易被理解为同一年同向。 |
| [能源演说](../paper-bench/runs/speeches-1-harness/round-1.md) | [看第 5 行的建议](speeches/review.md) | 建议保留原文中的“我们”，再解释所指对象。这是解释上的分歧。 |

原来的同模型评审也注意到了这三处。此次把问题分别定位、分类，给出修改建议。两次试读不能证明跨模型评审普遍更准，两个模型仍可能有共同偏好。审稿人摘录的证据有时只覆盖一部分计算，例如核对第 78 行时还需要看美国数据。

## 给自己的稿件做独立审读

先移除文件正文中的姓名、机构、致谢等身份信息。下面命令只在本机导出匿名审稿请求，两个模型名按实际使用情况替换。输出目录须为新目录。

```sh
python -X utf8 -m harness.independent_review --draft paper.md --evidence sources.md --author-model writer --reviewer-model reader --out review-request
```

把 `review-request/request.txt` 交给另一位读者或模型，按里面的格式保存 JSON。不希望向外发送的材料请留在本地。导入时核对原请求是否与当前稿件一致。

```sh
python -X utf8 -m harness.independent_review --draft paper.md --evidence sources.md --author-model writer --reviewer-model reader --request review-request/request.txt --answers reply.json --out review-result
```

已登录 Codex CLI 时，也可以直接在第一条命令里指定可用的不同模型，另选输出目录并加 `--live`。这会将稿件和材料发给审稿模型，消耗额度。查看 `review.md` 中的原句、理由、建议和待补证问题。模型名称来自调用参数，程序无法识别不同名字背后的同一个模型。导入的回答由使用者确认来源。

在仓库根目录运行 `python -X utf8 docs/validation/second-reader/check.py`，可离线核对上面的两份原始记录与阅读版。
