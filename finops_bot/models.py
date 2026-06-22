"""
Central data models for FinOps Bot.

All monetary fields use Decimal (never float) to avoid floating-point
rounding errors in financial calculations.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal
import re


@dataclass
class ExceptionRule:
    """Defines a suppression rule for a specific account+service pair."""
    account_id: str
    service_name: str
    reason: str


@dataclass
class ThresholdConfig:
    """
    Configuration for anomaly detection thresholds.

    Hierarchy of precedence for threshold resolution:
      per_account_service > per_account > per_service > global_warning_pct
    """
    global_warning_pct: float = 20.0
    global_critical_pct: float = 50.0
    global_emergency_pct: float = 100.0
    per_account: dict = field(default_factory=dict)          # account_id -> warning threshold
    per_service: dict = field(default_factory=dict)          # service_name -> warning threshold
    per_account_service: dict = field(default_factory=dict)  # "account_id#service" -> threshold
    exceptions: list = field(default_factory=list)           # list[ExceptionRule]


@dataclass
class CostRecord:
    """
    Represents a single daily cost record for an account/service pair,
    as collected from AWS Cost Explorer.
    """
    account_id: str
    account_name: str
    service_name: str
    date: str          # YYYY-MM-DD
    cost_usd: Decimal
    currency: str      # always "USD"
    tags: dict
    collected_at: str  # ISO 8601 UTC string

    def __post_init__(self):
        # Validate date format YYYY-MM-DD
        if not re.match(r'^\d{4}-\d{2}-\d{2}$', self.date):
            raise ValueError(f"date must be YYYY-MM-DD format, got: {self.date}")
        # Validate account_id must be exactly 12 digits
        if not re.match(r'^\d{12}$', self.account_id):
            raise ValueError(f"account_id must be 12 digits, got: {self.account_id}")
        # Coerce to Decimal if a different numeric type was passed
        if not isinstance(self.cost_usd, Decimal):
            self.cost_usd = Decimal(str(self.cost_usd))


@dataclass
class AnomalyRecord:
    """
    Represents a detected cost anomaly for an account/service pair.
    """
    account_id: str
    account_name: str
    service_name: str
    current_cost_usd: Decimal
    moving_avg_7d_usd: Decimal
    moving_avg_30d_usd: Decimal
    variation_pct: float
    severity: Literal["WARNING", "CRITICAL", "EMERGENCY"]
    timestamp: str      # ISO 8601 UTC
    reference_date: str  # YYYY-MM-DD


@dataclass
class AccountSummary:
    """Summary of costs for a single AWS account, used in weekly reports."""
    account_id: str
    account_name: str
    total_cost_usd: Decimal
    rank: int


@dataclass
class ServiceSummary:
    """
    Week-over-week cost comparison for a single AWS service,
    used in the weekly report's top growing services list.
    """
    service_name: str
    current_week_cost_usd: Decimal
    previous_week_cost_usd: Decimal
    growth_pct: float
    rank: int


@dataclass
class OptimizationRecommendation:
    """A cost-saving recommendation for a specific account and resource type."""
    account_id: str
    resource_type: str
    recommendation: str
    estimated_savings_usd: Decimal


@dataclass
class WeeklyReport:
    """
    Consolidated weekly cost report, covering the previous calendar week.
    """
    report_date: str                    # YYYY-MM-DD (generation date)
    week_start: str                     # YYYY-MM-DD
    week_end: str                       # YYYY-MM-DD
    total_cost_usd: Decimal
    previous_week_cost_usd: Decimal
    variation_pct: float
    top_accounts: list                  # list[AccountSummary]
    top_growing_services: list          # list[ServiceSummary]
    optimization_recommendations: list  # list[OptimizationRecommendation]
    generated_at: str                   # ISO 8601 UTC


@dataclass
class AlertResult:
    """Outcome of an alert dispatch operation."""
    sent: int
    failed: int
    errors: list = field(default_factory=list)  # list[str]
