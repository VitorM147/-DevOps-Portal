"""
Handler — Lambda entrypoint and pipeline orchestration for FinOps Bot.

Determines execution type from event["execution_type"] ("DAILY" or "WEEKLY")
and orchestrates the full pipeline for each type.

DAILY pipeline:
  load_config → get_secret → assume_role → collect_daily_costs → put_cost_record
  (per account) → query_cost_history → detect_anomalies → send_alerts (if any)
  → publish_execution_metrics

WEEKLY pipeline:
  determine previous week range → query_cost_history → generate_weekly_report
  → put_weekly_report (S3) → send_alerts (report summary to Slack)

Returns:
  {"status": "ok"|"partial_failure", "anomalies": int, "errors": int}
"""

import json
import logging
import os
import traceback
from datetime import date, datetime, timedelta, timezone

import boto3

from finops_bot.alert_dispatcher import send_alerts, build_alert_block
from finops_bot.anomaly_detector import detect_anomalies
from finops_bot.collector import get_cost_explorer_client, collect_daily_costs
from finops_bot.config_loader import load_config
from finops_bot.history_store import put_cost_record, query_cost_history, put_weekly_report
from finops_bot.metrics import publish_execution_metrics, structured_log
from finops_bot.report_generator import generate_weekly_report

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants (from environment variables)
# ---------------------------------------------------------------------------

_CONFIG_BUCKET = os.environ.get("CONFIG_BUCKET", "finops-config")
_CONFIG_KEY = os.environ.get("CONFIG_KEY", "thresholds.json")
_DYNAMODB_TABLE = os.environ.get("DYNAMODB_TABLE", "finops-cost-history")
_REPORTS_BUCKET = os.environ.get("REPORTS_BUCKET", "finops-reports")
_COLLECTOR_ROLE_ARN = os.environ.get("COLLECTOR_ROLE_ARN", "")

# Slack secret name in Secrets Manager — never from env vars
_SLACK_SECRET_NAME = "finops-bot/slack-webhook-url"

# Timeout threshold: if less than 3 minutes remain (< 3 * 60 * 1000 ms),
# we have used more than 12 minutes of the 15-minute Lambda timeout.
_TIMEOUT_THRESHOLD_MS = 3 * 60 * 1000


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _log(level: str, message: str, **kwargs) -> None:
    """Emit a structured JSON log entry via MetricsPublisher format."""
    structured_log(level, "Handler", message, **kwargs)


def _is_timeout_imminent(context) -> bool:
    """
    Return True if the Lambda context has less than 3 minutes remaining,
    indicating that more than 12 minutes of the 15-minute timeout have elapsed.
    """
    try:
        remaining_ms = context.get_remaining_time_in_millis()
        return remaining_ms < _TIMEOUT_THRESHOLD_MS
    except Exception:
        return False


def _get_slack_webhook(secretsmanager_client) -> str:
    """
    Retrieve the Slack webhook URL from AWS Secrets Manager.

    Returns the URL string, or an empty string on failure (error is logged).
    Slack webhook must NEVER come from env vars or source code.
    """
    try:
        response = secretsmanager_client.get_secret_value(
            SecretId=_SLACK_SECRET_NAME
        )
        secret = response.get("SecretString", "")
        # Secret may be a raw URL string or a JSON object with a "url" key
        try:
            parsed = json.loads(secret)
            return parsed.get("url", secret)
        except (json.JSONDecodeError, AttributeError):
            return secret
    except Exception as exc:
        _log(
            "ERROR",
            "Failed to retrieve Slack webhook from Secrets Manager",
            secret_name=_SLACK_SECRET_NAME,
            error=str(exc),
        )
        return ""


def _previous_week_range() -> tuple:
    """
    Compute the date range for the previous calendar week (Mon–Sun).

    Returns (week_start, week_end) as YYYY-MM-DD strings.
    """
    today = date.today()
    # today.weekday(): Mon=0, Tue=1, ..., Sun=6
    # Last Sunday: today - (today.weekday() + 1) days
    last_sunday = today - timedelta(days=today.weekday() + 1)
    last_monday = last_sunday - timedelta(days=6)
    return last_monday.isoformat(), last_sunday.isoformat()


def _yesterday() -> str:
    """Return yesterday's date as YYYY-MM-DD."""
    return (date.today() - timedelta(days=1)).isoformat()


# ---------------------------------------------------------------------------
# DAILY pipeline
# ---------------------------------------------------------------------------

def _run_daily_pipeline(context) -> dict:
    """
    Execute the DAILY pipeline.

    Returns a dict with keys: anomalies (int), errors (int).
    """
    execution_start = datetime.now(timezone.utc)
    total_errors = 0
    all_current_costs = []
    history_map: dict = {}

    # -----------------------------------------------------------------------
    # Step 1: Load ThresholdConfig from S3
    # -----------------------------------------------------------------------
    s3_client = boto3.client("s3")
    config = load_config(s3_client, _CONFIG_BUCKET, _CONFIG_KEY)
    _log("INFO", "ThresholdConfig loaded", bucket=_CONFIG_BUCKET, key=_CONFIG_KEY)

    # -----------------------------------------------------------------------
    # Step 2: Get Slack webhook from Secrets Manager
    # -----------------------------------------------------------------------
    secretsmanager_client = boto3.client("secretsmanager")
    webhook_url = _get_slack_webhook(secretsmanager_client)
    if not webhook_url:
        _log("WARNING", "Slack webhook unavailable; alerts will be skipped")

    # -----------------------------------------------------------------------
    # Step 3: Assume collector role via STS → get Cost Explorer client
    # -----------------------------------------------------------------------
    sts_client = boto3.client("sts")
    try:
        ce_client = get_cost_explorer_client(sts_client, _COLLECTOR_ROLE_ARN)
        _log("INFO", "STS AssumeRole succeeded", role_arn=_COLLECTOR_ROLE_ARN)
    except Exception as exc:
        _log(
            "ERROR",
            "Failed to assume collector role; aborting DAILY pipeline",
            role_arn=_COLLECTOR_ROLE_ARN,
            error=str(exc),
        )
        return {"anomalies": 0, "errors": 1}

    # -----------------------------------------------------------------------
    # Step 4: Collect yesterday's costs for all accounts
    # -----------------------------------------------------------------------
    dynamodb_client = boto3.client("dynamodb")
    yesterday = _yesterday()
    # end_date for CE is exclusive, so we pass the day after yesterday (= today)
    today_str = date.today().isoformat()

    # We collect all accounts in a single API call (CE supports multiple account IDs)
    # account_ids=[] means "all accounts in the organization"
    _log("INFO", "Collecting daily costs", date=yesterday)
    try:
        daily_costs = collect_daily_costs(
            ce_client,
            start_date=yesterday,
            end_date=today_str,
            account_ids=[],  # collect all member accounts
        )
        _log("INFO", "Daily costs collected", record_count=len(daily_costs))
    except Exception as exc:
        _log("ERROR", "collect_daily_costs raised unexpectedly", error=str(exc))
        daily_costs = []
        total_errors += 1

    # -----------------------------------------------------------------------
    # Step 5: Persist each CostRecord to DynamoDB
    # -----------------------------------------------------------------------
    # Group records by account for per-account processing and timeout checks
    accounts_seen = set()
    for record in daily_costs:
        # Timeout check before each account's write burst
        if _is_timeout_imminent(context):
            _log(
                "WARNING",
                "Lambda timeout imminent (< 3 min remaining); stopping persistence loop",
                accounts_processed=len(accounts_seen),
            )
            break

        try:
            put_cost_record(dynamodb_client, _DYNAMODB_TABLE, record)
            all_current_costs.append(record)
            accounts_seen.add(record.account_id)
        except Exception as exc:
            _log(
                "ERROR",
                "Failed to persist CostRecord",
                account_id=record.account_id,
                service_name=record.service_name,
                date=record.date,
                error=str(exc),
            )
            total_errors += 1

    _log(
        "INFO",
        "Persistence complete",
        records_written=len(all_current_costs),
        accounts=len(accounts_seen),
    )

    # -----------------------------------------------------------------------
    # Step 6: Query last 30 days of history per account+service
    # -----------------------------------------------------------------------
    if _is_timeout_imminent(context):
        _log("WARNING", "Timeout imminent; skipping history query and anomaly detection")
        return {"anomalies": 0, "errors": total_errors}

    start_30d = (date.today() - timedelta(days=30)).isoformat()

    # Collect unique (account_id, service_name) pairs from today's costs
    pairs = {(r.account_id, r.service_name) for r in all_current_costs}
    _log("INFO", "Querying cost history", pairs=len(pairs), start=start_30d, end=yesterday)

    for account_id, service_name in pairs:
        if _is_timeout_imminent(context):
            _log("WARNING", "Timeout imminent; stopping history query loop")
            break
        try:
            hist = query_cost_history(
                dynamodb_client,
                _DYNAMODB_TABLE,
                account_id,
                service_name,
                start_30d,
                yesterday,
            )
            history_key = f"{account_id}#{service_name}"
            history_map[history_key] = hist
        except Exception as exc:
            _log(
                "ERROR",
                "Failed to query cost history",
                account_id=account_id,
                service_name=service_name,
                error=str(exc),
            )
            total_errors += 1

    # -----------------------------------------------------------------------
    # Step 7: Detect anomalies
    # -----------------------------------------------------------------------
    if _is_timeout_imminent(context):
        _log("WARNING", "Timeout imminent; skipping anomaly detection")
        return {"anomalies": 0, "errors": total_errors}

    try:
        anomalies = detect_anomalies(all_current_costs, history_map, config)
        _log("INFO", "Anomaly detection complete", anomalies_found=len(anomalies))
    except Exception as exc:
        _log("ERROR", "detect_anomalies raised unexpectedly", error=str(exc))
        anomalies = []
        total_errors += 1

    # -----------------------------------------------------------------------
    # Step 8: Send alerts if anomalies were detected
    # -----------------------------------------------------------------------
    alerts_sent = 0
    if anomalies and webhook_url:
        try:
            alert_result = send_alerts(webhook_url, anomalies)
            alerts_sent = alert_result.sent
            if alert_result.failed:
                _log(
                    "WARNING",
                    "Some alerts failed to send",
                    failed=alert_result.failed,
                    errors=alert_result.errors,
                )
        except Exception as exc:
            _log("ERROR", "send_alerts raised unexpectedly", error=str(exc))
            total_errors += 1
    elif anomalies and not webhook_url:
        _log(
            "WARNING",
            "Anomalies detected but Slack webhook unavailable; skipping alerts",
            anomalies_count=len(anomalies),
        )

    # -----------------------------------------------------------------------
    # Step 9: Publish execution metrics to CloudWatch
    # -----------------------------------------------------------------------
    execution_end = datetime.now(timezone.utc)
    duration_ms = int((execution_end - execution_start).total_seconds() * 1000)

    try:
        cw_client = boto3.client("cloudwatch")
        publish_execution_metrics(
            cw_client,
            anomalies_detected=len(anomalies),
            alerts_sent=alerts_sent,
            collection_errors=total_errors,
            execution_duration_ms=duration_ms,
        )
    except Exception as exc:
        _log("WARNING", "publish_execution_metrics raised unexpectedly", error=str(exc))

    return {"anomalies": len(anomalies), "errors": total_errors}


# ---------------------------------------------------------------------------
# WEEKLY pipeline
# ---------------------------------------------------------------------------

def _run_weekly_pipeline(context) -> dict:
    """
    Execute the WEEKLY pipeline.

    Returns a dict with keys: anomalies (int), errors (int).
    """
    total_errors = 0

    # -----------------------------------------------------------------------
    # Step 1: Determine previous week date range (last Mon–Sun)
    # -----------------------------------------------------------------------
    week_start, week_end = _previous_week_range()
    _log("INFO", "WEEKLY pipeline starting", week_start=week_start, week_end=week_end)

    # -----------------------------------------------------------------------
    # Step 2: Query DynamoDB for all records in the previous week range
    # -----------------------------------------------------------------------
    dynamodb_client = boto3.client("dynamodb")

    # For the weekly report we need all records; we do a broader query by
    # querying across a wide date range and letting generate_weekly_report filter.
    # Strategy: scan-like approach — query for a broader range that covers both
    # current and previous weeks (needed for week-over-week comparison).
    # We query 14 days back from week_end to get both weeks.
    two_weeks_start = (
        date.fromisoformat(week_start) - timedelta(days=7)
    ).isoformat()

    _log(
        "INFO",
        "Querying history for weekly report",
        range_start=two_weeks_start,
        range_end=week_end,
    )

    # We need to gather all (account_id, service_name) pairs first.
    # Since we don't have a GSI, we query with a scan-equivalent approach:
    # collect all pairs from the daily pipeline records stored in the last 14 days.
    # We use a targeted query: first query for records in the week range by
    # doing a DynamoDB Scan (acceptable for weekly frequency on small datasets),
    # or we collect from known pairs. Given the design, we'll scan the table
    # for the date range using a FilterExpression approach via Scan.
    all_history_records = []
    try:
        # Use DynamoDB Scan with a FilterExpression on the 'date' attribute
        # to retrieve all records within the 2-week window.
        paginator_kwargs = {
            "TableName": _DYNAMODB_TABLE,
            "FilterExpression": "#dt BETWEEN :start AND :end",
            "ExpressionAttributeNames": {"#dt": "date"},
            "ExpressionAttributeValues": {
                ":start": {"S": two_weeks_start},
                ":end": {"S": week_end},
            },
        }

        # DynamoDB Scan with pagination
        from finops_bot.history_store import _from_dynamodb_item
        from decimal import Decimal as _Decimal
        from finops_bot.models import CostRecord as _CostRecord

        last_evaluated_key = None
        scan_count = 0

        while True:
            if last_evaluated_key:
                paginator_kwargs["ExclusiveStartKey"] = last_evaluated_key

            response = dynamodb_client.scan(**paginator_kwargs)
            scan_count += 1

            for raw in response.get("Items", []):
                item = _from_dynamodb_item(raw)
                try:
                    record = _CostRecord(
                        account_id=item["account_id"],
                        account_name=item["account_name"],
                        service_name=item["service_name"],
                        date=item["date"],
                        cost_usd=_Decimal(item["cost_usd"]),
                        currency=item["currency"],
                        tags=item.get("tags", {}),
                        collected_at=item["collected_at"],
                    )
                    all_history_records.append(record)
                except Exception as exc:
                    _log(
                        "WARNING",
                        "Skipping malformed DynamoDB record during weekly scan",
                        error=str(exc),
                        item_keys=list(item.keys()),
                    )

            last_evaluated_key = response.get("LastEvaluatedKey")
            if not last_evaluated_key:
                break

            if _is_timeout_imminent(context):
                _log("WARNING", "Timeout imminent; stopping DynamoDB scan")
                break

        _log(
            "INFO",
            "DynamoDB scan complete for weekly report",
            records_found=len(all_history_records),
            scan_pages=scan_count,
        )

    except Exception as exc:
        _log(
            "ERROR",
            "Failed to scan DynamoDB for weekly report",
            error=str(exc),
        )
        total_errors += 1

    # -----------------------------------------------------------------------
    # Step 3: Generate weekly report
    # -----------------------------------------------------------------------
    if _is_timeout_imminent(context):
        _log("WARNING", "Timeout imminent; aborting WEEKLY pipeline")
        return {"anomalies": 0, "errors": total_errors}

    try:
        report = generate_weekly_report(all_history_records, week_start, week_end)
        _log(
            "INFO",
            "Weekly report generated",
            week_start=week_start,
            week_end=week_end,
            total_cost_usd=str(report.total_cost_usd),
        )
    except Exception as exc:
        _log("ERROR", "generate_weekly_report raised unexpectedly", error=str(exc))
        return {"anomalies": 0, "errors": total_errors + 1}

    # -----------------------------------------------------------------------
    # Step 4: Publish weekly report to S3
    # -----------------------------------------------------------------------
    s3_client = boto3.client("s3")
    try:
        s3_key = put_weekly_report(s3_client, _REPORTS_BUCKET, report)
        _log("INFO", "Weekly report published to S3", bucket=_REPORTS_BUCKET, key=s3_key)
    except Exception as exc:
        _log(
            "ERROR",
            "Failed to publish weekly report to S3",
            bucket=_REPORTS_BUCKET,
            error=str(exc),
        )
        total_errors += 1
        s3_key = None

    # -----------------------------------------------------------------------
    # Step 5: Send report summary to Slack
    # -----------------------------------------------------------------------
    secretsmanager_client = boto3.client("secretsmanager")
    webhook_url = _get_slack_webhook(secretsmanager_client)

    if webhook_url:
        try:
            summary_payload = _build_weekly_summary_payload(report, s3_key)
            import urllib.request

            payload_bytes = json.dumps(summary_payload).encode("utf-8")
            req = urllib.request.Request(
                webhook_url,
                data=payload_bytes,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as resp:
                status = resp.getcode()
                if status == 200:
                    _log("INFO", "Weekly summary sent to Slack")
                else:
                    _log(
                        "WARNING",
                        "Slack returned non-200 for weekly summary",
                        http_status=status,
                    )
        except Exception as exc:
            _log("WARNING", "Failed to send weekly summary to Slack", error=str(exc))
    else:
        _log("WARNING", "Slack webhook unavailable; weekly summary not sent")

    return {"anomalies": 0, "errors": total_errors}


def _build_weekly_summary_payload(report, s3_key: str) -> dict:
    """
    Build a Slack Block Kit payload summarising the weekly report.
    """
    variation_sign = "+" if report.variation_pct >= 0 else ""
    variation_str = f"{variation_sign}{report.variation_pct:.2f}%"

    blocks = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"📊 FinOps Weekly Report — {report.week_start} to {report.week_end}",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Total Cost (USD)*\n${report.total_cost_usd:,.2f}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Week-over-Week*\n{variation_str}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Previous Week (USD)*\n${report.previous_week_cost_usd:,.2f}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Report Date*\n{report.report_date}",
                },
            ],
        },
    ]

    # Top accounts section (up to 3 for brevity)
    if report.top_accounts:
        top3 = report.top_accounts[:3]
        accounts_text = "\n".join(
            f"{a.rank}. {a.account_name} — ${a.total_cost_usd:,.2f}"
            for a in top3
        )
        blocks.append({
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*🏆 Top Accounts*\n{accounts_text}",
            },
        })

    # S3 key reference
    if s3_key:
        blocks.append({
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"Full report stored at S3: `{s3_key}`",
                }
            ],
        })

    return {"blocks": blocks}


# ---------------------------------------------------------------------------
# Lambda entrypoint
# ---------------------------------------------------------------------------

def lambda_handler(event: dict, context) -> dict:
    """
    AWS Lambda entrypoint for the FinOps Bot.

    Parameters
    ----------
    event:
        EventBridge payload containing:
          - execution_type: "DAILY" | "WEEKLY"
    context:
        Lambda context object (provides get_remaining_time_in_millis()).

    Returns
    -------
    dict:
        {"status": "ok"|"partial_failure", "anomalies": int, "errors": int}
    """
    execution_type = event.get("execution_type", "DAILY").upper()

    _log(
        "INFO",
        "Lambda invocation started",
        execution_type=execution_type,
    )

    try:
        if execution_type == "DAILY":
            result = _run_daily_pipeline(context)
        elif execution_type == "WEEKLY":
            result = _run_weekly_pipeline(context)
        else:
            _log(
                "ERROR",
                "Unknown execution_type; defaulting to DAILY",
                execution_type=execution_type,
            )
            result = _run_daily_pipeline(context)

        status = "ok" if result["errors"] == 0 else "partial_failure"

        _log(
            "INFO",
            "Lambda invocation complete",
            execution_type=execution_type,
            status=status,
            anomalies=result["anomalies"],
            errors=result["errors"],
        )

        return {
            "status": status,
            "anomalies": result["anomalies"],
            "errors": result["errors"],
        }

    except Exception as exc:
        # Top-level catch: log full stack trace and return partial_failure
        full_traceback = traceback.format_exc()
        _log(
            "ERROR",
            "Unhandled exception in lambda_handler",
            execution_type=execution_type,
            error=str(exc),
            traceback=full_traceback,
        )
        return {
            "status": "partial_failure",
            "anomalies": 0,
            "errors": 1,
        }
