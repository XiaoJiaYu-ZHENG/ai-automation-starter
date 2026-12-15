"""AI automation starter package."""

__version__ = "0.2.0"

from .csv_processor import (  # noqa: E402
    CsvRowError,
    CsvSchemaError,
    ProcessingSummary,
    process_csv,
)
from .lead_router import Lead, RoutingResult, route_lead  # noqa: E402

__all__ = [
    "CsvRowError",
    "CsvSchemaError",
    "Lead",
    "ProcessingSummary",
    "RoutingResult",
    "process_csv",
    "route_lead",
]
