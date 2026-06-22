"""
Property-based tests for history_store.py

Property 2:  CostRecord Persistido Contém Todos os Campos Obrigatórios com Tipos Corretos
             Validates: Requirements 1.6, 5.1, 5.3

Property 3:  TTL do DynamoDB É Exatamente collected_at + 365 Dias
             Validates: Requirements 5.4

Property 19: S3 Key do Relatório Semanal Segue o Padrão de Prefixo Correto
             Validates: Requirements 4.7
"""

import json
import re
from datetime import datetime, timezone
from decimal import Decimal

import boto3
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from moto import mock_dynamodb, mock_s3

from finops_bot.history_store import put_cost_record, put_weekly_report, _compute_ttl
from finops_bot.models import (
    AccountSummary,
    CostRecord,
    OptimizationRecommendation,
    ServiceSummary,
    WeeklyReport,
)
from tests.conftest import cost_record_strategy

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_TABLE_NAME = "finops-cost-history"
_BUCKET_NAME = "finops-reports"
_REGION = "us-east-1"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _create_dynamodb_table(client):
    """Create the test DynamoDB table."""
    client.create_table(
        TableName=_TABLE_NAME,
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


def _create_s3_bucket(client):
    """Create the test S3 bucket."""
    client.create_bucket(Bucket=_BUCKET_NAME)


def _get_item(client, pk: str, sk: str) -> dict:
    """Retrieve a single DynamoDB item."""
    response = client.get_item(
        TableName=_TABLE_NAME,
        Key={"pk": {"S": pk}, "sk": {"S": sk}},
    )
    return response.get("Item", {})


def _make_weekly_report(report_date: str) -> WeeklyReport:
    """Build a minimal WeeklyReport for the given report_date."""
    return WeeklyReport(
        report_date=report_date,
        week_start="2025-01-06",
        week_end="2025-01-12",
        total_cost_usd=Decimal("45230.50"),
        previous_week_cost_usd=Decimal("42100.20"),
        variation_pct=7.43,
        top_accounts=[
            AccountSummary(
                account_id="111111111111",
                account_name="dpsp-digital-b2c-prd",
                total_cost_usd=Decimal("12500.00"),
                rank=1,
            )
        ],
        top_growing_services=[
            ServiceSummary(
                service_name="Amazon EC2",
                current_week_cost_usd=Decimal("8900.00"),
                previous_week_cost_usd=Decimal("5200.00"),
                growth_pct=71.15,
                rank=1,
            )
        ],
        optimization_recommendations=[
            OptimizationRecommendation(
                account_id="111111111111",
                resource_type="EC2",
                recommendation="Convert on-demand to Reserved Instances",
                estimated_savings_usd=Decimal("1200.00"),
            )
        ],
        generated_at="2025-01-13T12:00:00Z",
    )


# ---------------------------------------------------------------------------
# Property 2: CostRecord gravado contém todos os campos obrigatórios
# Validates: Requirements 1.6, 5.1, 5.3
# ---------------------------------------------------------------------------

class TestProperty2CostRecordFields:
    """
    Property 2: CostRecord Persistido Contém Todos os Campos Obrigatórios com Tipos Corretos
    Validates: Requirements 1.6, 5.1, 5.3
    """

    @given(record=cost_record_strategy())
    @settings(max_examples=20, deadline=None)
    def test_cost_record_fields(self, record):
        """
        **Validates: Requirements 1.6, 5.1, 5.3**
        For any CostRecord, after put_cost_record the DynamoDB item must contain
        all required fields: pk, sk, account_id, account_name, service_name,
        date, cost_usd (non-negative string), currency, tags, collected_at, ttl.
        """
        with mock_dynamodb():
            client = boto3.client("dynamodb", region_name=_REGION)
            _create_dynamodb_table(client)

            put_cost_record(client, _TABLE_NAME, record)

            expected_pk = f"{record.account_id}#{record.service_name}"
            item = _get_item(client, expected_pk, record.date)

            # --- pk (String) ---
            assert "pk" in item, "Item must contain 'pk'"
            assert item["pk"]["S"] == expected_pk

            # --- sk (String, YYYY-MM-DD) ---
            assert "sk" in item, "Item must contain 'sk'"
            assert item["sk"]["S"] == record.date

            # --- account_id ---
            assert "account_id" in item, "Item must contain 'account_id'"
            assert item["account_id"]["S"] == record.account_id

            # --- account_name ---
            assert "account_name" in item, "Item must contain 'account_name'"
            assert item["account_name"]["S"] == record.account_name

            # --- service_name ---
            assert "service_name" in item, "Item must contain 'service_name'"
            assert item["service_name"]["S"] == record.service_name

            # --- date ---
            assert "date" in item, "Item must contain 'date'"
            assert item["date"]["S"] == record.date

            # --- cost_usd: stored as string, value non-negative ---
            assert "cost_usd" in item, "Item must contain 'cost_usd'"
            cost_val = Decimal(item["cost_usd"]["S"])
            assert cost_val >= Decimal("0"), "cost_usd must be non-negative"
            assert cost_val == record.cost_usd

            # --- currency ---
            assert "currency" in item, "Item must contain 'currency'"
            assert item["currency"]["S"] == record.currency

            # --- tags (Map) ---
            assert "tags" in item, "Item must contain 'tags'"
            assert "M" in item["tags"], "tags must be stored as DynamoDB Map"

            # --- collected_at ---
            assert "collected_at" in item, "Item must contain 'collected_at'"
            assert item["collected_at"]["S"] == record.collected_at

            # --- ttl (Number, positive integer) ---
            assert "ttl" in item, "Item must contain 'ttl'"
            ttl_val = int(item["ttl"]["N"])
            assert ttl_val > 0, "ttl must be a positive integer"


# ---------------------------------------------------------------------------
# Property 3: TTL é exatamente collected_at + 365 dias
# Validates: Requirements 5.4
# ---------------------------------------------------------------------------

class TestProperty3TtlCorrectness:
    """
    Property 3: TTL do DynamoDB É Exatamente collected_at + 365 Dias
    Validates: Requirements 5.4
    """

    @given(record=cost_record_strategy())
    @settings(max_examples=20, deadline=None)
    def test_ttl_correctness(self, record):
        """
        **Validates: Requirements 5.4**
        For any CostRecord, _compute_ttl(collected_at) must equal
        int(unix(collected_at) + 365 * 86400).
        Tested without DynamoDB to keep it a pure unit test.
        """
        collected_at = record.collected_at

        ts_str = collected_at.rstrip("Z")
        dt = datetime.fromisoformat(ts_str).replace(tzinfo=timezone.utc)
        expected_ttl = int(dt.timestamp()) + 365 * 86400

        actual_ttl = _compute_ttl(collected_at)

        assert actual_ttl == expected_ttl, (
            f"TTL mismatch for collected_at={collected_at!r}: "
            f"expected {expected_ttl}, got {actual_ttl}"
        )

    @given(record=cost_record_strategy())
    @settings(max_examples=20, deadline=None)
    def test_ttl_stored_in_dynamodb_matches_formula(self, record):
        """
        **Validates: Requirements 5.4**
        The ttl stored in DynamoDB must equal int(unix(collected_at) + 365 * 86400).
        """
        with mock_dynamodb():
            client = boto3.client("dynamodb", region_name=_REGION)
            _create_dynamodb_table(client)

            put_cost_record(client, _TABLE_NAME, record)

            pk = f"{record.account_id}#{record.service_name}"
            item = _get_item(client, pk, record.date)

            assert "ttl" in item, "Item must contain 'ttl'"
            stored_ttl = int(item["ttl"]["N"])
            expected_ttl = _compute_ttl(record.collected_at)

            assert stored_ttl == expected_ttl, (
                f"Stored TTL {stored_ttl} != expected TTL {expected_ttl} "
                f"for collected_at={record.collected_at!r}"
            )


# ---------------------------------------------------------------------------
# Property 19: S3 key segue padrão reports/weekly/YYYY/MM/DD/report.json
# Validates: Requirements 4.7
# ---------------------------------------------------------------------------

class TestProperty19S3KeyPattern:
    """
    Property 19: S3 Key do Relatório Semanal Segue o Padrão de Prefixo Correto
    Validates: Requirements 4.7
    """

    @given(
        report_date=st.dates(
            min_value=__import__("datetime").date(2020, 1, 1),
            max_value=__import__("datetime").date(2030, 12, 31),
        ).map(str)
    )
    @settings(max_examples=20, deadline=None)
    def test_s3_key_pattern(self, report_date):
        """
        **Validates: Requirements 4.7**
        For any report_date, put_weekly_report must store the object with key
        reports/weekly/{YYYY}/{MM}/{DD}/report.json where YYYY/MM/DD
        correspond to the components of report_date.
        """
        with mock_s3():
            s3_client = boto3.client("s3", region_name=_REGION)
            _create_s3_bucket(s3_client)

            report = _make_weekly_report(report_date)
            key = put_weekly_report(s3_client, _BUCKET_NAME, report)

            year = report_date[:4]
            month = report_date[5:7]
            day = report_date[8:10]
            expected_key = f"reports/weekly/{year}/{month}/{day}/report.json"

            assert key == expected_key, (
                f"Returned key {key!r} != expected key {expected_key!r} "
                f"for report_date={report_date!r}"
            )

            objects = s3_client.list_objects_v2(Bucket=_BUCKET_NAME, Prefix="reports/weekly/")
            keys_in_bucket = [obj["Key"] for obj in objects.get("Contents", [])]
            assert expected_key in keys_in_bucket, (
                f"Expected key {expected_key!r} not found in bucket. "
                f"Found keys: {keys_in_bucket}"
            )

    @given(
        report_date=st.dates(
            min_value=__import__("datetime").date(2020, 1, 1),
            max_value=__import__("datetime").date(2030, 12, 31),
        ).map(str)
    )
    @settings(max_examples=20, deadline=None)
    def test_s3_key_matches_regex_pattern(self, report_date):
        """
        **Validates: Requirements 4.7**
        The returned S3 key must match ^reports/weekly/\\d{4}/\\d{2}/\\d{2}/report\\.json$.
        """
        with mock_s3():
            s3_client = boto3.client("s3", region_name=_REGION)
            _create_s3_bucket(s3_client)

            report = _make_weekly_report(report_date)
            key = put_weekly_report(s3_client, _BUCKET_NAME, report)

            pattern = r"^reports/weekly/\d{4}/\d{2}/\d{2}/report\.json$"
            assert re.match(pattern, key), (
                f"Key {key!r} does not match pattern {pattern!r} "
                f"for report_date={report_date!r}"
            )

    def test_s3_object_body_is_valid_json(self):
        """The stored S3 object must contain valid JSON."""
        with mock_s3():
            s3_client = boto3.client("s3", region_name=_REGION)
            _create_s3_bucket(s3_client)

            report = _make_weekly_report("2025-01-13")
            key = put_weekly_report(s3_client, _BUCKET_NAME, report)

            obj = s3_client.get_object(Bucket=_BUCKET_NAME, Key=key)
            body = obj["Body"].read().decode("utf-8")

            data = json.loads(body)
            assert data["report_date"] == "2025-01-13"
            assert data["total_cost_usd"] == "45230.50"
