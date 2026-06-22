"""
ReportGenerator — weekly cost consolidation and optimization recommendations.

Implements:
  - generate_weekly_report: consolidates cost data for a given week,
    calculates top accounts, top growing services, week-over-week variation,
    and produces optimization recommendations for under-utilized resources.
"""

import json
import logging
from datetime import datetime, timezone
from decimal import Decimal, DivisionByZero, InvalidOperation

from finops_bot.models import (
    AccountSummary,
    CostRecord,
    OptimizationRecommendation,
    ServiceSummary,
    WeeklyReport,
)

logger = logging.getLogger(__name__)

# Utilisation threshold below which an optimization recommendation is generated
_UTILISATION_THRESHOLD = 80.0

# Limit constants
_TOP_ACCOUNTS_LIMIT = 10
_TOP_GROWING_SERVICES_LIMIT = 5


def _log_structured(level: str, message: str, **kwargs) -> None:
    """Emit a structured JSON log entry at the given level."""
    log_entry = {
        "level": level,
        "component": "ReportGenerator",
        "message": message,
        **kwargs,
    }
    if level == "WARNING":
        logger.warning(json.dumps(log_entry))
    elif level == "INFO":
        logger.info(json.dumps(log_entry))
    elif level == "ERROR":
        logger.error(json.dumps(log_entry))


def _filter_records_by_week(
    history: list[CostRecord], week_start: str, week_end: str
) -> list[CostRecord]:
    """Return records whose date falls within [week_start, week_end] (inclusive)."""
    return [r for r in history if week_start <= r.date <= week_end]


def _previous_week_dates(current_week_start: str, current_week_end: str) -> tuple[str, str]:
    """
    Given the current week's start (Monday) and end (Sunday), derive the
    immediately preceding week's start and end dates.
    """
    from datetime import timedelta

    start_dt = datetime.strptime(current_week_start, "%Y-%m-%d")
    end_dt = datetime.strptime(current_week_end, "%Y-%m-%d")

    prev_start_dt = start_dt - timedelta(days=7)
    prev_end_dt = end_dt - timedelta(days=7)

    return prev_start_dt.strftime("%Y-%m-%d"), prev_end_dt.strftime("%Y-%m-%d")


def _compute_total_cost(records: list[CostRecord]) -> Decimal:
    """Sum cost_usd across all records."""
    return sum((r.cost_usd for r in records), Decimal("0"))


def _compute_top_accounts(
    current_records: list[CostRecord],
) -> list[AccountSummary]:
    """
    Aggregate costs per account from current_records and return the top
    _TOP_ACCOUNTS_LIMIT accounts sorted by total_cost_usd descending.
    """
    account_costs: dict[str, Decimal] = {}
    account_names: dict[str, str] = {}

    for record in current_records:
        aid = record.account_id
        account_costs[aid] = account_costs.get(aid, Decimal("0")) + record.cost_usd
        # Use the most recently seen name (accounts should have a single name)
        account_names[aid] = record.account_name

    sorted_accounts = sorted(
        account_costs.items(), key=lambda kv: kv[1], reverse=True
    )
    top = sorted_accounts[:_TOP_ACCOUNTS_LIMIT]

    return [
        AccountSummary(
            account_id=aid,
            account_name=account_names[aid],
            total_cost_usd=cost,
            rank=rank,
        )
        for rank, (aid, cost) in enumerate(top, start=1)
    ]


def _compute_top_growing_services(
    current_records: list[CostRecord],
    previous_records: list[CostRecord],
) -> list[ServiceSummary]:
    """
    Compute week-over-week growth percentage per service and return the top
    _TOP_GROWING_SERVICES_LIMIT services sorted by growth_pct descending.

    Services with no previous-week cost (i.e., previous == 0) are excluded
    to avoid division by zero, consistent with mathematical undefined growth.
    """
    # Aggregate by service
    current_by_service: dict[str, Decimal] = {}
    for record in current_records:
        svc = record.service_name
        current_by_service[svc] = (
            current_by_service.get(svc, Decimal("0")) + record.cost_usd
        )

    previous_by_service: dict[str, Decimal] = {}
    for record in previous_records:
        svc = record.service_name
        previous_by_service[svc] = (
            previous_by_service.get(svc, Decimal("0")) + record.cost_usd
        )

    service_growth: list[tuple[str, Decimal, Decimal, float]] = []

    for service_name, current_cost in current_by_service.items():
        previous_cost = previous_by_service.get(service_name, Decimal("0"))

        # Skip services with zero previous cost — growth% is mathematically undefined
        if previous_cost == Decimal("0"):
            continue

        try:
            growth_pct = float(
                (current_cost - previous_cost) / previous_cost * Decimal("100")
            )
        except (DivisionByZero, InvalidOperation, ZeroDivisionError):
            continue

        service_growth.append((service_name, current_cost, previous_cost, growth_pct))

    # Sort descending by growth_pct
    service_growth.sort(key=lambda t: t[3], reverse=True)
    top = service_growth[:_TOP_GROWING_SERVICES_LIMIT]

    return [
        ServiceSummary(
            service_name=service_name,
            current_week_cost_usd=current_cost,
            previous_week_cost_usd=previous_cost,
            growth_pct=growth_pct,
            rank=rank,
        )
        for rank, (service_name, current_cost, previous_cost, growth_pct) in enumerate(
            top, start=1
        )
    ]


def _compute_optimization_recommendations(
    current_records: list[CostRecord],
) -> list[OptimizationRecommendation]:
    """
    Generate optimization recommendations for accounts whose resources show
    utilisation below _UTILISATION_THRESHOLD (80%).

    Per the design spec (Requirement 4.6): the Collector marks eligible resources
    via a tag ``utilisation_pct`` on the CostRecord. When this tag is present and
    its value is a number below 80, a recommendation is emitted.

    Fallback: if no utilisation tag is found, no recommendation is generated
    (we cannot make assumptions about utilisation without data).
    """
    recommendations: list[OptimizationRecommendation] = []
    seen: set[tuple[str, str]] = set()  # (account_id, resource_type)

    for record in current_records:
        utilisation_str = record.tags.get("utilisation_pct")
        if utilisation_str is None:
            continue

        try:
            utilisation = float(utilisation_str)
        except (ValueError, TypeError):
            continue

        if utilisation >= _UTILISATION_THRESHOLD:
            continue

        # Derive resource type from service name (e.g. "Amazon EC2" → "EC2")
        resource_type = _service_to_resource_type(record.service_name)

        dedup_key = (record.account_id, resource_type)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        # Estimate savings: assume moving to reserved/savings plan saves ~30% of cost
        estimated_savings = (record.cost_usd * Decimal("0.30")).quantize(Decimal("0.01"))

        recommendation = _build_recommendation(
            account_id=record.account_id,
            resource_type=resource_type,
            service_name=record.service_name,
            utilisation=utilisation,
            estimated_savings_usd=estimated_savings,
        )
        recommendations.append(recommendation)

    return recommendations


def _service_to_resource_type(service_name: str) -> str:
    """Map an AWS service name to a short resource type label."""
    mapping = {
        "Amazon EC2": "EC2",
        "Amazon RDS": "RDS",
        "Amazon S3": "S3",
        "AWS Lambda": "Lambda",
        "Amazon CloudFront": "CloudFront",
        "Amazon DynamoDB": "DynamoDB",
        "Amazon ElastiCache": "ElastiCache",
        "Amazon Redshift": "Redshift",
        "Amazon OpenSearch Service": "OpenSearch",
    }
    return mapping.get(service_name, service_name)


def _build_recommendation(
    account_id: str,
    resource_type: str,
    service_name: str,
    utilisation: float,
    estimated_savings_usd: Decimal,
) -> OptimizationRecommendation:
    """Build a human-readable OptimizationRecommendation."""
    if resource_type == "EC2":
        text = (
            f"Converter instâncias on-demand para Reserved Instances ou Savings Plans "
            f"(utilização atual: {utilisation:.0f}%)"
        )
    elif resource_type == "RDS":
        text = (
            f"Converter instâncias RDS on-demand para Reserved Instances "
            f"(utilização atual: {utilisation:.0f}%)"
        )
    else:
        text = (
            f"Revisar alocação de recursos {resource_type} — "
            f"utilização abaixo do limiar ({utilisation:.0f}% < {_UTILISATION_THRESHOLD:.0f}%)"
        )

    return OptimizationRecommendation(
        account_id=account_id,
        resource_type=resource_type,
        recommendation=text,
        estimated_savings_usd=estimated_savings_usd,
    )


def generate_weekly_report(
    history: list[CostRecord],
    current_week_start: str,
    current_week_end: str,
) -> WeeklyReport:
    """
    Consolidate cost data for the given week and produce a WeeklyReport.

    Parameters
    ----------
    history:
        Full list of CostRecords available (typically spanning multiple weeks).
    current_week_start:
        ISO date string (YYYY-MM-DD) for the Monday of the reporting week.
    current_week_end:
        ISO date string (YYYY-MM-DD) for the Sunday of the reporting week.

    Returns
    -------
    WeeklyReport
        Consolidated report with top accounts, top growing services,
        week-over-week variation and optimization recommendations.
    """
    # Derive the previous week date range
    prev_week_start, prev_week_end = _previous_week_dates(
        current_week_start, current_week_end
    )

    # Filter records for each week
    current_records = _filter_records_by_week(
        history, current_week_start, current_week_end
    )
    previous_records = _filter_records_by_week(
        history, prev_week_start, prev_week_end
    )

    # Warn if there are fewer than 5 days with data in the current week
    current_days = len({r.date for r in current_records})
    if current_days < 5:
        _log_structured(
            "WARNING",
            "Insufficient data for weekly report",
            current_week_start=current_week_start,
            current_week_end=current_week_end,
            days_with_data=current_days,
            required_days=5,
        )

    # Compute totals
    total_cost = _compute_total_cost(current_records)
    previous_cost = _compute_total_cost(previous_records)

    # Compute variation_pct: (current - previous) / previous * 100
    if previous_cost != Decimal("0"):
        try:
            variation_pct = float(
                (total_cost - previous_cost) / previous_cost * Decimal("100")
            )
        except (DivisionByZero, InvalidOperation, ZeroDivisionError):
            variation_pct = 0.0
    else:
        # No previous week data — variation is not computable
        variation_pct = 0.0

    # Compute top accounts and top growing services
    top_accounts = _compute_top_accounts(current_records)
    top_growing_services = _compute_top_growing_services(current_records, previous_records)

    # Collect optimization recommendations
    optimization_recommendations = _compute_optimization_recommendations(current_records)

    # Report date = today (UTC)
    report_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    return WeeklyReport(
        report_date=report_date,
        week_start=current_week_start,
        week_end=current_week_end,
        total_cost_usd=total_cost,
        previous_week_cost_usd=previous_cost,
        variation_pct=variation_pct,
        top_accounts=top_accounts,
        top_growing_services=top_growing_services,
        optimization_recommendations=optimization_recommendations,
        generated_at=generated_at,
    )
