"""AI automation starter package."""

__version__ = "0.3.0"

from .ai_assessment import (  # noqa: E402
    AIResponseError,
    LeadAssessment,
    build_assessment,
    parse_model_json,
)
from .csv_processor import (  # noqa: E402
    CsvRowError,
    CsvSchemaError,
    ProcessingSummary,
    process_csv,
)
from .deepseek_client import (  # noqa: E402
    AssessmentRun,
    DeepSeekConfig,
    DeepSeekConfigurationError,
    DeepSeekError,
    DeepSeekLeadAssessor,
)
from .lead_router import Lead, RoutingResult, route_lead  # noqa: E402

__all__ = [
    "AIResponseError",
    "AssessmentRun",
    "CsvRowError",
    "CsvSchemaError",
    "DeepSeekConfig",
    "DeepSeekConfigurationError",
    "DeepSeekError",
    "DeepSeekLeadAssessor",
    "Lead",
    "LeadAssessment",
    "ProcessingSummary",
    "RoutingResult",
    "build_assessment",
    "parse_model_json",
    "process_csv",
    "route_lead",
]
