"""
HistoryStore — persistence layer for DynamoDB and S3.

Functions:
  put_cost_record    — upsert a CostRecord into DynamoDB
  query_cost_history — query CostRecords for a PK + SK date range
  put_weekly_report  — upload a WeeklyReport as JSON to S3
"""

import json
import logging
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

from finops_bot.models import CostRecord, WeeklyReport

logger = logging.getLogger(__name__)

TABLE_NAME = "finops-cost-history"
REPORTS_BUCKET = "finops-reports"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _decimal_serializer(obj):
    """JSON serializer that converts Decimal to str."""
    if isinstance(obj, Decimal):
        return str(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


def _compute_ttl(collected_at: str) -> int:
    """
    Given an ISO 8601 UTC timestamp string (e.g. '2025-01-13T11:00:00Z'),
    return the Unix timestamp corresponding to collected_at + 365 days.
    """
    # Strip trailing 'Z' so fromisoformat works on Python < 3.11
    ts_str = collected_at.rstrip("Z")
    dt = datetime.fromisoformat(ts_str).replace(tzinfo=timezone.utc)
    return int(dt.timestamp()) + 365 * 86400


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def put_cost_record(dynamodb_client, table_name: str, record: CostRecord) -> None:
    """
    Upsert a CostRecord into DynamoDB.

    DynamoDB schema:
      PK  (pk)  : "{account_id}#{service_name}"
      SK  (sk)  : "{date}"  (YYYY-MM-DD)

    All monetary values are stored as strings to avoid DynamoDB / boto3
    Decimal-serialisation issues.
    """
    pk = f"{record.account_id}#{record.service_name}"
    sk = record.date
    ttl = _compute_ttl(record.collected_at)

    item = {
        "pk": pk,
        "sk": sk,
        "account_id": record.account_id,
        "account_name": record.account_name,
        "service_name": record.service_name,
        "date": record.date,
        "cost_usd": str(record.cost_usd),
        "currency": record.currency,
        "tags": record.tags,
        "collected_at": record.collected_at,
        "ttl": ttl,
    }

    dynamodb_client.put_item(
        TableName=table_name,
        Item=_to_dynamodb_item(item),
    )
    logger.debug("put_cost_record: pk=%s sk=%s ttl=%s", pk, sk, ttl)


def query_cost_history(
    dynamodb_client,
    table_name: str,
    account_id: str,
    service_name: str,
    start_date: str,
    end_date: str,
) -> list:
    """
    Query DynamoDB for CostRecords matching:
      PK  = "{account_id}#{service_name}"
      SK  BETWEEN start_date AND end_date  (both inclusive, YYYY-MM-DD strings)

    Returns a list of CostRecord instances with cost_usd as Decimal.
    """
    pk = f"{account_id}#{service_name}"

    response = dynamodb_client.query(
        TableName=table_name,
        KeyConditionExpression="pk = :pk AND sk BETWEEN :start AND :end",
        ExpressionAttributeValues={
            ":pk": {"S": pk},
            ":start": {"S": start_date},
            ":end": {"S": end_date},
        },
    )

    records = []
    for raw in response.get("Items", []):
        item = _from_dynamodb_item(raw)
        record = CostRecord(
            account_id=item["account_id"],
            account_name=item["account_name"],
            service_name=item["service_name"],
            date=item["date"],
            cost_usd=Decimal(item["cost_usd"]),
            currency=item["currency"],
            tags=item.get("tags", {}),
            collected_at=item["collected_at"],
        )
        records.append(record)

    return records


def put_weekly_report(s3_client, bucket: str, report: WeeklyReport) -> str:
    """
    Serialise a WeeklyReport to JSON and upload it to S3.

    Key format: reports/weekly/{YYYY}/{MM}/{DD}/report.json
    where YYYY/MM/DD are derived from report.report_date.

    Returns the S3 object key that was written.
    """
    year = report.report_date[:4]
    month = report.report_date[5:7]
    day = report.report_date[8:10]

    key = f"reports/weekly/{year}/{month}/{day}/report.json"

    # Convert the WeeklyReport dataclass to a plain dict for JSON serialisation
    payload = _weekly_report_to_dict(report)
    body = json.dumps(payload, default=_decimal_serializer, ensure_ascii=False)

    s3_client.put_object(
        Bucket=bucket,
        Key=key,
        Body=body.encode("utf-8"),
        ContentType="application/json",
    )

    logger.info("put_weekly_report: bucket=%s key=%s", bucket, key)
    return key


# ---------------------------------------------------------------------------
# DynamoDB low-level serialisation helpers
# ---------------------------------------------------------------------------

def _to_dynamodb_item(d: dict) -> dict:
    """
    Convert a plain Python dict to the DynamoDB low-level Item format.
    Supported types: str, int, Decimal, dict, list.
    """
    result = {}
    for k, v in d.items():
        result[k] = _encode_value(v)
    return result


def _encode_value(v):
    if isinstance(v, str):
        return {"S": v}
    if isinstance(v, bool):
        return {"BOOL": v}
    if isinstance(v, int):
        return {"N": str(v)}
    if isinstance(v, Decimal):
        return {"N": str(v)}
    if isinstance(v, float):
        return {"N": str(v)}
    if isinstance(v, dict):
        return {"M": {k: _encode_value(val) for k, val in v.items()}}
    if isinstance(v, list):
        return {"L": [_encode_value(i) for i in v]}
    if v is None:
        return {"NULL": True}
    # Fallback: convert to string
    return {"S": str(v)}


def _from_dynamodb_item(raw: dict) -> dict:
    """
    Convert a DynamoDB low-level Item dict back to a plain Python dict.
    """
    result = {}
    for k, typed_val in raw.items():
        result[k] = _decode_value(typed_val)
    return result


def _decode_value(typed_val: dict):
    if "S" in typed_val:
        return typed_val["S"]
    if "N" in typed_val:
        return typed_val["N"]   # Keep as string; caller converts to Decimal if needed
    if "BOOL" in typed_val:
        return typed_val["BOOL"]
    if "NULL" in typed_val:
        return None
    if "M" in typed_val:
        return {k: _decode_value(v) for k, v in typed_val["M"].items()}
    if "L" in typed_val:
        return [_decode_value(i) for i in typed_val["L"]]
    return None


# ---------------------------------------------------------------------------
# WeeklyReport serialisation helper
# ---------------------------------------------------------------------------

def _weekly_report_to_dict(report: WeeklyReport) -> dict:
    """Convert a WeeklyReport dataclass to a JSON-serialisable dict."""
    return {
        "report_date": report.report_date,
        "week_start": report.week_start,
        "week_end": report.week_end,
        "total_cost_usd": str(report.total_cost_usd),
        "previous_week_cost_usd": str(report.previous_week_cost_usd),
        "variation_pct": report.variation_pct,
        "top_accounts": [
            {
                "account_id": a.account_id,
                "account_name": a.account_name,
                "total_cost_usd": str(a.total_cost_usd),
                "rank": a.rank,
            }
            for a in report.top_accounts
        ],
        "top_growing_services": [
            {
                "service_name": s.service_name,
                "current_week_cost_usd": str(s.current_week_cost_usd),
                "previous_week_cost_usd": str(s.previous_week_cost_usd),
                "growth_pct": s.growth_pct,
                "rank": s.rank,
            }
            for s in report.top_growing_services
        ],
        "optimization_recommendations": [
            {
                "account_id": r.account_id,
                "resource_type": r.resource_type,
                "recommendation": r.recommendation,
                "estimated_savings_usd": str(r.estimated_savings_usd),
            }
            for r in report.optimization_recommendations
        ],
        "generated_at": report.generated_at,
    }
