"""Command-line interface for the lead routing tool."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .csv_processor import CsvRowError, CsvSchemaError, process_csv


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m ai_automation",
        description="Route customer leads from an input CSV and write an enriched CSV.",
    )
    parser.add_argument(
        "input",
        type=Path,
        help="Path to the input CSV file.",
    )
    parser.add_argument(
        "output",
        type=Path,
        nargs="?",
        help="Path to the output CSV file. Defaults to <input>_processed.csv.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    output_path = args.output or args.input.with_name(
        f"{args.input.stem}_processed{args.input.suffix or '.csv'}"
    )

    try:
        summary = process_csv(args.input, output_path)
    except (OSError, CsvSchemaError, CsvRowError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print(
        f"Processed {summary.total} lead(s): "
        f"{summary.high} high, {summary.normal} normal, "
        f"{summary.human_review} need human review."
    )
    print(f"Output: {summary.output_path}")
    return 0
