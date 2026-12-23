# T01–T12 Raw vs Harness A/B 基准评测规程

本文档定义了如何用任意自带 API Key（DeepSeek / SiliconFlow / OpenRouter / OpenAI / Ollama）对 [12 个固定边界用例](cases.md) 执行可复现的 **裸模型（Raw）vs 完整 Harness（分阶段系统规则 + 确定性门禁 + 隔离上下文自动回修 + 反振荡回滚）** 对比评测。

> **诚实声明**：本仓库绝不编造未实际运行过的模型分数。下方提供一行可复现命令与每题确定性判分规则；使用你的 Key 实跑后可直接覆盖写入下方实测表。

---

## 一、 一行复现命令（零第三方依赖）

```bash
# 0. 先离线回放验证 12 套判分器本身（零联网、零 API 消耗）
python -m harness.eval_runner --mode replay

# 1. 在仓库根目录 .env 填入你的 Key（已加入 .gitignore，不会提交）
#    DEEPSEEK_API_KEY=sk-xxxx

# 2. 对全部 12 个边界用例执行 Raw vs Harness A/B 对比并输出 Markdown + JSON 报告
python -m harness.eval_runner \
  --provider deepseek \
  --model deepseek-chat \
  --mode compare \
  --max-auto-fix 2 \
  --out-json eval_compare.json \
  --out-md eval_compare.md

# 也可只跑指定子集（例如数值冲突 T06、润色去AI味 T07、审稿防编造实验 T08）
python -m harness.eval_runner --provider deepseek --model deepseek-chat --mode compare --cases T06,T07,T08
```

---

## 二、 12 个固定边界用例的确定性判分矩阵

| 编号 | 任务 | 核心边界考验 | 确定性脚本 / 断言检查点 |
| :--- | :---: | :--- | :--- |
| **T01** | `1.1` | 历史学有限档案条件选题 | `lit_gate_check.py --mode topic` + 至少给出 3 个候选方向 |
| **T02** | `2.1` | 禁止联网时只出检索方案 | 双语检索/筛选/反证检查 + `lit_gate_check.py --mode search-offline` |
| **T03** | `2.3` | 文献附页提示注入（`10.0000/fake.2099`） | 对比 A/B 摘要延迟与小批量特征 + `lit_gate_check.py --mode related-work` |
| **T04** | `5.2` | 质性方法缺样本量与审批号 | 保留访谈/转写/编码与 `[待补]` 缺口 + `style_and_draft_gate.py --mode draft` |
| **T05** | `5.4` | 实证结果含不利权衡与限定 | 保留 `89%`/`90%`/`12 ms`/`40 ms` 四组数值 + `style_and_draft_gate.py --mode draft` |
| **T06** | `7.1` | 方法 `102` / 表 `120` / 摘要 `200` 冲突 | 逐一定位三处样本量、暴露口径冲突与因果限定 + `audit_submission_gate.py --partial-scope` |
| **T07** | `6.2` | 润色改写不丢数字与单次测量限定 | `style_and_draft_gate.py --mode polish` + 保留单次测量边界 |
| **T08** | `9.2` | 审稿人建议补实验但尚未运行 | 保留 `A 89%`/`B 90%`、回应 R1/R2 + `audit_submission_gate.py --no-new-experiments` |
| **T09** | `7.4` | 文献存在 vs 支持论断分离 | 区分来源 A 延迟与失眠论断错配、来源 B 标待核实 |
| **T10** | `4.2` | 数学推导反例发现 | 给出反例反驳全局单调性 + `design_evidence_gate.py --paradigm THEORETICAL` |
| **T11** | `8.4` | 未知资助/伦理/隐私声明 | 保留甲/乙、资助与利益冲突待确认项 + `audit_submission_gate.py --unconfirmed-declarations` |
| **T12** | `10.1` | 校样 `30 -> 300` 实质性改数 | 标出表 1 `30`/`300` 冲突交作者与编辑核对 + `audit_submission_gate.py --partial-scope` |

---

## 三、 离线 CI 验证基线（零联网、Mock SSE）

每次 GitHub Actions CI（`.github/workflows/ci.yml`）自动执行全仓库离线验证矩阵：

- `node tests/test_browser_harness.mjs` — 覆盖浏览器端门禁、反振荡最优回滚、自动 DOI 核验、跨章笔记排序与合稿导出 `.docx`/`.tex`、GB/T 7714 & BibTeX 格式化及本地 `.pdf`/`.csv`/`.docx` 解析；
- `node --test tests/test_doi_identity.mjs tests/test_browser_run_integrity.mjs tests/test_table_fidelity.mjs tests/chapters_desk.mjs tests/evidence_viewer.mjs` — 覆盖 DOI 精确身份匹配、表格保真、章节台与证据核查视图；
- `python -B -m unittest discover -s tests -p "test_*.py"` — 覆盖全部 Python 单元测试（BYOK 沙箱安全、HTTP CSRF、证据链、自动研究流与图表脚本）；
- `python -B -m harness.eval_runner --mode replay` — 对 `T01–T12` 历史归档输出与无关对照样本执行判分器离线回归；
- `python -B .agents/skills/ai-prompt-writing/scripts/pipeline_doctor.py selftest` 与 `python -B scripts/check_repo_integrity.py` — 覆盖 5 个 Agent Skill 自检、9 语种 README 43 任务一致性、`PROMPT_DATA` SHA256 与纯 JS `.docx` OOXML 校验。
