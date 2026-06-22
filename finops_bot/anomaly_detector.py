"""
AnomalyDetector — moving average calculation and cost anomaly detection.

Implements:
  - calculate_moving_average: arithmetic mean of last N days cost records (Decimal-exact)
  - get_effective_threshold: threshold resolution following the config hierarchy
  - detect_anomalies: full detection pipeline returning a list of AnomalyRecord
"""

import json
import logging
from datetime import datetime, timezone
from decimal import Decimal

from finops_bot.models import AnomalyRecord, CostRecord, ThresholdConfig

logger = logging.getLogger(__name__)


def _log_structured(level: str, message: str, **kwargs) -> None:
    """Emit a structured JSON log entry at the given level."""
    log_entry = {"level": level, "component": "AnomalyDetector", "message": message, **kwargs}
    if level == "WARNING":
        logger.warning(json.dumps(log_entry))
    elif level == "INFO":
        logger.info(json.dumps(log_entry))
    elif level == "ERROR":
        logger.error(json.dumps(log_entry))


def calculate_moving_average(history: list[CostRecord], window_days: int) -> Decimal:
    """
    Calculate the arithmetic mean of cost_usd for the most recent ``window_days``
    records (sorted descending by date, then taking first ``window_days`` entries).

    Returns Decimal('0') when len(history) < window_days.
    """
    if len(history) < window_days:
        return Decimal("0")

    # Sort descending by date and take the most recent window_days records
    sorted_history = sorted(history, key=lambda r: r.date, reverse=True)
    subset = sorted_history[:window_days]

    total = sum((r.cost_usd for r in subset), Decimal("0"))
    return total / Decimal(len(subset))


def get_effective_threshold(
    config: ThresholdConfig, account_id: str, service_name: str
) -> float:
    """
    Return the most specific threshold available for the given account/service pair.

    Precedence (highest to lowest):
      1. per_account_service["{account_id}#{service_name}"]
      2. per_account[account_id]
      3. per_service[service_name]
      4. config.global_warning_pct
    """
    composite_key = f"{account_id}#{service_name}"

    if composite_key in config.per_account_service:
        return config.per_account_service[composite_key]

    if account_id in config.per_account:
        return config.per_account[account_id]

    if service_name in config.per_service:
        return config.per_service[service_name]

    return config.global_warning_pct


def _classify_severity(variation_pct: float) -> str:
    """
    Classify anomaly severity based on variation percentage:
      - WARNING:   threshold <= variation_pct < 50
      - CRITICAL:  50 <= variation_pct < 100
      - EMERGENCY: variation_pct >= 100
    """
    if variation_pct >= 100:
        return "EMERGENCY"
    if variation_pct >= 50:
        return "CRITICAL"
    return "WARNING"


def detect_anomalies(
    current_costs: list[CostRecord],
    history: dict[str, list[CostRecord]],
    config: ThresholdConfig,
) -> list[AnomalyRecord]:
    """
    Detect cost anomalies by comparing each current CostRecord against the 7-day
    moving average from historical data.

    ``history`` maps ``"account_id#service_name"`` to a list of historical CostRecords.

    Pipeline per CostRecord:
      1. Skip if (account_id, service_name) is in config.exceptions  → log suppression
      2. Skip if historical records < 7                               → log insufficient history
      3. Calculate MA7 and MA30 via calculate_moving_average
      4. Skip if MA7 == 0
      5. Compute variation_pct = float((cost_usd - MA7) / MA7 * 100)
      6. Resolve effective threshold via get_effective_threshold
      7. If variation_pct > threshold → classify severity → emit AnomalyRecord

    Returns a list of AnomalyRecord for all detected anomalies.
    """
    anomalies: list[AnomalyRecord] = []

    # Build a fast lookup set for exception pairs
    exception_set = {
        (rule.account_id, rule.service_name) for rule in config.exceptions
    }

    for record in current_costs:
        account_id = record.account_id
        service_name = record.service_name
        history_key = f"{account_id}#{service_name}"

        # Step 1 — check for configured exception (suppression)
        if (account_id, service_name) in exception_set:
            _log_structured(
                "WARNING",
                "Anomaly suppressed by exception rule",
                account_id=account_id,
                service_name=service_name,
                reference_date=record.date,
            )
            continue

        # Step 2 — require at least 7 historical records
        hist = history.get(history_key, [])
        if len(hist) < 7:
            _log_structured(
                "WARNING",
                "Insufficient historical data for anomaly detection",
                account_id=account_id,
                service_name=service_name,
                available_records=len(hist),
                required_records=7,
                reference_date=record.date,
            )
            continue

        # Step 3 — calculate moving averages
        ma7 = calculate_moving_average(hist, 7)
        ma30 = calculate_moving_average(hist, 30)

        # Step 4 — skip if MA7 is zero (would cause division by zero)
        if ma7 == Decimal("0"):
            continue

        # Step 5 — compute percentage variation relative to MA7
        variation_pct = float((record.cost_usd - ma7) / ma7 * 100)

        # Step 6 — resolve the effective threshold for this account/service
        threshold = get_effective_threshold(config, account_id, service_name)

        # Step 7 — emit AnomalyRecord only when variation exceeds the threshold
        if variation_pct > threshold:
            severity = _classify_severity(variation_pct)
            timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

            anomaly = AnomalyRecord(
                account_id=account_id,
                account_name=record.account_name,
                service_name=service_name,
                current_cost_usd=record.cost_usd,
                moving_avg_7d_usd=ma7,
                moving_avg_30d_usd=ma30,
                variation_pct=variation_pct,
                severity=severity,
                timestamp=timestamp,
                reference_date=record.date,
            )
            anomalies.append(anomaly)

    return anomalies
