import json
import threading
import unittest
import urllib.error
import urllib.request
from typing import Any

from ai_automation.ai_assessment import AIResponseError, LeadAssessment
from ai_automation.deepseek_client import DeepSeekConfigurationError
from ai_automation.web import create_server


class FakeAssessor:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.inquiries: list[str] = []

    def assess(self, inquiry: str) -> LeadAssessment:
        self.inquiries.append(inquiry)
        if self.error is not None:
            raise self.error
        return LeadAssessment(
            company="星河智能",
            industry="智能硬件",
            budget_cny=150_000,
            requirement="评估客户线索自动化方案",
            priority="high",
            human_review=False,
            reasons=("high_value_budget", "urgent_requirement"),
            missing_info=(),
            summary="预算充足且时间紧急，建议优先跟进。",
            recommended_action="今天内联系客户并确认决策人。",
            suggested_reply="您好，我们可以先安排一次需求沟通。",
            confidence=0.91,
        )


class WebServerTests(unittest.TestCase):
    def _start_server(self, assessor: FakeAssessor) -> tuple[Any, threading.Thread, str]:
        server = create_server("127.0.0.1", 0, assessor_factory=lambda: assessor)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        host, port = server.server_address
        return server, thread, f"http://{host}:{port}"

    @staticmethod
    def _stop_server(server: Any, thread: threading.Thread) -> None:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)

    @staticmethod
    def _request(
        url: str,
        *,
        method: str = "GET",
        payload: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
    ) -> tuple[int, bytes, str]:
        headers = {}
        data = raw_body
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read(), response.headers["Content-Type"]
        except urllib.error.HTTPError as error:
            try:
                return error.code, error.read(), error.headers["Content-Type"]
            finally:
                error.close()

    def test_index_serves_the_demo_page(self) -> None:
        assessor = FakeAssessor()
        server, thread, base_url = self._start_server(assessor)
        try:
            status, body, content_type = self._request(f"{base_url}/")
        finally:
            self._stop_server(server, thread)

        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        self.assertIn("LeadFlow AI", body.decode("utf-8"))

    def test_assess_endpoint_returns_validated_assessment(self) -> None:
        assessor = FakeAssessor()
        server, thread, base_url = self._start_server(assessor)
        try:
            status, body, content_type = self._request(
                f"{base_url}/api/assess",
                method="POST",
                payload={"inquiry": "客户希望本周看到方案，预算约 15 万。"},
            )
        finally:
            self._stop_server(server, thread)

        parsed = json.loads(body)
        self.assertEqual(status, 200)
        self.assertIn("application/json", content_type)
        self.assertTrue(parsed["ok"])
        self.assertEqual(parsed["assessment"]["priority"], "high")
        self.assertEqual(parsed["meta"]["decision_engine"], "deterministic_rules")
        self.assertEqual(assessor.inquiries, ["客户希望本周看到方案，预算约 15 万。"])

    def test_empty_inquiry_is_rejected_before_calling_assessor(self) -> None:
        assessor = FakeAssessor()
        server, thread, base_url = self._start_server(assessor)
        try:
            status, body, _ = self._request(
                f"{base_url}/api/assess",
                method="POST",
                payload={"inquiry": "   "},
            )
        finally:
            self._stop_server(server, thread)

        self.assertEqual(status, 400)
        self.assertIn("请输入客户咨询内容", json.loads(body)["error"])
        self.assertEqual(assessor.inquiries, [])

    def test_invalid_json_is_rejected(self) -> None:
        assessor = FakeAssessor()
        server, thread, base_url = self._start_server(assessor)
        try:
            status, body, _ = self._request(
                f"{base_url}/api/assess",
                method="POST",
                raw_body=b"{not-json",
            )
        finally:
            self._stop_server(server, thread)

        self.assertEqual(status, 400)
        self.assertIn("合法 JSON", json.loads(body)["error"])

    def test_missing_configuration_returns_service_unavailable(self) -> None:
        assessor = FakeAssessor(DeepSeekConfigurationError("未配置 MODEL_API_KEY"))
        server, thread, base_url = self._start_server(assessor)
        try:
            status, body, _ = self._request(
                f"{base_url}/api/assess",
                method="POST",
                payload={"inquiry": "一条测试线索"},
            )
        finally:
            self._stop_server(server, thread)

        parsed = json.loads(body)
        self.assertEqual(status, 503)
        self.assertEqual(parsed["code"], "not_configured")

    def test_invalid_model_response_returns_bad_gateway(self) -> None:
        assessor = FakeAssessor(AIResponseError("字段 confidence 不合法"))
        server, thread, base_url = self._start_server(assessor)
        try:
            status, body, _ = self._request(
                f"{base_url}/api/assess",
                method="POST",
                payload={"inquiry": "一条测试线索"},
            )
        finally:
            self._stop_server(server, thread)

        parsed = json.loads(body)
        self.assertEqual(status, 502)
        self.assertEqual(parsed["code"], "invalid_model_response")


if __name__ == "__main__":
    unittest.main()
