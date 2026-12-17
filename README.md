# LeadFlow AI

把一条非结构化的客户咨询，变成可解释、可审核的销售判断与跟进建议。

本项目是一个面向 AI 产品经理作品集的垂直应用：DeepSeek 负责信息抽取、摘要和回复草稿；本地规则负责优先级、人工审核和一致性保证。

> 当前是可本地运行的 MVP，已完成 30 条合成线索的真实 DeepSeek 评测；尚未接入飞书、RAG 或真实客户试用。产品决策见 [docs/PRODUCT.md](docs/PRODUCT.md)，实测报告见 [eval/results/v1/report.md](eval/results/v1/report.md)。

## 当前能力

- 在本地网页输入一段客户原始咨询。
- 调用 DeepSeek API，要求模型返回结构化 JSON。
- 提取公司、行业、人民币预算和需求；未知字段保持为空。
- 由可解释规则计算优先级：
  - 预算达到 100,000 元为 `high_value_budget`。
  - 原始咨询包含明确催促表达，或“本周/下周/月底”等时间与具体交付、启动、联系动作组合时，才标记 `urgent_requirement`；单独提到开会或未来日期不算紧急。
  - 否定表达（如“不着急”“不需要尽快”）不会触发紧急判断。
  - 优先级只根据客户原始咨询判断，不使用模型生成的 `requirement` 摘要。
- 公司、行业或预算缺失、预算为 0 时标记人工审核。
- 生成判断摘要、建议下一步动作和可编辑的回复草稿。
- 对模型返回进行字段、类型和取值校验，失败时给出明确错误。
- 附带 30 条带标准答案的合成评测集和可重复运行的评测脚本。
- 记录准确率、漏判率、响应耗时 P50/P90、Token 用量和字段不一致样例。
- 保留 CSV 规则分流 CLI，作为无模型基线。
- 仅依赖 Python 标准库，无需安装第三方包。

## 快速开始

要求 Python 3.11 或更高版本。

### 1. 配置 DeepSeek API Key

在项目根目录复制模板：

```powershell
Copy-Item .env.example .env
notepad .env
```

把 `MODEL_API_KEY=` 后面填写为你的真实 DeepSeek API Key。

```dotenv
MODEL_API_KEY=sk-你的真实密钥
MODEL_BASE_URL=https://api.deepseek.com
MODEL_NAME=deepseek-chat
```

`.env` 已被 `.gitignore` 忽略，不会提交到 GitHub。不要把真实 Key 发到聊天、截图或 README。

### 2. 启动本地网页

```powershell
$env:PYTHONPATH = "src"
python -m ai_automation.web
```

浏览器打开：

```text
http://127.0.0.1:8000
```

如果 8000 端口被占用：

```powershell
python -m ai_automation.web --port 8001
```

在 PowerShell 按 `Ctrl+C` 停止服务。

页面内置“高意向线索”“常规咨询”“信息不全”三个示例，可先点击示例，再点击“生成分析与跟进建议”。

## 工作流程

```text
客户原始咨询
    ↓
本地网页 POST /api/assess
    ↓
DeepSeek 返回结构化抽取、摘要、动作和回复草稿
    ↓
本地 JSON 与字段校验
    ↓
本地规则计算 priority、human_review、reasons、missing_info
    ↓
网页展示可解释结果，人工确认后使用回复
```

核心分工：

- 模型：理解自然语言、抽取信息、生成建议。
- 规则：高价值预算与紧急关键词判断，保持结果一致。
- 程序校验：拒绝非法 JSON、错误类型、越界数值和空字段。
- 人工：使用回复草稿前必须确认；当前不会自动发送。

## 运行测试

测试不消耗 DeepSeek 额度，使用模拟 API 响应验证请求构造、响应解析、异常处理和网页接口。

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

当前包含紧急语境与否定表达的扩展测试，覆盖：

- `.env` 读取与已有环境变量优先级。
- 模型 JSON 解析与字段校验。
- 高价值、明确时限、否定语境、缺失信息等规则护栏。
- DeepSeek 请求构造、错误处理与 Key 不泄露。
- 本地网页、健康检查和 `/api/assess` 接口。
- 评测数据集完整性、标准答案一致性、指标计算、成本估算和报告生成。
- 原有 CSV 读写、规则分流与命令行入口。

## 真实模型评测

评测集：[eval/leads_v1.csv](eval/leads_v1.csv)。

30 条样本全部为合成数据，不包含真实客户或个人信息，分为：

| 类型 | 数量 | 主要考察 |
|---|---:|---|
| `high_complete` | 6 | 高预算、紧急关键词、预算门槛边界 |
| `normal_complete` | 6 | 完整但普通的线索、中文数字预算 |
| `missing_industry` | 4 | 缺少明确行业时是否保持为空 |
| `missing_budget` | 4 | 预算未确定或仍在审批时是否幻觉 |
| `missing_company` | 4 | 未提供公司名称时是否转人工 |
| `vague_urgent` | 3 | 信息很少但出现紧急关键词 |
| `complex_multi_intent` | 3 | 多需求、多产品和否定语境 |

每条样本包含原始咨询、预期公司、行业、预算、优先级、人工审核、原因、缺失信息和标注说明。

运行评测会真实调用 DeepSeek 并消耗少量额度：

```powershell
$env:PYTHONPATH = "src"
python -m ai_automation.evaluation --dataset eval/leads_v1.csv --delay-seconds 0.3 --output eval/results/v1
```

先只测 2 条做快速验证：

```powershell
python -m ai_automation.evaluation --limit 2 --output eval/results/smoke
```

输出文件：

- `results.csv`：每条样本的预期值、预测值、Token 和耗时。
- `summary.json`：全部聚合指标、字段不一致与结构化错误。
- `report.md`：可直接阅读的评测报告。

已提交的 30 条真实 DeepSeek 评测结果：

- 请求成功率：100%
- 公司、预算、优先级、原因、人工审核、缺失信息准确率：100%
- 行业严格精确匹配准确率：93.3%
- 明确预算召回率：100%；缺预算时的预算幻觉率：0%
- 人工审核漏判率：0%；JSON / 结构校验失败率：0%
- P50 响应时间：1597.7 ms；P90：2323.9 ms
- Token：10,098 Prompt + 4,503 Completion = 14,601 Total

行业的两条“不一致”是标注粒度不同：标准答案为“零售”“餐饮”，模型输出更具体的“连锁零售”“餐饮连锁”。报告保留严格匹配结果并列出差异，不直接改写标准答案追求 100%。

成本不硬编码，因为供应商价格可能变化。若要估算人民币成本，可在本地 `.env` 按实际计费单价设置：

```dotenv
MODEL_INPUT_PRICE_PER_MILLION_CNY=你的输入单价
MODEL_OUTPUT_PRICE_PER_MILLION_CNY=你的输出单价
```

## 规则版 CSV 基线

项目保留无需模型的规则基线：

```powershell
$env:PYTHONPATH = "src"
python -m ai_automation examples/sample_leads.csv examples/sample_output.csv
```

输入必须是包含以下列的 CSV：

```csv
company,industry,budget_cny,requirement
星河智能,智能硬件,150000,希望本周完成方案评估，请尽快联系
```

输出会增加：

```text
priority,human_review,reasons
```

详细规则可查看 [src/ai_automation/lead_router.py](src/ai_automation/lead_router.py)。

## 项目结构

```text
.
├── docs/PRODUCT.md                    产品定位、范围、指标和风险
├── eval/
│   ├── leads_v1.csv                   30 条带标准答案的合成评测集
│   └── results/v1/                    真实 DeepSeek 评测结果与报告
├── examples/                          CSV 示例
├── src/ai_automation/
│   ├── ai_assessment.py               结果模型、JSON 解析、规则护栏
│   ├── config.py                      本地 .env 读取
│   ├── csv_processor.py               CSV 读取、校验和写出
│   ├── deepseek_client.py             DeepSeek API 请求与错误处理
│   ├── evaluation.py                  数据集加载、评测执行、指标与报告
│   ├── lead_router.py                 规则版分流与常量
│   ├── web.py                         标准库网页服务器和 JSON 接口
│   └── static/
│       ├── index.html                 页面结构
│       ├── styles.css                 页面样式
│       └── app.js                     表单、请求与结果渲染
├── tests/                             49 个自动化测试
├── .env.example                       环境变量模板
├── .github/workflows/test.yml         GitHub Actions
└── pyproject.toml                     Python 项目配置
```

## 网页接口

```text
GET  /api/health
```

返回模型是否已配置，不返回 API Key。

```text
POST /api/assess
Content-Type: application/json

{
  "inquiry": "客户原始咨询文本"
}
```

成功返回：

```json
{
  "ok": true,
  "assessment": {
    "company": "星河智能",
    "industry": "智能硬件",
    "budget_cny": 150000,
    "requirement": "评估客户线索自动化方案",
    "priority": "high",
    "human_review": false,
    "reasons": ["high_value_budget", "urgent_requirement"],
    "missing_info": [],
    "summary": "预算充足且时间紧急，建议优先跟进。",
    "recommended_action": "今天内联系客户并确认决策人。",
    "suggested_reply": "您好，我们可以先安排一次需求沟通。",
    "confidence": 0.91
  }
}
```

`confidence` 是模型自评，不等同于真实准确率；需要独立评测或校准。

## 当前限制

- 评测集只有 30 条合成样本，不代表真实客户分布；需要脱敏真实样本和人工复核。
- 当前自动指标覆盖结构化字段与规则结果；需求摘要、建议动作和回复草稿仍需人工评分。
- 行业严格匹配存在两条粒度差异；需要进一步统一标注规范和可接受同义词表。
- `confidence` 尚无校准，不能当作事实准确率。
- 暂无 RAG、工具调用、多轮对话、历史记录和用户反馈。
- 暂无公开在线 Demo，只在本地 `127.0.0.1` 运行。
- 模型可能遗漏信息或生成过度承诺，回复必须人工确认。
- 不应把真实客户敏感信息发送给未经组织批准的第三方 API。

## 下一步路线

- [x] 用真实 DeepSeek API 运行示例并记录失败案例。
- [x] 建立 30 条评测集，计算字段准确率、响应时间和 Token 用量。
- [ ] 统一行业标注粒度，补充需求摘要与回复质量的人工评分表。
- [ ] 按实际 Token 单价换算单条人民币成本，并加入重试和限流实验。
- [ ] 加入 RAG 产品资料检索，并在结果中显示来源。
- [ ] 增加用户反馈按钮，记录哪类建议最常被修改。
- [ ] 通过真实试用验证后再接入 CSV 批量处理或飞书。
- [ ] 部署公开 Demo，补充截图或短演示视频。

## 贡献

欢迎提交 Issue 或 Pull Request。开始前请先运行现有测试，并让每个 PR 只解决一个明确问题。不要提交 `.env`、真实 API Key 或客户敏感信息。
