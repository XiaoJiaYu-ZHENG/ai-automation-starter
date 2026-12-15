import csv
import tempfile
import unittest
from pathlib import Path

from ai_automation.csv_processor import (
    CsvRowError,
    CsvSchemaError,
    process_csv,
)


class ProcessCsvTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def _write_csv(self, path: Path, fieldnames: list[str], rows: list[list[str]]) -> None:
        with path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(fieldnames)
            writer.writerows(rows)

    def test_processes_valid_rows_and_preserves_input_columns(self) -> None:
        input_path = self.root / "leads.csv"
        output_path = self.root / "processed" / "leads.csv"
        self._write_csv(
            input_path,
            ["company", "industry", "budget_cny", "requirement", "source"],
            [
                [
                    "星河智能",
                    "智能硬件",
                    "150000",
                    "希望本周完成方案评估，请尽快联系",
                    "官网",
                ],
                ["明德教育", "教育", "30000", "想了解标准报价", "公众号"],
                ["远山零售", "", "0", "需求尚未明确", "线下活动"],
            ],
        )

        summary = process_csv(input_path, output_path)

        self.assertEqual(summary.total, 3)
        self.assertEqual(summary.high, 1)
        self.assertEqual(summary.normal, 2)
        self.assertEqual(summary.human_review, 1)

        with output_path.open("r", encoding="utf-8-sig", newline="") as output_file:
            output_rows = list(csv.DictReader(output_file))

        self.assertEqual(
            output_rows[0],
            {
                "company": "星河智能",
                "industry": "智能硬件",
                "budget_cny": "150000",
                "requirement": "希望本周完成方案评估，请尽快联系",
                "source": "官网",
                "priority": "high",
                "human_review": "false",
                "reasons": "high_value_budget;urgent_requirement",
            },
        )
        self.assertEqual(output_rows[1]["priority"], "normal")
        self.assertEqual(output_rows[1]["reasons"], "")
        self.assertEqual(output_rows[2]["human_review"], "true")

    def test_missing_required_column_is_rejected(self) -> None:
        input_path = self.root / "leads.csv"
        output_path = self.root / "output.csv"
        self._write_csv(
            input_path,
            ["company", "industry", "requirement"],
            [["示例公司", "零售", "需要自动化"]],
        )

        with self.assertRaisesRegex(CsvSchemaError, "budget_cny"):
            process_csv(input_path, output_path)

        self.assertFalse(output_path.exists())

    def test_invalid_budget_reports_the_csv_row_number(self) -> None:
        input_path = self.root / "leads.csv"
        output_path = self.root / "output.csv"
        self._write_csv(
            input_path,
            ["company", "industry", "budget_cny", "requirement"],
            [
                ["正常公司", "教育", "10000", "处理咨询"],
                ["错误公司", "教育", "很多", "处理咨询"],
            ],
        )

        with self.assertRaisesRegex(CsvRowError, "row 3: budget_cny"):
            process_csv(input_path, output_path)

    def test_input_cannot_already_contain_result_columns(self) -> None:
        input_path = self.root / "leads.csv"
        output_path = self.root / "output.csv"
        self._write_csv(
            input_path,
            ["company", "industry", "budget_cny", "requirement", "priority"],
            [["示例公司", "零售", "10000", "需要自动化", "high"]],
        )

        with self.assertRaisesRegex(CsvSchemaError, "priority"):
            process_csv(input_path, output_path)

    def test_input_and_output_cannot_be_the_same_file(self) -> None:
        input_path = self.root / "leads.csv"
        self._write_csv(
            input_path,
            ["company", "industry", "budget_cny", "requirement"],
            [["示例公司", "零售", "10000", "需要自动化"]],
        )

        with self.assertRaisesRegex(ValueError, "must be different"):
            process_csv(input_path, input_path)


if __name__ == "__main__":
    unittest.main()
