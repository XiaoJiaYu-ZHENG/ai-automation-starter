# LeadFlow AI

把一条非结构化的客户咨询，变成可解释、可审核的销售判断与跟进建议。

本项目是一个面向 AI 产品经理作品集的垂直应用：DeepSeek 负责信息抽取、摘要和回复草稿；本地规则负责优先级、人工审核和一致性保证。

> 当前是可本地运行的 MVP，尚未接入飞书、RAG 或真实客户评测。产品决策与指标定义见 [docs/PRODUCT.md](docs/PRODUCT.md)。

## 当前能力

- 在本地网页输入一段客户原始咨询。
- 调用 DeepSeek API，要求模型返回结构化 JSON。
- 提取公司、行业、人民币预算和需求；未知字段保持为空。
- 由可解释规则计算优先级：
  - 预算达到 100,000 元为 `high_value_budget`。
  - 需求包含“紧急、本周、尽快、立即、下周”为 `urgent_requirement`。
- 公司、行业或预算缺失、预算为 0 时标记人工审核。
- 生成判断摘要、建议下一步动作和可编辑的回复草稿。
- 对模型返回进行字段、类型和取值校验，失败时给出明确错误。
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

当前共 41 个测试，覆盖：

- `.env` 读取与已有环境变量优先级。
- 模型 JSON 解析与字段校验。
- 高价值、紧急、缺失信息等规则护栏。
- DeepSeek 请求构造、错误处理与 Key 不泄露。
- 本地网页、健康检查和 `/api/assess` 接口。
- 原有 CSV 读写、规则分流与命令行入口。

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
├── examples/                          CSV 示例
├── src/ai_automation/
│   ├── ai_assessment.py               结果模型、JSON 解析、规则护栏
│   ├── config.py                      本地 .env 读取
│   ├── csv_processor.py               CSV 读取、校验和写出
│   ├── deepseek_client.py             DeepSeek API 请求与错误处理
│   ├── lead_router.py                 规则版分流与常量
│   ├── web.py                         标准库网页服务器和 JSON 接口
│   └── static/
│       ├── index.html                 页面结构
│       ├── styles.css                 页面样式
│       └── app.js                     表单、请求与结果渲染
├── tests/                             41 个自动化测试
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

`confidence` 是模型自评，不等同于真实准确率；需要后续评测集验证。

## 当前限制

- 还没有用真实 DeepSeek Key 跑评测集；仓库测试使用模拟响应。
- `confidence` 尚无校准，不能当作事实准确率。
- 暂无 RAG、工具调用、多轮对话、历史记录和用户反馈。
- 暂无公开在线 Demo，只在本地 `127.0.0.1` 运行。
- 模型可能遗漏信息或生成过度承诺，回复必须人工确认。
- 不应把真实客户敏感信息发送给未经组织批准的第三方 API。

## 下一步路线

- [ ] 用真实 DeepSeek API 运行示例并记录失败案例。
- [ ] 建立 30 条评测集，计算字段准确率、响应时间和单条成本。
- [ ] 加入 RAG 产品资料检索，并在结果中显示来源。
- [ ] 增加用户反馈按钮，记录哪类建议最常被修改。
- [ ] 通过真实试用验证后再接入 CSV 批量处理或飞书。
- [ ] 部署公开 Demo，补充截图或短演示视频。

## 贡献

欢迎提交 Issue 或 Pull Request。开始前请先运行现有测试，并让每个 PR 只解决一个明确问题。不要提交 `.env`、真实 API Key 或客户敏感信息。
