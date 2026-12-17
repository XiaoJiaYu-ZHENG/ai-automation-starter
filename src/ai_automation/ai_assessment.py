"""Domain model, guardrails, and validation for AI-assisted lead assessment."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any, Literal

from .lead_router import HIGH_VALUE_BUDGET_CNY, has_urgent_intent

Priority = Literal["high", "normal"]


class AIResponseError(ValueError):
    """Raised when the model response is not valid or does not match the schema."""


@dataclass(frozen=True)
class LeadAssessment:
    """Validated, explainable assessment of one raw customer inquiry."""

    company: str | None
    industry: str | None
    budget_cny: int | None
    requirement: str
    priority: Priority
    human_review: bool
    reasons: tuple[str, ...]
    missing_info: tuple[str, ...]
    summary: str
    recommended_action: str
    suggested_reply: str
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable representation for the web API."""

        return asdict(self)


def parse_model_json(content: str) -> dict[str, Any]:
    """Parse a JSON object returned by the model, including fenced JSON."""

    if not isinstance(content, str) or not content.strip():
        raise AIResponseError("模型返回了空内容")

    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as error:
        raise AIResponseError("模型返回内容不是合法 JSON") from error

    if not isinstance(parsed, dict):
        raise AIResponseError("模型返回的 JSON 顶层必须是对象")
    return parsed


def build_assessment(data: dict[str, Any], inquiry: str) -> LeadAssessment:
    """Validate model-extracted fields and apply deterministic routing rules."""

    if not isinstance(inquiry, str) or not inquiry.strip():
        raise ValueError("inquiry must not be empty")
    if not isinstance(data, dict):
        raise AIResponseError("模型返回的数据必须是对象")

    company = _optional_text(data, "company")
    industry = _optional_text(data, "industry")
    budget_cny = _optional_budget(data, "budget_cny")
    requirement = _required_text(data, "requirement")
    summary = _required_text(data, "summary")
    recommended_action = _required_text(data, "recommended_action")
    suggested_reply = _required_text(data, "suggested_reply")
    confidence = _confidence(data, "confidence")

    missing_info: list[str] = []
    if company is None:
        missing_info.append("company")
    if industry is None:
        missing_info.append("industry")
    if budget_cny is None or budget_cny == 0:
        missing_info.append("budget_cny")

    reasons: list[str] = []
    if budget_cny is not None and budget_cny >= HIGH_VALUE_BUDGET_CNY:
        reasons.append("high_value_budget")

    # Routing is grounded only in the customer's original text. Model-generated
    # requirement summaries must not be able to promote or demote a lead.
    if has_urgent_intent(inquiry):
        reasons.append("urgent_requirement")

    priority: Priority = "high" if reasons else "normal"
    human_review = bool(missing_info)

    return LeadAssessment(
        company=company,
        industry=industry,
        budget_cny=budget_cny,
        requirement=requirement,
        priority=priority,
        human_review=human_review,
        reasons=tuple(reasons),
        missing_info=tuple(missing_info),
        summary=summary,
        recommended_action=recommended_action,
        suggested_reply=suggested_reply,
        confidence=confidence,
    )


def _optional_text(data: dict[str, Any], field: str) -> str | None:
    value = data.get(field)
    if value is None:
        return None
    if not isinstance(value, str):
        raise AIResponseError(f"字段 {field} 必须是字符串或 null")
    cleaned = value.strip()
    return cleaned or None


def _required_text(data: dict[str, Any], field: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise AIResponseError(f"字段 {field} 必须是非空字符串")
    return value.strip()


def _optional_budget(data: dict[str, Any], field: str) -> int | None:
    value = data.get(field)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise AIResponseError(f"字段 {field} 必须是非负整数或 null")
    if value < 0:
        raise AIResponseError(f"字段 {field} 不能为负数")
    return value


def _confidence(data: dict[str, Any], field: str) -> float:
    value = data.get(field)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AIResponseError(f"字段 {field} 必须是 0 到 1 之间的数字")
    number = float(value)
    if not 0 <= number <= 1:
        raise AIResponseError(f"字段 {field} 必须在 0 到 1 之间")
    return number
