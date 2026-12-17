"""Deterministic baseline for routing incoming sales leads."""

import re
from dataclasses import dataclass
from typing import Literal

HIGH_VALUE_BUDGET_CNY = 100_000

_CLAUSE_SPLIT = re.compile(r"[，,。！？；;\n]|但是|不过|然而|但")
_NEGATED_URGENCY = re.compile(
    r"(?:暂时|目前|现在|暂不|并不|其实)?\s*"
    r"(?:不着急|不急(?:着|于)?|不紧急|不太急|不太紧急|不是很急|"
    r"不需要(?:立即|马上|尽快|尽早)?|无需(?:立即|马上|尽快|尽早)?|"
    r"不用(?:立即|马上|尽快|尽早)?|不必(?:立即|马上|尽快|尽早)?|"
    r"没必要(?:立即|马上|尽快|尽早)?|不要求(?:立即|马上|尽快|尽早)?|"
    r"没有那么急|没那么急|不算紧急)"
)
_DIRECT_URGENCY = re.compile(
    r"(?:紧急|比较急|很急|非常急|特别急|有点急|比较着急|很着急|着急|"
    r"急需|尽快|立即|马上|尽早|越快越好|刻不容缓|抓紧(?:时间)?|赶紧)"
)
_DEADLINE_URGENCY = re.compile(
    r"(?:今天|明天|本周|这周|下周|月底|本月底|本月内|年底前|年底|本季度内|两天内|三天内|24小时内)"
    r"(?:内|前|之前|之内)?"
    r"(?:就|计划|安排|准备|必须|务必|需要|希望|要求|请|能否|可以|能)?"
    r"(?:要)?"
    r"(?:完成|启动|上线|交付|提供|给出|联系|对接|确定|采购|部署|解决|提交|"
    r"发送|收到|拿到|看到|展示|演示|评估|准备好|落地|实施|开始|确认|报价|"
    r"出方案|有方案|有结果)"
)


@dataclass(frozen=True)
class Lead:
    """Normalized lead data passed into the workflow."""

    company: str
    industry: str
    budget_cny: int
    requirement: str


@dataclass(frozen=True)
class RoutingResult:
    """Decision produced by the lead router."""

    priority: Literal["high", "normal"]
    human_review: bool
    reasons: tuple[str, ...]


def has_urgent_intent(text: str) -> bool:
    """Return whether text expresses urgency or a concrete action deadline.

    A date by itself (for example, "下周开会") is not enough. Negated urgency
    and tentative future plans are ignored. Clauses are checked separately so
    a later positive deadline can still count after a phrase such as "不着急".
    """

    if not isinstance(text, str) or not text.strip():
        return False

    for clause in _CLAUSE_SPLIT.split(text):
        clause = clause.strip()
        if not clause or _NEGATED_URGENCY.search(clause):
            continue
        if _DIRECT_URGENCY.search(clause) or _DEADLINE_URGENCY.search(clause):
            return True
    return False


def route_lead(lead: Lead) -> RoutingResult:
    """Route a lead using simple, explainable rules.

    This baseline is intentionally deterministic. It gives later AI and RAG
    versions a reference point that can be evaluated against the same inputs.
    """

    if not lead.company.strip():
        raise ValueError("company must not be empty")
    if not lead.requirement.strip():
        raise ValueError("requirement must not be empty")
    if lead.budget_cny < 0:
        raise ValueError("budget_cny must not be negative")

    reasons: list[str] = []
    if lead.budget_cny >= HIGH_VALUE_BUDGET_CNY:
        reasons.append("high_value_budget")
    if has_urgent_intent(lead.requirement):
        reasons.append("urgent_requirement")

    priority: Literal["high", "normal"] = "high" if reasons else "normal"
    human_review = not lead.industry.strip() or lead.budget_cny == 0

    return RoutingResult(
        priority=priority,
        human_review=human_review,
        reasons=tuple(reasons),
    )
