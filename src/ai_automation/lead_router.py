"""Deterministic baseline for routing incoming sales leads."""

from dataclasses import dataclass
from typing import Literal

HIGH_VALUE_BUDGET_CNY = 100_000
URGENT_KEYWORDS = ("紧急", "本周", "尽快", "立即", "下周")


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
    if any(keyword in lead.requirement for keyword in URGENT_KEYWORDS):
        reasons.append("urgent_requirement")

    priority: Literal["high", "normal"] = "high" if reasons else "normal"
    human_review = not lead.industry.strip() or lead.budget_cny == 0

    return RoutingResult(
        priority=priority,
        human_review=human_review,
        reasons=tuple(reasons),
    )
