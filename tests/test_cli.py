import contextlib
import csv
import io
import tempfile
import unittest
from pathlib import Path

from ai_automation.cli import main


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.input_path = self.root / "leads.csv"
        with self.input_path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(["company", "industry", "budget_cny", "requirement"])
            writer.writerow(["示例公司", "教育", "30000", "希望了解报价"])

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_cli_writes_output_and_prints_summary(self) -> None:
        output_path = self.root / "result.csv"
        stdout = io.StringIO()

        with contextlib.redirect_stdout(stdout):
            exit_code = main([str(self.input_path), str(output_path)])

        self.assertEqual(exit_code, 0)
        self.assertTrue(output_path.exists())
        self.assertIn("Processed 1 lead(s)", stdout.getvalue())
        self.assertIn("Output:", stdout.getvalue())

    def test_cli_uses_default_output_path(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            exit_code = main([str(self.input_path)])

        self.assertEqual(exit_code, 0)
        self.assertTrue((self.root / "leads_processed.csv").exists())

    def test_cli_returns_nonzero_and_explains_errors(self) -> None:
        stderr = io.StringIO()
        missing_path = self.root / "missing.csv"

        with contextlib.redirect_stderr(stderr):
            exit_code = main([str(missing_path)])

        self.assertEqual(exit_code, 2)
        self.assertIn("error:", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
