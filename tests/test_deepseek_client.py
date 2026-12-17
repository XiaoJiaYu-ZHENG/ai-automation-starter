import io
import json
import unittest
import urllib.error
from typing import Any

from ai_automation.ai_assessment import AIResponseError
from ai_automation.deepseek_client import (
    DeepSeekConfig,
    DeepSeekConfigurationError,
    DeepSeekError,
    DeepSeekLeadAssessor,
)


class FakeHttpResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def __enter__(self) -> "FakeHttpResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


def api_response(model_payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "test-completion",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": json.dumps(model_payload, ensure_ascii=False),
                },
            }
        ],
    }


def valid_model_payload() -> dict[str, Any]:
    return {
        "company": "星河智能",
        "industry": "智能硬件",
        "budget_cny": 150_000,
        "requirement": "评估客户线索自动化方案",
        "summary": "预算充足且时间紧急，建议优先跟进。",
        "recommended_action": "今天内联系客户并确认决策人。",
        "suggested_reply": "您好，我们可以先安排一次需求沟通。",
        "confidence": 0.91,
    }


class DeepSeekLeadAssessorTests(unittest.TestCase):
    def test_posts_structured_request_and_applies_guardrails(self) -> None:
        captured: dict[str, Any] = {}

        def fake_opener(request: Any, timeout: float) -> FakeHttpResponse:
            captured["url"] = request.full_url
            captured["headers"] = dict(request.header_items())
            captured["payload"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeHttpResponse(api_response(valid_model_payload()))

        config = DeepSeekConfig(api_key="test-secret", timeout_seconds=12)
        assessor = DeepSeekLeadAssessor(config, opener=fake_opener)

        result = assessor.assess("星河智能预算 15 万，希望本周拿到方案。")

        self.assertEqual(result.priority, "high")
        self.assertEqual(
            result.reasons,
            ("high_value_budget", "urgent_requirement"),
        )
        self.assertEqual(
            captured["url"],
            "https://api.deepseek.com/chat/completions",
        )
        self.assertEqual(captured["headers"]["Authorization"], "Bearer test-secret")
        self.assertEqual(captured["payload"]["model"], "deepseek-chat")
        self.assertEqual(
            captured["payload"]["response_format"],
            {"type": "json_object"},
        )
        self.assertEqual(captured["timeout"], 12)

    def test_missing_api_key_fails_before_any_network_request(self) -> None:
        called = False

        def fake_opener(*args: object, **kwargs: object) -> FakeHttpResponse:
            nonlocal called
            called = True
            return FakeHttpResponse({})

        assessor = DeepSeekLeadAssessor(
            DeepSeekConfig(api_key=""),
            opener=fake_opener,
        )

        with self.assertRaises(DeepSeekConfigurationError):
            assessor.assess("测试咨询")
        self.assertFalse(called)

    def test_assess_with_metadata_retains_usage_counts(self) -> None:
        response = api_response(valid_model_payload())
        response["usage"] = {
            "prompt_tokens": 120,
            "completion_tokens": 80,
            "total_tokens": 200,
        }

        assessor = DeepSeekLeadAssessor(
            DeepSeekConfig(api_key="test-key"),
            opener=lambda request, timeout: FakeHttpResponse(response),
        )

        run = assessor.assess_with_metadata("预算 15 万，希望本周拿到方案。")

        self.assertEqual(run.assessment.priority, "high")
        self.assertEqual(
            run.usage,
            {
                "prompt_tokens": 120,
                "completion_tokens": 80,
                "total_tokens": 200,
            },
        )

    def test_http_error_is_reported_without_exposing_the_key(self) -> None:
        def failing_opener(*args: object, **kwargs: object) -> FakeHttpResponse:
            body = io.BytesIO(
                json.dumps({"error": {"message": "invalid authentication"}}).encode(
                    "utf-8"
                )
            )
            raise urllib.error.HTTPError(
                "https://api.deepseek.com/chat/completions",
                401,
                "Unauthorized",
                {},
                body,
            )

        assessor = DeepSeekLeadAssessor(
            DeepSeekConfig(api_key="super-secret-key"),
            opener=failing_opener,
        )

        with self.assertRaisesRegex(DeepSeekError, "invalid authentication") as context:
            assessor.assess("测试咨询")
        self.assertNotIn("super-secret-key", str(context.exception))

    def test_missing_choices_is_rejected(self) -> None:
        assessor = DeepSeekLeadAssessor(
            DeepSeekConfig(api_key="test-key"),
            opener=lambda request, timeout: FakeHttpResponse({"choices": []}),
        )

        with self.assertRaisesRegex(AIResponseError, "choices"):
            assessor.assess("测试咨询")

    def test_oversized_inquiry_is_rejected_locally(self) -> None:
        assessor = DeepSeekLeadAssessor(
            DeepSeekConfig(api_key="test-key"),
            opener=lambda request, timeout: FakeHttpResponse({}),
        )

        with self.assertRaisesRegex(ValueError, "4000"):
            assessor.assess("a" * 4001)


if __name__ == "__main__":
    unittest.main()
