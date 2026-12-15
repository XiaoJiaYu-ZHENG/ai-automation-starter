import unittest

from ai_automation import Lead, route_lead


class RouteLeadTests(unittest.TestCase):
    def test_high_value_and_urgent_lead_is_routed_as_high(self) -> None:
        lead = Lead(
            company="示例科技",
            industry="智能硬件",
            budget_cny=150_000,
            requirement="希望本周完成方案评估，请尽快联系。",
        )

        result = route_lead(lead)

        self.assertEqual(result.priority, "high")
        self.assertEqual(
            result.reasons,
            ("high_value_budget", "urgent_requirement"),
        )
        self.assertFalse(result.human_review)

    def test_complete_normal_lead_does_not_need_human_review(self) -> None:
        lead = Lead(
            company="示例教育",
            industry="教育",
            budget_cny=30_000,
            requirement="希望了解课程助手的标准报价。",
        )

        result = route_lead(lead)

        self.assertEqual(result.priority, "normal")
        self.assertEqual(result.reasons, ())
        self.assertFalse(result.human_review)

    def test_next_week_requirement_is_urgent(self) -> None:
        lead = Lead(
            company="测试公司",
            industry="教育",
            budget_cny=30_000,
            requirement="希望下周上线。",
        )

        result = route_lead(lead)

        self.assertEqual(result.priority, "high")
        self.assertEqual(result.reasons, ("urgent_requirement",))
        self.assertFalse(result.human_review)

    def test_missing_industry_or_zero_budget_requires_human_review(self) -> None:
        lead = Lead(
            company="信息待补充公司",
            industry="",
            budget_cny=0,
            requirement="有自动化需求，预算尚未确定。",
        )

        result = route_lead(lead)

        self.assertTrue(result.human_review)

    def test_empty_company_is_rejected(self) -> None:
        lead = Lead(
            company=" ",
            industry="零售",
            budget_cny=10_000,
            requirement="需要自动整理表单。",
        )

        with self.assertRaisesRegex(ValueError, "company"):
            route_lead(lead)

    def test_negative_budget_is_rejected(self) -> None:
        lead = Lead(
            company="示例公司",
            industry="零售",
            budget_cny=-1,
            requirement="需要自动整理表单。",
        )

        with self.assertRaisesRegex(ValueError, "budget_cny"):
            route_lead(lead)


if __name__ == "__main__":
    unittest.main()
