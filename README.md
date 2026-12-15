# LeadFlow Lite

一个可解释、可测试的客户线索分流工具。它读取 CSV 中的客户线索，根据预算、紧急程度和数据完整度标记优先级，并输出可直接交给销售或运营处理的 CSV。

> 当前版本是可运行的规则基线，**尚未接入大模型、RAG 或飞书**。保留这一基线，是为了在后续升级 AI 工作流时进行同数据集对比。

## 解决的问题

销售和市场团队收到的线索通常来自表格、表单或聊天记录，人工逐条判断既慢又不一致。

本项目先提供一个透明、免费的最小方案：

- 输入客户公司、行业、预算和需求。
- 检查字段是否完整、格式是否正确。
- 判断高优先级或普通优先级。
- 标记需要人工审核的线索。
- 输出判断原因，便于复核。

## 快速开始

要求 Python 3.11 或更高版本，不需要安装第三方依赖。

PowerShell：

```powershell
$env:PYTHONPATH = "src"
python -m ai_automation examples/sample_leads.csv examples/sample_output.csv
```

macOS 或 Linux：

```bash
PYTHONPATH=src python -m ai_automation examples/sample_leads.csv examples/sample_output.csv
```

终端会输出处理摘要：

```text
Processed 4 lead(s): 1 high, 3 normal, 1 need human review.
Output: examples/sample_output.csv
```

未指定输出文件时，结果默认写入 `<输入文件名>_processed.csv`：

```powershell
$env:PYTHONPATH = "src"
python -m ai_automation examples/sample_leads.csv
```

## 输入格式

CSV 必须包含以下四列：

| 列名 | 含义 | 示例 |
|---|---|---|
| `company` | 公司名称，不能为空 | 星河智能 |
| `industry` | 行业，可以为空；为空时需要人工审核 | 智能硬件 |
| `budget_cny` | 人民币预算，必须是非负整数 | 150000 |
| `requirement` | 客户需求，不能为空 | 希望本周完成方案评估 |

示例：

```csv
company,industry,budget_cny,requirement
星河智能,智能硬件,150000,希望本周完成方案评估，请尽快联系
明德教育,教育,30000,希望了解课程助手的标准报价
远山零售,,0,有自动化需求，但行业和预算尚未确定
```

输入中的其他列会被保留。

## 输出格式

工具会在原有列后增加三列：

| 列名 | 含义 |
|---|---|
| `priority` | `high` 或 `normal` |
| `human_review` | `true` 表示需要人工审核 |
| `reasons` | 命中原因，多个原因使用分号分隔 |

当前规则：

- 预算大于等于 100,000 元：高价值线索。
- 需求包含“紧急”“本周”“尽快”“立即”：紧急线索。
- 行业为空或预算为 0：需要人工审核。
- 公司名称为空、需求为空、预算不是非负整数：拒绝该文件并报告行号。

## 运行测试

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

测试覆盖：

- 高价值与紧急线索识别。
- 普通线索处理。
- 缺失行业或零预算时转人工。
- 空公司、负预算、非整数预算校验。
- 缺少列、重复列、结果列冲突和同路径写入保护。
- CLI 正常输出、默认输出路径和错误退出码。

## 项目结构

```text
.
├── examples/
│   ├── sample_leads.csv
│   └── sample_output.csv
├── src/ai_automation/
│   ├── __init__.py
│   ├── __main__.py
│   ├── cli.py
│   ├── csv_processor.py
│   └── lead_router.py
├── tests/
│   ├── test_cli.py
│   ├── test_csv_processor.py
│   └── test_lead_router.py
├── .github/workflows/test.yml
├── .env.example
├── .gitattributes
├── .gitignore
├── pyproject.toml
└── README.md
```

执行流程：

```text
CSV 文件
   ↓
csv_processor.py 读取并校验每一行
   ↓
lead_router.py 判断优先级和人工审核标记
   ↓
csv_processor.py 写出新的 CSV
```

## 设计原则

- **可解释**：每条判断都返回具体原因。
- **可测试**：规则和错误路径均有自动化测试。
- **可比较**：后续模型版本使用同一输入和指标，与规则版对比。
- **隐私优先**：示例和测试只使用虚构数据，`.env` 不会提交到 Git。

## 后续路线

- [ ] 增加模型 API 模式，返回经过校验的结构化 JSON。
- [ ] 增加 20–30 条评测样本，比较规则版与模型版。
- [ ] 增加 RAG 产品资料检索和答案来源。
- [ ] 增加简单网页界面。
- [ ] 根据真实使用反馈决定是否接入飞书等平台。
- [ ] 增加 Playwright 端到端测试和公开 Demo。

## 贡献

欢迎提交 Issue 或 Pull Request。开始前请先运行现有测试，并让每个 PR 只解决一个明确问题。
