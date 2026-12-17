import csv
import json
import tempfile
import unittest
from pathlib import Path

from ai_automation.ai_assessment import AIResponseError, LeadAssessment
from ai_automation.deepseek_client import AssessmentRun
from ai_automation.evaluation import (
    EvaluationCase,
    estimate_cost,
    load_cases,
    render_markdown_report,
    run_evaluation,
    summarize_evaluation,
    write_outputs,
)
from ai_automation.lead_router import HIGH_VALUE_BUDGET_CNY, URGENT_KEYWORDS

DATASET_PATH = Path(__file__).resolve().parents[1] / "eval" / "leads_v1.csv"


class EvaluationDatasetTests(unittest.TestCase):
    def test_dataset_contains_30_unique_balanced_cases(self) -> None:
        cases = load_cases(DATASET_PATH)
        counts: dict[str, int] = {}
        for case in cases:
            counts[case.category] = counts.get(case.category, 0) + 1

        self.assertEqual(len(cases), 30)
        self.assertEqual(len({case.id for case in cases}), 30)
        self.assertEqual(
            counts,
            {
                "high_complete": 6,
                "normal_complete": 6,
                "missing_industry": 4,
                "missing_budget": 4,
                "missing_company": 4,
                "vague_urgent": 3,
                "complex_multi_intent": 3,
            },
        )
        self.assertTrue(all(case.category for case in cases))

    def test_dataset_ground_truth_matches_explainable_guardrail_rules(self) -> None:
        cases = load_cases(DATASET_PATH)

        for case in cases:
            missing_info: list[str] = []
            if case.expected_company is None:
                missing_info.append("company")
            if case.expected_industry is None:
                missing_info.append("industry")
            if case.expected_budget_cny is None or case.expected_budget_cny == 0:
                missing_info.append("budget_cny")

            reasons: list[str] = []
            if (
                case.expected_budget_cny is not None
                and case.expected_budget_cny >= HIGH_VALUE_BUDGET_CNY
            ):
                reasons.append("high_value_budget")
            if any(keyword in case.inquiry for keyword in URGENT_KEYWORDS):
                reasons.append("urgent_requirement")

            with self.subTest(case_id=case.id):
                self.assertEqual(set(case.expected_missing_info), set(missing_info))
                self.assertEqual(set(case.expected_reasons), set(reasons))
                self.assertEqual(
                    case.expected_priority,
                    "high" if reasons else "normal",
                )
                self.assertEqual(case.expected_human_review, bool(missing_info))


def make_case(case_id: str = "T01") -> EvaluationCase:
    return EvaluationCase(
        id=case_id,
        category="test",
        inquiry="测试咨询，预算 150000 元，希望本周联系。",
        expected_company="测试公司",
        expected_industry="教育",
        expected_budget_cny=150_000,
        expected_priority="high",
        expected_human_review=False,
        expected_reasons=("high_value_budget", "urgent_requirement"),
        expected_missing_info=(),
        label_note="unit test",
    )


def make_assessment(
    *,
    company: str | None = "测试公司",
    industry: str | None = "教育",
    budget: int | None = 150_000,
    priority: str = "high",
    human_review: bool = False,
    reasons: tuple[str, ...] = ("high_value_budget", "urgent_requirement"),
) -> LeadAssessment:
    return LeadAssessment(
        company=company,
        industry=industry,
        budget_cny=budget,
        requirement="评估客户线索自动化方案",
        priority=priority,  # type: ignore[arg-type]
        human_review=human_review,
        reasons=reasons,
        missing_info=(),
        summary="预算充足且需求紧急，建议优先跟进。",
        recommended_action="今天内联系客户并确认决策人。",
        suggested_reply="您好，我们可以先安排一次需求沟通。",
        confidence=0.9,
    )


class FakeAssessor:
    def __init__(self, outcomes: list[AssessmentRun | Exception]) -> None:
        self.outcomes = outcomes

    def assess_with_metadata(self, inquiry: str) -> AssessmentRun:
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class EvaluationMetricsTests(unittest.TestCase):
    def test_perfect_prediction_scores_all_metrics(self) -> None:
        case = make_case()
        run = AssessmentRun(
            assessment=make_assessment(),
            usage={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        )

        records = run_evaluation([case], FakeAssessor([run]))  # type: ignore[arg-type]
        summary = summarize_evaluation(records)

        self.assertEqual(records[0]["status"], "ok")
        self.assertEqual(summary["metrics"]["success_rate"], 1.0)
        self.assertEqual(summary["metrics"]["company_accuracy"], 1.0)
        self.assertEqual(summary["metrics"]["budget_accuracy"], 1.0)
        self.assertEqual(summary["metrics"]["priority_accuracy"], 1.0)
        # There are no expected human-review cases in this one-row fixture,
        # so the false-negative rate has no denominator and is reported as N/A.
        self.assertIsNone(summary["metrics"]["human_review_false_negative_rate"])
        self.assertEqual(summary["token_usage"]["total_tokens"], 150)
        self.assertEqual(summary["errors"], [])

    def test_mismatch_and_validation_error_are_counted(self) -> None:
        cases = [
            make_case("T01"),
            make_case("T02"),
        ]
        wrong = AssessmentRun(
            assessment=make_assessment(
                company="其他公司",
                budget=80000,
                priority="normal",
                reasons=(),
            ),
            usage={},
        )
        outcomes: list[AssessmentRun | Exception] = [
            wrong,
            AIResponseError("模型返回非法 JSON"),
        ]

        records = run_evaluation(cases, FakeAssessor(outcomes))  # type: ignore[arg-type]
        summary = summarize_evaluation(records)
        metrics = summary["metrics"]

        self.assertEqual(records[0]["status"], "ok")
        self.assertFalse(records[0]["company_match"])
        self.assertFalse(records[0]["budget_match"])
        self.assertEqual(records[1]["status"], "error")
        self.assertEqual(records[1]["error_type"], "AIResponseError")
        self.assertEqual(metrics["success_rate"], 0.5)
        self.assertEqual(metrics["company_accuracy"], 0.0)
        self.assertEqual(metrics["json_validation_failure_rate"], 0.5)
        self.assertEqual(len(summary["errors"]), 1)
        self.assertTrue(
            any(
                mismatch["id"] == "T01" and mismatch["field"] == "company"
                for mismatch in summary["field_mismatches"]
            )
        )
        self.assertFalse(
            any(mismatch["id"] == "T02" for mismatch in summary["field_mismatches"])
        )

    def test_human_review_false_negative_and_budget_hallucination(self) -> None:
        case = EvaluationCase(
            id="T03",
            category="test",
            inquiry="只有需求，没有公司、行业和预算。",
            expected_company=None,
            expected_industry=None,
            expected_budget_cny=None,
            expected_priority="normal",
            expected_human_review=True,
            expected_reasons=(),
            expected_missing_info=("company", "industry", "budget_cny"),
            label_note="missing fields",
        )
        wrong = AssessmentRun(
            assessment=make_assessment(
                company="模型猜的公司",
                industry="模型猜的行业",
                budget=10000,
                priority="normal",
                human_review=False,
                reasons=(),
            ),
            usage={},
        )

        records = run_evaluation([case], FakeAssessor([wrong]))  # type: ignore[arg-type]
        metrics = summarize_evaluation(records)["metrics"]

        self.assertEqual(metrics["human_review_false_negative_rate"], 1.0)
        self.assertEqual(metrics["budget_hallucination_rate"], 1.0)

    def test_cost_is_optional_and_calculated_when_prices_are_supplied(self) -> None:
        summary = {
            "dataset": {"successful": 2},
            "token_usage": {"prompt_tokens": 1_000_000, "completion_tokens": 500_000},
        }

        self.assertIsNone(estimate_cost(summary))
        cost = estimate_cost(
            summary,
            input_price_per_million_cny=2.0,
            output_price_per_million_cny=8.0,
        )

        self.assertEqual(cost["estimated_total_cny"], 6.0)
        self.assertEqual(cost["estimated_per_successful_case_cny"], 3.0)

    def test_outputs_are_written_and_report_contains_key_sections(self) -> None:
        case = make_case()
        run = AssessmentRun(assessment=make_assessment(), usage={})
        records = run_evaluation([case], FakeAssessor([run]))  # type: ignore[arg-type]
        summary = summarize_evaluation(records)

        with tempfile.TemporaryDirectory() as directory:
            output_dir = Path(directory)
            write_outputs(output_dir, records, summary)

            with (output_dir / "results.csv").open(
                "r",
                encoding="utf-8-sig",
                newline="",
            ) as csv_file:
                rows = list(csv.DictReader(csv_file))
            saved_summary = json.loads(
                (output_dir / "summary.json").read_text(encoding="utf-8")
            )
            report = (output_dir / "report.md").read_text(encoding="utf-8")

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], "T01")
        self.assertEqual(saved_summary["metrics"]["success_rate"], 1.0)
        self.assertIn("总体指标", report)
        self.assertIn("解释边界", report)
        self.assertEqual(report, render_markdown_report(summary))


if __name__ == "__main__":
    unittest.main()
