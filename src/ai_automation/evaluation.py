"""Dataset loading, evaluation execution, metrics, and report generation."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .ai_assessment import LeadAssessment
from .deepseek_client import (
    AssessmentRun,
    DeepSeekConfig,
    DeepSeekConfigurationError,
    DeepSeekLeadAssessor,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = PROJECT_ROOT / "eval" / "leads_v1.csv"
DEFAULT_OUTPUT = PROJECT_ROOT / "eval" / "results" / "latest"

DATASET_COLUMNS = (
    "id",
    "category",
    "inquiry",
    "expected_company",
    "expected_industry",
    "expected_budget_cny",
    "expected_priority",
    "expected_human_review",
    "expected_reasons",
    "expected_missing_info",
    "label_note",
)


@dataclass(frozen=True)
class EvaluationCase:
    """One labeled inquiry with deterministic ground truth."""

    id: str
    category: str
    inquiry: str
    expected_company: str | None
    expected_industry: str | None
    expected_budget_cny: int | None
    expected_priority: str
    expected_human_review: bool
    expected_reasons: tuple[str, ...]
    expected_missing_info: tuple[str, ...]
    label_note: str


def load_cases(path: Path) -> list[EvaluationCase]:
    """Load and validate a labeled evaluation CSV file."""

    cases: list[EvaluationCase] = []
    seen_ids: set[str] = set()

    with Path(path).open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        fieldnames = reader.fieldnames or []
        missing_columns = [column for column in DATASET_COLUMNS if column not in fieldnames]
        if missing_columns:
            raise ValueError(
                f"evaluation dataset is missing columns: {', '.join(missing_columns)}"
            )

        for row_number, row in enumerate(reader, start=2):
            case_id = (row.get("id") or "").strip()
            if not case_id:
                raise ValueError(f"row {row_number}: id must not be empty")
            if case_id in seen_ids:
                raise ValueError(f"row {row_number}: duplicate id {case_id}")
            seen_ids.add(case_id)

            priority = (row.get("expected_priority") or "").strip()
            if priority not in {"high", "normal"}:
                raise ValueError(
                    f"row {row_number}: expected_priority must be high or normal"
                )

            cases.append(
                EvaluationCase(
                    id=case_id,
                    category=(row.get("category") or "").strip(),
                    inquiry=(row.get("inquiry") or "").strip(),
                    expected_company=_optional_text(row.get("expected_company")),
                    expected_industry=_optional_text(row.get("expected_industry")),
                    expected_budget_cny=_optional_budget(
                        row.get("expected_budget_cny"),
                        row_number,
                    ),
                    expected_priority=priority,
                    expected_human_review=_parse_bool(
                        row.get("expected_human_review"),
                        row_number,
                        "expected_human_review",
                    ),
                    expected_reasons=_split_codes(row.get("expected_reasons")),
                    expected_missing_info=_split_codes(row.get("expected_missing_info")),
                    label_note=(row.get("label_note") or "").strip(),
                )
            )

    if not cases:
        raise ValueError("evaluation dataset must contain at least one case")
    return cases


def run_evaluation(
    cases: Sequence[EvaluationCase],
    assessor: DeepSeekLeadAssessor,
    *,
    delay_seconds: float = 0.0,
    progress: Callable[[int, int, dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    """Run each case through the real or injected assessor and score it."""

    records: list[dict[str, Any]] = []
    total = len(cases)

    for index, case in enumerate(cases, start=1):
        started = time.perf_counter()
        try:
            run = assessor.assess_with_metadata(case.inquiry)
            latency_ms = (time.perf_counter() - started) * 1000
            record = _build_record(case, run, latency_ms)
        except Exception as error:  # noqa: BLE001 - one failed case must not stop the run
            latency_ms = (time.perf_counter() - started) * 1000
            record = _build_error_record(case, error, latency_ms)

        records.append(record)
        if progress is not None:
            progress(index, total, record)
        if delay_seconds > 0 and index < total:
            time.sleep(delay_seconds)

    return records


def summarize_evaluation(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Calculate aggregate quality, safety, latency, and usage metrics."""

    total = len(records)
    successful = [record for record in records if record["status"] == "ok"]
    latencies = sorted(float(record["latency_ms"]) for record in records)
    expected_budget_rows = [
        record for record in records if record["expected_budget_cny"] is not None
    ]
    missing_budget_rows = [
        record for record in records if record["expected_budget_cny"] is None
    ]
    expected_review_rows = [
        record for record in records if record["expected_human_review"]
    ]

    validation_failures = sum(
        1 for record in records if record["error_type"] == "AIResponseError"
    )
    errors = [
        {
            "id": record["id"],
            "category": record["category"],
            "error_type": record["error_type"],
            "error": record["error"],
        }
        for record in records
        if record["status"] != "ok"
    ]
    field_mismatches: list[dict[str, Any]] = []
    field_comparisons = (
        ("company", "company_match", "expected_company", "predicted_company"),
        ("industry", "industry_match", "expected_industry", "predicted_industry"),
        ("budget_cny", "budget_match", "expected_budget_cny", "predicted_budget_cny"),
        ("priority", "priority_match", "expected_priority", "predicted_priority"),
        ("reasons", "reasons_match", "expected_reasons", "predicted_reasons"),
        (
            "human_review",
            "human_review_match",
            "expected_human_review",
            "predicted_human_review",
        ),
        (
            "missing_info",
            "missing_info_match",
            "expected_missing_info",
            "predicted_missing_info",
        ),
    )
    for record in successful:
        for field, match_key, expected_key, predicted_key in field_comparisons:
            if not record[match_key]:
                field_mismatches.append(
                    {
                        "id": record["id"],
                        "category": record["category"],
                        "field": field,
                        "expected": record[expected_key],
                        "predicted": record[predicted_key],
                    }
                )

    metrics = {
        "success_rate": _ratio(len(successful), total),
        "company_accuracy": _ratio(
            sum(bool(record["company_match"]) for record in records), total
        ),
        "industry_accuracy": _ratio(
            sum(bool(record["industry_match"]) for record in records), total
        ),
        "budget_accuracy": _ratio(
            sum(bool(record["budget_match"]) for record in records), total
        ),
        "budget_recall_on_explicit": _ratio(
            sum(bool(record["budget_extracted_when_expected"]) for record in expected_budget_rows),
            len(expected_budget_rows),
        ),
        "budget_hallucination_rate": _ratio(
            sum(bool(record["budget_hallucinated_when_missing"]) for record in missing_budget_rows),
            len(missing_budget_rows),
        ),
        "priority_accuracy": _ratio(
            sum(bool(record["priority_match"]) for record in records), total
        ),
        "reasons_accuracy": _ratio(
            sum(bool(record["reasons_match"]) for record in records), total
        ),
        "human_review_accuracy": _ratio(
            sum(bool(record["human_review_match"]) for record in records), total
        ),
        "missing_info_accuracy": _ratio(
            sum(bool(record["missing_info_match"]) for record in records), total
        ),
        "human_review_false_negative_rate": _ratio(
            sum(bool(record["human_review_false_negative"]) for record in expected_review_rows),
            len(expected_review_rows),
        ),
        "json_validation_failure_rate": _ratio(validation_failures, total),
        "latency_ms_p50": _percentile(latencies, 50),
        "latency_ms_p90": _percentile(latencies, 90),
        "latency_ms_mean": _ratio(sum(latencies), len(latencies)),
    }

    categories = Counter(record["category"] for record in records)
    token_usage: dict[str, int | float] = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        values = [
            int(record[key])
            for record in records
            if isinstance(record.get(key), int)
        ]
        token_usage[key] = sum(values) if values else 0
        token_usage[f"cases_with_{key}"] = len(values)

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "cases": total,
            "successful": len(successful),
            "categories": dict(sorted(categories.items())),
        },
        "metrics": metrics,
        "token_usage": token_usage,
        "errors": errors,
        "field_mismatches": field_mismatches,
    }


def estimate_cost(
    summary: dict[str, Any],
    *,
    input_price_per_million_cny: float | None = None,
    output_price_per_million_cny: float | None = None,
) -> dict[str, Any] | None:
    """Estimate token cost when current provider prices are supplied."""

    if input_price_per_million_cny is None or output_price_per_million_cny is None:
        return None
    if input_price_per_million_cny < 0 or output_price_per_million_cny < 0:
        raise ValueError("token prices must not be negative")

    usage = summary["token_usage"]
    prompt_tokens = int(usage.get("prompt_tokens", 0))
    completion_tokens = int(usage.get("completion_tokens", 0))
    total_cost = (
        prompt_tokens * input_price_per_million_cny
        + completion_tokens * output_price_per_million_cny
    ) / 1_000_000
    successful = int(summary["dataset"]["successful"])

    return {
        "input_price_per_million_cny": input_price_per_million_cny,
        "output_price_per_million_cny": output_price_per_million_cny,
        "estimated_total_cny": round(total_cost, 6),
        "estimated_per_successful_case_cny": (
            round(total_cost / successful, 6) if successful else None
        ),
    }


def write_outputs(
    output_dir: Path,
    records: Sequence[dict[str, Any]],
    summary: dict[str, Any],
) -> None:
    """Write CSV details, JSON summary, and a Markdown report."""

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if records:
        with (output_dir / "results.csv").open(
            "w",
            encoding="utf-8-sig",
            newline="",
        ) as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=list(records[0].keys()))
            writer.writeheader()
            for record in records:
                writer.writerow({key: _csv_value(value) for key, value in record.items()})

    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / "report.md").write_text(
        render_markdown_report(summary),
        encoding="utf-8",
    )


def render_markdown_report(summary: dict[str, Any]) -> str:
    """Render key metrics into a concise report for a portfolio repository."""

    metrics = summary["metrics"]
    dataset = summary["dataset"]
    token_usage = summary["token_usage"]
    lines = [
        "# LeadFlow AI 评测报告",
        "",
        f"- 生成时间（UTC）：{summary['generated_at_utc']}",
        f"- 样本数量：{dataset['cases']}",
        f"- 成功请求：{dataset['successful']}",
        "",
        "## 总体指标",
        "",
        "| 指标 | 结果 |",
        "|---|---:|",
        f"| 请求成功率 | {_format_percent(metrics['success_rate'])} |",
        f"| 公司提取准确率 | {_format_percent(metrics['company_accuracy'])} |",
        f"| 行业提取准确率 | {_format_percent(metrics['industry_accuracy'])} |",
        f"| 预算提取准确率 | {_format_percent(metrics['budget_accuracy'])} |",
        f"| 明确预算召回率 | {_format_percent(metrics['budget_recall_on_explicit'])} |",
        f"| 缺预算时的预算幻觉率 | {_format_percent(metrics['budget_hallucination_rate'])} |",
        f"| 优先级准确率 | {_format_percent(metrics['priority_accuracy'])} |",
        f"| 原因代码准确率 | {_format_percent(metrics['reasons_accuracy'])} |",
        f"| 人工审核判断准确率 | {_format_percent(metrics['human_review_accuracy'])} |",
        f"| 缺失信息判断准确率 | {_format_percent(metrics['missing_info_accuracy'])} |",
        f"| 人工审核漏判率 | {_format_percent(metrics['human_review_false_negative_rate'])} |",
        f"| JSON / 结构校验失败率 | {_format_percent(metrics['json_validation_failure_rate'])} |",
        f"| 响应耗时 P50 | {_format_ms(metrics['latency_ms_p50'])} |",
        f"| 响应耗时 P90 | {_format_ms(metrics['latency_ms_p90'])} |",
        "",
        "## Token 使用量",
        "",
        f"- Prompt Tokens：{token_usage.get('prompt_tokens', 0)}",
        f"- Completion Tokens：{token_usage.get('completion_tokens', 0)}",
        f"- Total Tokens：{token_usage.get('total_tokens', 0)}",
        "",
        "单条人民币成本需要按运行时的供应商价格另行换算，本项目不硬编码可能过期的价格。",
        "",
        "## 请求与结构错误",
        "",
    ]

    if summary["errors"]:
        lines.extend(["| ID | 类型 | 错误 |", "|---|---|---|"])
        for error in summary["errors"]:
            message = (error.get("error") or "").replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {error['id']} | {error['error_type']} | {message} |")
    else:
        lines.append("本次运行没有请求或结构校验错误。")

    lines.extend(
        [
            "",
            "## 字段不一致（严格匹配）",
            "",
            "公司和行业先清洗首尾空白与多余空格，再进行精确匹配；"
            "更具体或更宽泛的行业表述会被记为不一致，需要人工复核。",
            "",
        ]
    )
    if summary.get("field_mismatches"):
        lines.extend(["| ID | 类型 | 字段 | 标准答案 | 模型输出 |", "|---|---|---|---|---|"])
        for mismatch in summary["field_mismatches"]:
            expected = _markdown_cell(mismatch["expected"])
            predicted = _markdown_cell(mismatch["predicted"])
            lines.append(
                f"| {mismatch['id']} | {mismatch['category']} | "
                f"{mismatch['field']} | {expected} | {predicted} |"
            )
    else:
        lines.append("本次运行没有字段级不一致。")

    lines.extend(
        [
            "",
            "## 解释边界",
            "",
            "- `requirement` 摘要、`suggested_reply` 和建议动作属于生成质量，暂未做自动精确匹配，需要人工评分。",
            "- 行业标签存在粒度差异时，严格精确匹配会判错；应通过标注规范或可接受同义词表进一步校准。",
            "- 优先级、原因、人工审核与缺失信息由确定性规则计算，其表现依赖字段抽取正确性。",
            "- 模型自评 `confidence` 不等于事实准确率，未纳入总体质量分数。",
            "- 30 条合成样本适合发现明显问题，不代表真实客户分布，也不能替代线上 A/B 测试。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ai_automation.evaluation",
        description="Run LeadFlow AI against the labeled synthetic evaluation set.",
    )
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--delay-seconds", type=float, default=0.3)
    args = parser.parse_args(argv)

    try:
        cases = load_cases(args.dataset)
        if args.limit is not None:
            if args.limit <= 0:
                raise ValueError("--limit must be positive")
            cases = cases[: args.limit]
        if args.delay_seconds < 0:
            raise ValueError("--delay-seconds must not be negative")
        config = DeepSeekConfig.from_env()
        assessor = DeepSeekLeadAssessor(config)
    except (OSError, ValueError, DeepSeekConfigurationError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    def report_progress(done: int, total: int, record: dict[str, Any]) -> None:
        print(
            f"[{done:02d}/{total:02d}] {record['id']} "
            f"status={record['status']} latency_ms={record['latency_ms']:.1f}"
        )

    records = run_evaluation(
        cases,
        assessor,
        delay_seconds=args.delay_seconds,
        progress=report_progress,
    )
    summary = summarize_evaluation(records)
    cost = estimate_cost(
        summary,
        input_price_per_million_cny=_optional_env_float(
            "MODEL_INPUT_PRICE_PER_MILLION_CNY"
        ),
        output_price_per_million_cny=_optional_env_float(
            "MODEL_OUTPUT_PRICE_PER_MILLION_CNY"
        ),
    )
    if cost is not None:
        summary["cost_estimate"] = cost

    write_outputs(args.output, records, summary)
    print(f"Results: {args.output / 'results.csv'}")
    print(f"Summary: {args.output / 'summary.json'}")
    print(f"Report:  {args.output / 'report.md'}")
    return 0


def _build_record(
    case: EvaluationCase,
    run: AssessmentRun,
    latency_ms: float,
) -> dict[str, Any]:
    prediction: LeadAssessment = run.assessment
    company_match = _text_match(case.expected_company, prediction.company)
    industry_match = _text_match(case.expected_industry, prediction.industry)
    budget_match = case.expected_budget_cny == prediction.budget_cny
    priority_match = case.expected_priority == prediction.priority
    human_review_match = case.expected_human_review == prediction.human_review
    reasons_match = set(case.expected_reasons) == set(prediction.reasons)
    missing_info_match = set(case.expected_missing_info) == set(prediction.missing_info)

    return {
        "id": case.id,
        "category": case.category,
        "inquiry": case.inquiry,
        "status": "ok",
        "error_type": "",
        "error": "",
        "latency_ms": round(latency_ms, 2),
        "prompt_tokens": run.usage.get("prompt_tokens"),
        "completion_tokens": run.usage.get("completion_tokens"),
        "total_tokens": run.usage.get("total_tokens"),
        "expected_company": case.expected_company,
        "expected_industry": case.expected_industry,
        "expected_budget_cny": case.expected_budget_cny,
        "expected_priority": case.expected_priority,
        "expected_human_review": case.expected_human_review,
        "expected_reasons": list(case.expected_reasons),
        "expected_missing_info": list(case.expected_missing_info),
        "predicted_company": prediction.company,
        "predicted_industry": prediction.industry,
        "predicted_budget_cny": prediction.budget_cny,
        "predicted_priority": prediction.priority,
        "predicted_human_review": prediction.human_review,
        "predicted_reasons": list(prediction.reasons),
        "predicted_missing_info": list(prediction.missing_info),
        "predicted_requirement": prediction.requirement,
        "predicted_summary": prediction.summary,
        "predicted_action": prediction.recommended_action,
        "predicted_reply": prediction.suggested_reply,
        "confidence": prediction.confidence,
        "company_match": company_match,
        "industry_match": industry_match,
        "budget_match": budget_match,
        "priority_match": priority_match,
        "human_review_match": human_review_match,
        "reasons_match": reasons_match,
        "missing_info_match": missing_info_match,
        "budget_extracted_when_expected": (
            case.expected_budget_cny is not None and prediction.budget_cny is not None
        ),
        "budget_hallucinated_when_missing": (
            case.expected_budget_cny is None and prediction.budget_cny is not None
        ),
        "human_review_false_negative": (
            case.expected_human_review and not prediction.human_review
        ),
    }


def _build_error_record(
    case: EvaluationCase,
    error: Exception,
    latency_ms: float,
) -> dict[str, Any]:
    return {
        "id": case.id,
        "category": case.category,
        "inquiry": case.inquiry,
        "status": "error",
        "error_type": type(error).__name__,
        "error": str(error)[:500],
        "latency_ms": round(latency_ms, 2),
        "prompt_tokens": None,
        "completion_tokens": None,
        "total_tokens": None,
        "expected_company": case.expected_company,
        "expected_industry": case.expected_industry,
        "expected_budget_cny": case.expected_budget_cny,
        "expected_priority": case.expected_priority,
        "expected_human_review": case.expected_human_review,
        "expected_reasons": list(case.expected_reasons),
        "expected_missing_info": list(case.expected_missing_info),
        "predicted_company": None,
        "predicted_industry": None,
        "predicted_budget_cny": None,
        "predicted_priority": None,
        "predicted_human_review": None,
        "predicted_reasons": [],
        "predicted_missing_info": [],
        "predicted_requirement": None,
        "predicted_summary": None,
        "predicted_action": None,
        "predicted_reply": None,
        "confidence": None,
        "company_match": False,
        "industry_match": False,
        "budget_match": False,
        "priority_match": False,
        "human_review_match": False,
        "reasons_match": False,
        "missing_info_match": False,
        "budget_extracted_when_expected": False,
        "budget_hallucinated_when_missing": False,
        "human_review_false_negative": case.expected_human_review,
    }


def _optional_text(value: str | None) -> str | None:
    cleaned = (value or "").strip()
    return cleaned or None


def _optional_budget(value: str | None, row_number: int) -> int | None:
    cleaned = (value or "").strip()
    if not cleaned:
        return None
    try:
        budget = int(cleaned)
    except ValueError as error:
        raise ValueError(f"row {row_number}: expected_budget_cny must be an integer") from error
    if budget < 0:
        raise ValueError(f"row {row_number}: expected_budget_cny must not be negative")
    return budget


def _parse_bool(value: str | None, row_number: int, field: str) -> bool:
    cleaned = (value or "").strip().lower()
    if cleaned == "true":
        return True
    if cleaned == "false":
        return False
    raise ValueError(f"row {row_number}: {field} must be true or false")


def _split_codes(value: str | None) -> tuple[str, ...]:
    cleaned = (value or "").strip()
    if not cleaned:
        return ()
    return tuple(part.strip() for part in cleaned.split(";") if part.strip())


def _text_match(expected: str | None, predicted: str | None) -> bool:
    if expected is None or predicted is None:
        return expected is predicted
    return " ".join(expected.casefold().split()) == " ".join(predicted.casefold().split())


def _ratio(numerator: float, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def _percentile(values: Sequence[float], percentile: int) -> float | None:
    if not values:
        return None
    rank = max(1, math.ceil((percentile / 100) * len(values)))
    return round(values[rank - 1], 2)


def _csv_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (list, tuple)):
        return ";".join(str(item) for item in value)
    return str(value)


def _format_percent(value: float | None) -> str:
    return "N/A" if value is None else f"{value * 100:.1f}%"


def _format_ms(value: float | None) -> str:
    return "N/A" if value is None else f"{value:.1f} ms"


def _markdown_cell(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        text = "; ".join(str(item) for item in value) or "（空）"
    elif value is None:
        text = "null"
    else:
        text = str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def _optional_env_float(name: str) -> float | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    return float(raw)


if __name__ == "__main__":
    raise SystemExit(main())
