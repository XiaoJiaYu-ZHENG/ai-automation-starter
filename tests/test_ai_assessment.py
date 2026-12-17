import unittest

from ai_automation.ai_assessment import (
    AIResponseError,
    build_assessment,
    parse_model_json,
)


def model_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "company": "星河智能",
        "industry": "智能硬件",
        "budget_cny": 150_000,
        "requirement": "评估客户线索自动化方案",
        "summary": "预算充足且希望本周看到方案，建议优先跟进。",
        "recommended_action": "今天内联系客户，确认决策人和上线范围。",
        "suggested_reply": "您好，我们可以先为您安排方案沟通，并确认具体需求。",
        "confidence": 0.92,
    }
    payload.update(overrides)
    return payload


class ParseModelJsonTests(unittest.TestCase):
    def test_parses_plain_json_object(self) -> None:
        self.assertEqual(parse_model_json('{"company": "星河智能"}'), {"company": "星河智能"})

    def test_parses_fenced_json(self) -> None:
        content = '```json\n{"company": "星河智能"}\n```'
        self.assertEqual(parse_model_json(content), {"company": "星河智能"})

    def test_rejects_invalid_json(self) -> None:
        with self.assertRaisesRegex(AIResponseError, "合法 JSON"):
            parse_model_json("not json")

    def test_rejects_non_object_json(self) -> None:
        with self.assertRaisesRegex(AIResponseError, "顶层必须是对象"):
            parse_model_json('["company"]')


class BuildAssessmentTests(unittest.TestCase):
    def test_applies_high_value_and_urgent_guardrails(self) -> None:
        assessment = build_assessment(
            model_payload(),
            "我们是星河智能，预算约 15 万，希望本周看到方案，请尽快联系。",
        )

        self.assertEqual(assessment.priority, "high")
        self.assertEqual(
            assessment.reasons,
            ("high_value_budget", "urgent_requirement"),
        )
        self.assertFalse(assessment.human_review)
        self.assertEqual(assessment.missing_info, ())

    def test_missing_fields_require_human_review(self) -> None:
        assessment = build_assessment(
            model_payload(
                company=None,
                industry=None,
                budget_cny=None,
                requirement="想了解 AI 能做什么",
            ),
            "我们是一家刚开的门店，想了解 AI 能做什么，预算还没定。",
        )

        self.assertEqual(assessment.priority, "normal")
        self.assertTrue(assessment.human_review)
        self.assertEqual(
            assessment.missing_info,
            ("company", "industry", "budget_cny"),
        )

    def test_zero_budget_is_treated_as_missing_information(self) -> None:
        assessment = build_assessment(
            model_payload(budget_cny=0),
            "预算还没有确定，希望先了解一下产品。",
        )

        self.assertEqual(assessment.priority, "normal")
        self.assertTrue(assessment.human_review)
        self.assertIn("budget_cny", assessment.missing_info)

    def test_urgent_low_budget_lead_can_still_be_high_with_review(self) -> None:
        assessment = build_assessment(
            model_payload(industry=None, budget_cny=30_000),
            "我们希望下周上线，但行业暂未填写。",
        )

        self.assertEqual(assessment.priority, "high")
        self.assertEqual(assessment.reasons, ("urgent_requirement",))
        self.assertTrue(assessment.human_review)
        self.assertIn("industry", assessment.missing_info)


    def test_urgency_uses_original_inquiry_not_model_generated_requirement(self) -> None:
        assessment = build_assessment(
            model_payload(
                budget_cny=30_000,
                requirement="客户要求立即安排顾问联系。",
            ),
            "我们预算3万元，暂时不着急采购，先了解标准版功能。",
        )

        self.assertEqual(assessment.priority, "normal")
        self.assertEqual(assessment.reasons, ())

    def test_explicit_deadline_in_original_inquiry_triggers_urgency(self) -> None:
        assessment = build_assessment(
            model_payload(
                budget_cny=30_000,
                requirement="客户想了解标准报价。",
            ),
            "我们希望在下周前拿到报价和实施计划。",
        )

        self.assertEqual(assessment.priority, "high")
        self.assertEqual(assessment.reasons, ("urgent_requirement",))

    def test_model_supplied_routing_fields_are_ignored(self) -> None:
        assessment = build_assessment(
            model_payload(
                budget_cny=30_000,
                requirement="普通产品咨询。",
                priority="high",
                human_review=False,
                reasons=["urgent_requirement"],
            ),
            "我们预算3万元，先了解标准版报价。",
        )

        self.assertEqual(assessment.priority, "normal")
        self.assertFalse(assessment.human_review)
        self.assertEqual(assessment.reasons, ())

    def test_rejects_non_integer_budget(self) -> None:
        with self.assertRaisesRegex(AIResponseError, "budget_cny"):
            build_assessment(model_payload(budget_cny="150000"), "测试咨询")

    def test_rejects_boolean_budget(self) -> None:
        with self.assertRaisesRegex(AIResponseError, "budget_cny"):
            build_assessment(model_payload(budget_cny=True), "测试咨询")

    def test_rejects_negative_budget(self) -> None:
        with self.assertRaisesRegex(AIResponseError, "不能为负数"):
            build_assessment(model_payload(budget_cny=-1), "测试咨询")

    def test_rejects_invalid_confidence(self) -> None:
        with self.assertRaisesRegex(AIResponseError, "0 到 1"):
            build_assessment(model_payload(confidence=1.2), "测试咨询")

    def test_rejects_empty_required_text(self) -> None:
        with self.assertRaisesRegex(AIResponseError, "summary"):
            build_assessment(model_payload(summary="  "), "测试咨询")


if __name__ == "__main__":
    unittest.main()
