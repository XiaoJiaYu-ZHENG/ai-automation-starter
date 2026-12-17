"""Minimal DeepSeek chat-completions client using only the standard library."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .ai_assessment import (
    AIResponseError,
    LeadAssessment,
    build_assessment,
    parse_model_json,
)
from .config import load_dotenv

SYSTEM_PROMPT = """\
你是一名严谨的 B2B 销售线索分析助手。
从客户原始咨询中提取信息，并生成供销售或运营参考的摘要、动作建议和回复草稿。

只输出一个合法 JSON 对象，不要输出 Markdown、解释或额外文字。
JSON 必须包含以下字段：
{
  "company": "公司名称或 null",
  "industry": "客户所在行业或 null",
  "budget_cny": 0,
  "requirement": "用一句话概括客户需求",
  "summary": "不超过 60 字的中文判断摘要",
  "recommended_action": "给销售或运营的一项具体下一步动作",
  "suggested_reply": "不超过 120 字、礼貌专业的中文回复草稿",
  "confidence": 0.0
}

规则：
1. 无法从原文确认的信息必须输出 null，不要猜测或编造。
2. budget_cny 只有在原文明确人民币预算或可确定金额时才输出非负整数，否则为 null。
3. confidence 是 0 到 1 的数字，表示你对信息提取完整度和准确度的自评。
4. suggested_reply 不得承诺未经确认的价格、交付日期或合同条款。
5. 不输出优先级、人工审核标记或原因，这些字段由业务规则程序决定。
"""


class DeepSeekError(RuntimeError):
    """Raised when the DeepSeek API call fails."""


class DeepSeekConfigurationError(DeepSeekError):
    """Raised when required local configuration is missing."""


@dataclass(frozen=True)
class DeepSeekConfig:
    api_key: str
    base_url: str = "https://api.deepseek.com"
    model: str = "deepseek-chat"
    timeout_seconds: float = 45.0

    @classmethod
    def from_env(cls, *, required: bool = True) -> DeepSeekConfig:
        load_dotenv()
        api_key = os.getenv("MODEL_API_KEY", "").strip()
        base_url = os.getenv("MODEL_BASE_URL", "https://api.deepseek.com").strip()
        model = os.getenv("MODEL_NAME", "deepseek-chat").strip()

        if required and not api_key:
            raise DeepSeekConfigurationError(
                "未配置 MODEL_API_KEY，请先在项目根目录的 .env 中填写 DeepSeek API Key"
            )

        return cls(
            api_key=api_key,
            base_url=(base_url or "https://api.deepseek.com").rstrip("/"),
            model=model or "deepseek-chat",
        )

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    @property
    def chat_completions_url(self) -> str:
        return f"{self.base_url}/chat/completions"


@dataclass(frozen=True)
class AssessmentRun:
    """Validated assessment plus token usage reported by the model provider."""

    assessment: LeadAssessment
    usage: dict[str, int]


class DeepSeekLeadAssessor:
    """Extract lead fields with DeepSeek, then apply local guardrails."""

    def __init__(
        self,
        config: DeepSeekConfig,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self.config = config
        self._opener = opener or urllib.request.urlopen

    def assess(self, inquiry: str) -> LeadAssessment:
        """Return only the validated assessment for normal application use."""

        return self.assess_with_metadata(inquiry).assessment

    def assess_with_metadata(self, inquiry: str) -> AssessmentRun:
        """Run one assessment and retain token usage for evaluation."""

        cleaned_inquiry = inquiry.strip()
        if not cleaned_inquiry:
            raise ValueError("客户咨询内容不能为空")
        if len(cleaned_inquiry) > 4000:
            raise ValueError("客户咨询内容不能超过 4000 个字符")

        payload = {
            "model": self.config.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"客户原始咨询：\n{cleaned_inquiry}",
                },
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.2,
            "max_tokens": 800,
            "stream": False,
        }
        response = self._post(payload)
        content = _extract_message_content(response)
        model_data = parse_model_json(content)
        assessment = build_assessment(model_data, cleaned_inquiry)
        return AssessmentRun(
            assessment=assessment,
            usage=_extract_usage(response),
        )

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.config.configured:
            raise DeepSeekConfigurationError("缺少 DeepSeek API Key")

        request = urllib.request.Request(
            self.config.chat_completions_url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )

        try:
            with self._opener(
                request,
                timeout=self.config.timeout_seconds,
            ) as response:
                raw_body = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            detail = _read_error_detail(error)
            raise DeepSeekError(
                f"DeepSeek API 返回 HTTP {error.code}: {detail}"
            ) from error
        except urllib.error.URLError as error:
            raise DeepSeekError(f"无法连接 DeepSeek API: {error.reason}") from error
        except TimeoutError as error:
            raise DeepSeekError("DeepSeek API 请求超时") from error

        try:
            parsed = json.loads(raw_body)
        except json.JSONDecodeError as error:
            raise AIResponseError("DeepSeek API 返回的不是合法 JSON") from error
        if not isinstance(parsed, dict):
            raise AIResponseError("DeepSeek API 返回格式不正确")
        return parsed


def _extract_message_content(response: dict[str, Any]) -> str:
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices:
        raise AIResponseError("DeepSeek API 响应缺少 choices")
    first = choices[0]
    if not isinstance(first, dict):
        raise AIResponseError("DeepSeek API 的 choice 格式不正确")
    message = first.get("message")
    if not isinstance(message, dict):
        raise AIResponseError("DeepSeek API 响应缺少 message")
    content = message.get("content")
    if not isinstance(content, str):
        raise AIResponseError("DeepSeek API 响应缺少文本内容")
    return content


def _read_error_detail(error: urllib.error.HTTPError) -> str:
    try:
        body = error.read().decode("utf-8", errors="replace")
    except OSError:
        return "未知错误"

    try:
        parsed = json.loads(body)
    except json.JSONDecodeError:
        return body.strip()[:300] or "未知错误"

    if isinstance(parsed, dict):
        nested_error = parsed.get("error")
        if isinstance(nested_error, dict):
            message = nested_error.get("message")
            if isinstance(message, str) and message.strip():
                return message.strip()[:300]
        message = parsed.get("message")
        if isinstance(message, str) and message.strip():
            return message.strip()[:300]
    return "未知错误"


def _extract_usage(response: dict[str, Any]) -> dict[str, int]:
    usage = response.get("usage")
    if not isinstance(usage, dict):
        return {}

    result: dict[str, int] = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = usage.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            result[key] = value
    return result
