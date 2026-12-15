"""CSV processing pipeline for customer leads."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path

from .lead_router import Lead, route_lead

REQUIRED_INPUT_COLUMNS = (
    "company",
    "industry",
    "budget_cny",
    "requirement",
)
RESULT_COLUMNS = ("priority", "human_review", "reasons")


class CsvSchemaError(ValueError):
    """Raised when the input CSV does not match the supported schema."""


class CsvRowError(ValueError):
    """Raised when one CSV row contains invalid lead data."""

    def __init__(self, row_number: int, message: str) -> None:
        super().__init__(f"row {row_number}: {message}")
        self.row_number = row_number


@dataclass(frozen=True)
class ProcessingSummary:
    """Summary of a completed CSV processing run."""

    input_path: Path
    output_path: Path
    total: int
    high: int
    normal: int
    human_review: int


def process_csv(input_path: Path, output_path: Path) -> ProcessingSummary:
    """Read leads from a CSV file, route them, and write an enriched CSV file."""

    input_path = Path(input_path)
    output_path = Path(output_path)

    if input_path.resolve() == output_path.resolve():
        raise ValueError("input and output paths must be different")

    with input_path.open("r", encoding="utf-8-sig", newline="") as input_file:
        reader = csv.DictReader(input_file)
        fieldnames = reader.fieldnames
        if not fieldnames:
            raise CsvSchemaError("input CSV must contain a header row")
        if len(fieldnames) != len(set(fieldnames)):
            raise CsvSchemaError("input CSV contains duplicate column names")

        missing_columns = [
            column for column in REQUIRED_INPUT_COLUMNS if column not in fieldnames
        ]
        if missing_columns:
            missing = ", ".join(missing_columns)
            raise CsvSchemaError(f"input CSV is missing required columns: {missing}")

        conflicting_columns = [
            column for column in RESULT_COLUMNS if column in fieldnames
        ]
        if conflicting_columns:
            conflicting = ", ".join(conflicting_columns)
            raise CsvSchemaError(
                f"input CSV already contains result columns: {conflicting}"
            )

        output_rows: list[dict[str, str]] = []
        high_count = 0
        normal_count = 0
        human_review_count = 0

        for row_number, source_row in enumerate(reader, start=2):
            lead = _build_lead(source_row, row_number)
            result = route_lead(lead)

            output_row = {
                column: source_row.get(column) or "" for column in fieldnames
            }
            output_row.update(
                {
                    "priority": result.priority,
                    "human_review": str(result.human_review).lower(),
                    "reasons": ";".join(result.reasons),
                }
            )
            output_rows.append(output_row)

            if result.priority == "high":
                high_count += 1
            else:
                normal_count += 1
            if result.human_review:
                human_review_count += 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_columns = [*fieldnames, *RESULT_COLUMNS]
    with output_path.open("w", encoding="utf-8-sig", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=output_columns)
        writer.writeheader()
        writer.writerows(output_rows)

    return ProcessingSummary(
        input_path=input_path,
        output_path=output_path,
        total=len(output_rows),
        high=high_count,
        normal=normal_count,
        human_review=human_review_count,
    )


def _build_lead(row: dict[str, str | None], row_number: int) -> Lead:
    budget_text = (row.get("budget_cny") or "").strip()
    try:
        budget_cny = int(budget_text)
    except ValueError as error:
        raise CsvRowError(
            row_number,
            "budget_cny must be an integer",
        ) from error

    lead = Lead(
        company=row.get("company") or "",
        industry=row.get("industry") or "",
        budget_cny=budget_cny,
        requirement=row.get("requirement") or "",
    )

    try:
        # Validate the lead here so error messages include the CSV row number.
        route_lead(lead)
    except ValueError as error:
        raise CsvRowError(row_number, str(error)) from error

    return lead
