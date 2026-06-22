"""
Collector — STS authentication and AWS Cost Explorer data collection.

Implements:
  - get_cost_explorer_client: assume an IAM role via STS and return a CE client
  - collect_daily_costs: fetch daily cost data with exponential backoff on throttling
  - collect_historical_costs: bootstrap 90 days of history in 30-day windows
  - _calculate_history_date_range: pure helper to compute start/end dates
  - _exponential_backoff_sleep: sleep with exponential backoff + jitter
"""

import json
import logging
import random
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import boto3
from botocore.exceptions import ClientError

from finops_bot.models import CostRecord

logger = logging.getLogger(__name__)

PAYER_ROLE_ARN = "arn:aws:iam::066375624226:role/FinOpsCollectorRole"


def _log_structured(level: str, message: str, **kwargs) -> None:
    """Emit a structured JSON log entry at the given level."""
    log_entry = {"level": level, "component": "Collector", "message": message, **kwargs}
    if level == "WARNING":
        logger.warning(json.dumps(log_entry))
    elif level == "INFO":
        logger.info(json.dumps(log_entry))
    elif level == "ERROR":
        logger.error(json.dumps(log_entry))


def get_cost_explorer_client(sts_client, role_arn: str, region: str = "us-east-1"):
    """
    Execute STS AssumeRole and return a boto3 client for Cost Explorer.

    Cost Explorer is a global service only available in us-east-1.

    Parameters
    ----------
    sts_client:
        A boto3 STS client used to perform the AssumeRole call.
    role_arn:
        ARN of the IAM role to assume (must have ce:GetCostAndUsage permission).
    region:
        AWS region for the CE endpoint — should always be us-east-1.

    Returns
    -------
    boto3 Cost Explorer client authenticated with temporary credentials.
    """
    response = sts_client.assume_role(
        RoleArn=role_arn,
        RoleSessionName="FinOpsCESession",
    )
    credentials = response["Credentials"]

    ce_client = boto3.client(
        "ce",
        region_name=region,
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretAccessKey"],
        aws_session_token=credentials["SessionToken"],
    )
    return ce_client


def _exponential_backoff_sleep(attempt: int) -> None:
    """
    Sleep for 2^attempt + random(0, 1) seconds.

    Used for retry with jitter to reduce thundering-herd on throttled API calls.

    Parameters
    ----------
    attempt:
        Zero-based attempt index (0 → sleep ~1s, 1 → sleep ~2s, 2 → sleep ~4s).
    """
    sleep_seconds = (2 ** attempt) + random.random()
    _log_structured(
        "WARNING",
        f"Exponential backoff sleep before retry",
        attempt=attempt,
        sleep_seconds=round(sleep_seconds, 3),
    )
    time.sleep(sleep_seconds)


def collect_daily_costs(
    ce_client,
    start_date: str,   # YYYY-MM-DD (inclusive)
    end_date: str,     # YYYY-MM-DD (exclusive)
    account_ids: list,
) -> list:
    """
    Call GetCostAndUsage with GroupBy of LINKED_ACCOUNT and SERVICE.

    Filters results to the provided account_ids.
    Applies exponential backoff with jitter on ThrottlingException (max 3 attempts).
    If all 3 attempts fail: logs error and returns an empty list (no exception raised).

    Parameters
    ----------
    ce_client:
        Boto3 Cost Explorer client.
    start_date:
        Start of the date range in YYYY-MM-DD format (inclusive).
    end_date:
        End of the date range in YYYY-MM-DD format (exclusive).
    account_ids:
        List of 12-digit AWS account ID strings to collect costs for.

    Returns
    -------
    list[CostRecord]
    """
    MAX_ATTEMPTS = 3
    last_error: Exception | None = None

    for attempt in range(MAX_ATTEMPTS):
        try:
            response = ce_client.get_cost_and_usage(
                TimePeriod={"Start": start_date, "End": end_date},
                Granularity="DAILY",
                Filter={
                    "Dimensions": {
                        "Key": "LINKED_ACCOUNT",
                        "Values": account_ids,
                    }
                },
                GroupBy=[
                    {"Type": "DIMENSION", "Key": "LINKED_ACCOUNT"},
                    {"Type": "DIMENSION", "Key": "SERVICE"},
                ],
                Metrics=["BlendedCost"],
            )

            records: list[CostRecord] = []
            collected_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

            for time_period in response.get("ResultsByTime", []):
                record_date = time_period["TimePeriod"]["Start"]
                for group in time_period.get("Groups", []):
                    keys = group["Keys"]
                    # Keys[0] = account_id, Keys[1] = service_name
                    account_id = keys[0]
                    service_name = keys[1]

                    # Filter to requested accounts only
                    if account_ids and account_id not in account_ids:
                        continue

                    amount_str = (
                        group.get("Metrics", {})
                        .get("BlendedCost", {})
                        .get("Amount", "0")
                    )
                    cost_usd = Decimal(amount_str)

                    record = CostRecord(
                        account_id=account_id,
                        account_name=account_id,  # CE doesn't return account names
                        service_name=service_name,
                        date=record_date,
                        cost_usd=cost_usd,
                        currency="USD",
                        tags={},
                        collected_at=collected_at,
                    )
                    records.append(record)

            return records

        except ClientError as exc:
            error_code = exc.response["Error"]["Code"]
            if error_code in ("ThrottlingException", "Throttling", "RequestLimitExceeded"):
                last_error = exc
                _log_structured(
                    "WARNING",
                    "Cost Explorer throttling; will retry with backoff",
                    attempt=attempt + 1,
                    max_attempts=MAX_ATTEMPTS,
                    error_code=error_code,
                    start_date=start_date,
                    end_date=end_date,
                )
                if attempt < MAX_ATTEMPTS - 1:
                    _exponential_backoff_sleep(attempt)
                # On last attempt fall through to log and return []
            else:
                # Non-throttling error: log and return empty immediately
                _log_structured(
                    "ERROR",
                    "Unexpected ClientError from Cost Explorer",
                    error_code=error_code,
                    error_message=str(exc),
                    start_date=start_date,
                    end_date=end_date,
                )
                return []

        except Exception as exc:
            _log_structured(
                "ERROR",
                "Unexpected error collecting daily costs",
                error_message=str(exc),
                start_date=start_date,
                end_date=end_date,
            )
            return []

    # All MAX_ATTEMPTS exhausted due to throttling
    _log_structured(
        "ERROR",
        "Cost Explorer throttling persisted after max retries; giving up",
        max_attempts=MAX_ATTEMPTS,
        last_error=str(last_error),
        start_date=start_date,
        end_date=end_date,
    )
    return []


def collect_historical_costs(
    ce_client,
    days: int = 90,
    account_ids: list = None,
) -> list:
    """
    Collect ``days`` days of cost history starting from yesterday, in 30-day windows.

    Cost Explorer works best with smaller windows (≤ 30 days); chunking also
    keeps individual API calls within the 400-day hard limit.

    Parameters
    ----------
    ce_client:
        Boto3 Cost Explorer client.
    days:
        Number of calendar days to look back (default: 90).
    account_ids:
        Optional list of account IDs to filter. If None, collects all accounts.

    Returns
    -------
    list[CostRecord] — combined records from all windows.
    """
    if account_ids is None:
        account_ids = []

    today = date.today()
    # history ends at yesterday (today is exclusive end → use today as end = yesterday inclusive)
    end_date = today
    start_date = today - timedelta(days=days)

    all_records: list[CostRecord] = []
    window_size = 30

    current_start = start_date
    while current_start < end_date:
        current_end = min(current_start + timedelta(days=window_size), end_date)

        _log_structured(
            "INFO",
            "Collecting historical cost window",
            window_start=current_start.isoformat(),
            window_end=current_end.isoformat(),
            days_remaining=int((end_date - current_start).days),
        )

        window_records = collect_daily_costs(
            ce_client,
            start_date=current_start.isoformat(),
            end_date=current_end.isoformat(),
            account_ids=account_ids,
        )
        all_records.extend(window_records)

        current_start = current_end

    return all_records


def _calculate_history_date_range(execution_date: str, days: int = 90):
    """
    Pure function: given an execution date and a look-back window, return the
    (start_date, end_date) strings for a Cost Explorer query.

    Parameters
    ----------
    execution_date:
        Reference date in YYYY-MM-DD format. Represents "today" in the pipeline.
    days:
        Number of days to look back (default: 90).

    Returns
    -------
    (start_date, end_date) as YYYY-MM-DD strings where:
      - end_date   == execution_date
      - start_date == execution_date - days

    Guarantees: end_date - start_date >= days.

    This function is intentionally pure (no I/O) to facilitate property testing.
    """
    exec_dt = date.fromisoformat(execution_date)
    start_dt = exec_dt - timedelta(days=days)
    return start_dt.isoformat(), exec_dt.isoformat()
