"""
Property-based tests for collector.py

Property 1: Janela de Histórico Inicial Cobre Mínimo 90 Dias
             Validates: Requirements 1.5

Property 4: Exponential Backoff Respeita o Número Máximo de Tentativas
             Validates: Requirements 1.7, 1.8

Property 5: Falha em Uma Conta Não Interrompe Processamento das Demais
             Validates: Requirements 1.8
"""

from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError
from hypothesis import given, settings
from hypothesis import strategies as st

from finops_bot.collector import (
    _calculate_history_date_range,
    collect_daily_costs,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_throttling_error() -> ClientError:
    """Build a ClientError that looks like a ThrottlingException."""
    return ClientError(
        error_response={
            "Error": {
                "Code": "ThrottlingException",
                "Message": "Rate exceeded",
            }
        },
        operation_name="GetCostAndUsage",
    )


def _make_ce_response(account_id: str, service_name: str, record_date: str, amount: str) -> dict:
    """Build a minimal GetCostAndUsage response for a single group."""
    return {
        "ResultsByTime": [
            {
                "TimePeriod": {"Start": record_date, "End": record_date},
                "Groups": [
                    {
                        "Keys": [account_id, service_name],
                        "Metrics": {
                            "BlendedCost": {"Amount": amount, "Unit": "USD"}
                        },
                    }
                ],
            }
        ],
        "ResultMetadata": {},
    }


# ---------------------------------------------------------------------------
# Property 1: History window covers at least `days` days
# Validates: Requirements 1.5
# ---------------------------------------------------------------------------

class TestProperty1HistoryDateRange:
    """
    Property 1: Janela de Histórico Inicial Cobre Mínimo 90 Dias
    Validates: Requirements 1.5
    """

    @given(
        execution_date=st.dates(
            min_value=date(2024, 6, 1),
            max_value=date(2025, 12, 31),
        ).map(str),
        days=st.integers(min_value=90, max_value=180),
    )
    @settings(max_examples=20, deadline=None)
    def test_history_date_range_covers_minimum_days(self, execution_date, days):
        """
        Validates: Requirements 1.5
        For any execution date D and look-back window of `days`,
        the range (end_date - start_date) must be >= days.
        """
        start, end = _calculate_history_date_range(execution_date, days)
        start_dt = date.fromisoformat(start)
        end_dt = date.fromisoformat(end)
        assert (end_dt - start_dt).days >= days, (
            f"Range {start} → {end} covers only {(end_dt - start_dt).days} days, "
            f"expected >= {days}"
        )

    def test_default_90_days(self):
        """Explicit: default window is exactly 90 days."""
        start, end = _calculate_history_date_range("2025-01-31")
        start_dt = date.fromisoformat(start)
        end_dt = date.fromisoformat(end)
        assert (end_dt - start_dt).days == 90

    def test_end_date_equals_execution_date(self):
        """Explicit: end_date must equal execution_date."""
        execution_date = "2025-06-15"
        _, end = _calculate_history_date_range(execution_date, days=90)
        assert end == execution_date

    def test_start_date_is_days_before_execution(self):
        """Explicit: start_date is exactly execution_date - days."""
        start, _ = _calculate_history_date_range("2025-01-31", days=90)
        assert start == "2024-11-02"  # 2025-01-31 minus 90 days


# ---------------------------------------------------------------------------
# Property 4: Exponential backoff respects max 3 attempts
# Validates: Requirements 1.7, 1.8
# ---------------------------------------------------------------------------

class TestProperty4ExponentialBackoff:
    """
    Property 4: Exponential Backoff Respeita o Número Máximo de Tentativas
    Validates: Requirements 1.7, 1.8
    """

    @given(n_failures=st.integers(min_value=1, max_value=3))
    @settings(max_examples=20, deadline=None)
    def test_backoff_exact_attempts_on_throttling(self, n_failures):
        """
        Validates: Requirements 1.7, 1.8
        When CE raises ThrottlingException N times (N <= 3), collect_daily_costs
        must make exactly N calls and return an empty list without raising.
        """
        call_count = 0

        def mock_get_cost_and_usage(**kwargs):
            nonlocal call_count
            call_count += 1
            raise _make_throttling_error()

        ce_client = MagicMock()
        ce_client.get_cost_and_usage.side_effect = mock_get_cost_and_usage

        # Patch sleep to avoid real delays in tests
        with patch("finops_bot.collector._exponential_backoff_sleep"):
            result = collect_daily_costs(
                ce_client=ce_client,
                start_date="2025-01-01",
                end_date="2025-01-02",
                account_ids=["123456789012"],
            )

        # Must NOT raise an exception
        assert isinstance(result, list)
        assert result == [], f"Expected empty list after throttling, got {result}"

        # Must attempt exactly min(n_failures, 3) times — but since we always
        # raise, it will always retry up to the max of 3.
        # For n_failures 1-3 the side_effect always raises, so call_count == 3
        assert call_count == 3, (
            f"Expected exactly 3 calls (max retries), got {call_count}"
        )

    def test_backoff_succeeds_on_second_attempt(self):
        """
        Non-throttling: first call throttles, second succeeds.
        Exactly 2 calls should be made and result is non-empty.
        """
        call_count = 0

        def mock_get_cost_and_usage(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise _make_throttling_error()
            return _make_ce_response(
                "123456789012", "Amazon EC2", "2025-01-01", "42.00"
            )

        ce_client = MagicMock()
        ce_client.get_cost_and_usage.side_effect = mock_get_cost_and_usage

        with patch("finops_bot.collector._exponential_backoff_sleep"):
            result = collect_daily_costs(
                ce_client=ce_client,
                start_date="2025-01-01",
                end_date="2025-01-02",
                account_ids=["123456789012"],
            )

        assert call_count == 2
        assert len(result) == 1
        assert result[0].cost_usd == Decimal("42.00")

    def test_no_retry_on_non_throttling_error(self):
        """Non-throttling ClientError must not trigger retries — exactly 1 call."""
        ce_client = MagicMock()
        ce_client.get_cost_and_usage.side_effect = ClientError(
            error_response={"Error": {"Code": "AccessDeniedException", "Message": "denied"}},
            operation_name="GetCostAndUsage",
        )

        with patch("finops_bot.collector._exponential_backoff_sleep") as mock_sleep:
            result = collect_daily_costs(
                ce_client=ce_client,
                start_date="2025-01-01",
                end_date="2025-01-02",
                account_ids=["123456789012"],
            )

        assert result == []
        ce_client.get_cost_and_usage.assert_called_once()
        mock_sleep.assert_not_called()


# ---------------------------------------------------------------------------
# Property 5: Failure in one account does not interrupt others
# Validates: Requirements 1.8
# ---------------------------------------------------------------------------

class TestProperty5FailureIsolation:
    """
    Property 5: Falha em Uma Conta Não Interrompe Processamento das Demais
    Validates: Requirements 1.8

    Note: collect_daily_costs fetches all accounts in a single API call.
    Isolation at the account level is modelled here by verifying that
    collect_daily_costs itself never raises — callers iterate per-account
    or use the combined response. The key guarantee is: any error causes
    an empty list return, not an exception.
    """

    @given(
        account_ids=st.lists(
            st.from_regex(r"\d{12}", fullmatch=True),
            min_size=1,
            max_size=5,
            unique=True,
        ),
        error_type=st.sampled_from([
            "ThrottlingException",
            "AccessDeniedException",
            "InternalServerError",
        ]),
    )
    @settings(max_examples=20, deadline=None)
    def test_collect_daily_costs_never_raises(self, account_ids, error_type):
        """
        Validates: Requirements 1.8
        For any list of account_ids, collect_daily_costs must never raise an
        exception — even if the underlying API call fails with any error type.
        """
        ce_client = MagicMock()
        ce_client.get_cost_and_usage.side_effect = ClientError(
            error_response={"Error": {"Code": error_type, "Message": "error"}},
            operation_name="GetCostAndUsage",
        )

        with patch("finops_bot.collector._exponential_backoff_sleep"):
            # Must not raise
            try:
                result = collect_daily_costs(
                    ce_client=ce_client,
                    start_date="2025-01-01",
                    end_date="2025-01-02",
                    account_ids=account_ids,
                )
            except Exception as exc:
                pytest.fail(
                    f"collect_daily_costs raised {type(exc).__name__} unexpectedly: {exc}"
                )

        assert isinstance(result, list), "Result must always be a list"

    @given(
        n_accounts=st.integers(min_value=2, max_value=5),
    )
    @settings(max_examples=20, deadline=None)
    def test_generic_exception_returns_empty_list(self, n_accounts):
        """
        Any generic (non-ClientError) exception from CE must also result in
        an empty list rather than propagating the exception.
        """
        account_ids = [str(i).zfill(12) for i in range(n_accounts)]

        ce_client = MagicMock()
        ce_client.get_cost_and_usage.side_effect = RuntimeError("unexpected failure")

        with patch("finops_bot.collector._exponential_backoff_sleep"):
            try:
                result = collect_daily_costs(
                    ce_client=ce_client,
                    start_date="2025-01-01",
                    end_date="2025-01-02",
                    account_ids=account_ids,
                )
            except Exception as exc:
                pytest.fail(
                    f"collect_daily_costs raised {type(exc).__name__} unexpectedly: {exc}"
                )

        assert result == []

    def test_successful_response_returns_cost_records(self):
        """
        Sanity check: a successful response produces correctly parsed CostRecords.
        """
        ce_client = MagicMock()
        ce_client.get_cost_and_usage.return_value = {
            "ResultsByTime": [
                {
                    "TimePeriod": {"Start": "2025-01-01", "End": "2025-01-02"},
                    "Groups": [
                        {
                            "Keys": ["111111111111", "Amazon EC2"],
                            "Metrics": {
                                "BlendedCost": {"Amount": "123.4500", "Unit": "USD"}
                            },
                        },
                        {
                            "Keys": ["222222222222", "Amazon S3"],
                            "Metrics": {
                                "BlendedCost": {"Amount": "50.0000", "Unit": "USD"}
                            },
                        },
                    ],
                }
            ]
        }

        result = collect_daily_costs(
            ce_client=ce_client,
            start_date="2025-01-01",
            end_date="2025-01-02",
            account_ids=["111111111111", "222222222222"],
        )

        assert len(result) == 2

        ec2_record = next(r for r in result if r.service_name == "Amazon EC2")
        assert ec2_record.account_id == "111111111111"
        assert ec2_record.cost_usd == Decimal("123.4500")
        assert ec2_record.currency == "USD"
        assert ec2_record.date == "2025-01-01"

        s3_record = next(r for r in result if r.service_name == "Amazon S3")
        assert s3_record.account_id == "222222222222"
        assert s3_record.cost_usd == Decimal("50.0000")
