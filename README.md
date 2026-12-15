# AI 自动化工作流 Starter

这是一个面向个人作品集的 AI 自动化项目起点。第一阶段先实现一个可靠、可测试的“线索分流”基线；后续再接入大模型、RAG、飞书事件和 Agent 编排。

## 当前版本

- 规则化线索优先级判断，作为接入大模型前的基线。
- 最小单元测试，后续可直接扩展为 pytest 测试集。
- GitHub Actions 自动测试配置。

## 项目结构

```text
.
├── .env.example
├── .github/workflows/test.yml
├── .gitignore
├── README.md
├── pyproject.toml
├── src/ai_automation/
│   ├── __init__.py
│   └── lead_router.py
└── tests/
    └── test_lead_router.py
```

## 本地运行

当前版本只使用 Python 标准库，建议使用 Python 3.11 或更高版本。

PowerShell：

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

macOS 或 Linux：

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## 下一阶段路线

1. 将规则分流改造成可配置的 Prompt，并用测试样本比较新旧版本。
2. 接入模型 API，让模型返回结构化 JSON。
3. 增加知识库检索，并让结果附带文档来源。
4. 接入飞书事件和多维表格，自动创建任务或发送提醒。
5. 增加多 Agent 审核、异常重试、人工确认和评测指标。
6. 使用 Playwright 增加端到端测试，并在 GitHub Actions 中运行。

## 安全约定

- API Key 和 Token 只放在本地 `.env`，不要提交到 Git。
- 不将真实客户敏感信息写入测试数据和演示材料。
- 模型输出必须在程序中进行格式校验，不能直接信任。
