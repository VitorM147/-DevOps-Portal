"""
Property-based tests for anomaly_detector.py

Property 6:  Cálculo de Média Móvel É Aritmeticamente Correto
             Validates: Requirements 2.1, 2.7

Property 7:  Detecção de Anomalia É Determinística e Matematicamente Correta
             Validates: Requirements 2.2

Property 8:  Resolução de Threshold Segue a Hierarquia de Precedência
             Validates: Requirements 2.3

Property 9:  Classificação de Severidade Respeita os Intervalos Definidos
             Validates: Requirements 2.4

Property 10: Anomalia de Conta+Serviço em Lista de Exceções É Sempre Suprimida
             Validates: Requirements 2.6

Property 11: AnomalyRecord Retornado Contém Todos os Campos Obrigatórios
             Validates: Requirements 2.8
"""

import re
from decimal import Decimal
from datetime import date, timedelta

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from finops_bot.anomaly_detector import (
    _classify_severity,
    calculate_moving_average,
    detect_anomalies,
    get_effective_threshold,
)
from finops_bot.models import AnomalyRecord, CostRecord, ExceptionRule, ThresholdConfig

# ---------------------------------------------------------------------------
# Re-use the shared strategies from conftest when possible, but also define
# local ones for specific test scenarios.
# ---------------------------------------------------------------------------

from finops_bot.tests.conftest import cost_record_strategy, threshold_config_strategy


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_record(account_id: str, service_name: str, date_str: str, cost: Decimal) -> CostRecord:
    return CostRecord(
        account_id=account_id,
        account_name="test-account",
        service_name=service_name,
        date=date_str,
        cost_usd=cost,
        currency="USD",
        tags={},
        collected_at="2025-01-01T00:00:00Z",
    )


def _make_history(
    account_id: str,
    service_name: str,
    n_days: int,
    base_cost: Decimal = Decimal("100.00"),
    start_date: date = date(2025, 1, 1),
) -> list:
    """Generate n_days CostRecords going backwards from start_date."""
    records = []
    for i in range(n_days):
        d = (start_date - timedelta(days=i + 1)).isoformat()
        records.append(_make_record(account_id, service_name, d, base_cost))
    return records


# ---------------------------------------------------------------------------
# Property 6: Moving average is arithmetically correct
# Validates: Requirements 2.1, 2.7
# ---------------------------------------------------------------------------

class TestProperty6MovingAverageCorrectness:
    """
    Property 6: Cálculo de Média Móvel É Aritmeticamente Correto
    Validates: Requirements 2.1, 2.7
    """

    @given(records=st.lists(cost_record_strategy(), min_size=1, max_size=60))
    @settings(max_examples=20, deadline=None)
    def test_moving_average_correctness(self, records):
        """
        For window=7 and window=30:
        - If len(records) >= window: result must be the arithmetic mean of the
          window most recent records sorted by date descending.
        - If len(records) < window: must return Decimal('0').
        """
        for window in (7, 30):
            result = calculate_moving_average(records, window)

            if len(records) < window:
                assert result == Decimal("0"), (
                    f"Expected Decimal('0') for {len(records)} records < window {window}, "
                    f"got {result}"
                )
            else:
                # Compute expected: sort descending by date, take first `window`
                sorted_recs = sorted(records, key=lambda r: r.date, reverse=True)
                subset = sorted_recs[:window]
                expected = sum((r.cost_usd for r in subset), Decimal("0")) / Decimal(window)

                # Allow for trivial Decimal precision differences; use exact comparison
                assert result == expected, (
                    f"MA{window} mismatch: expected {expected}, got {result} "
                    f"(window={window}, n_records={len(records)})"
                )

    def test_moving_average_returns_zero_when_insufficient(self):
        """Explicit: 3 records, window=7 → Decimal('0')."""
        records = [
            _make_record("123456789012", "Amazon EC2", "2025-01-01", Decimal("100")),
            _make_record("123456789012", "Amazon EC2", "2025-01-02", Decimal("200")),
            _make_record("123456789012", "Amazon EC2", "2025-01-03", Decimal("300")),
        ]
        assert calculate_moving_average(records, 7) == Decimal("0")

    def test_moving_average_uses_most_recent_window(self):
        """Explicit: 10 records, window=7 → mean of the 7 most recent dates."""
        base_date = date(2025, 1, 10)
        records = []
        for i in range(10):
            d = (base_date - timedelta(days=i)).isoformat()
            # Costs are 1, 2, ..., 10 (oldest → cheapest)
            records.append(_make_record("123456789012", "Amazon EC2", d, Decimal(str(i + 1))))

        result = calculate_moving_average(records, 7)
        # Most recent 7 by date: days 10,9,8,7,6,5,4 → costs 1,2,3,4,5,6,7
        # (remember: cost = index+1 = (base_date - days_back) index → 10-0=10 → cost=1 etc.)
        # sorted descending by date: costs are 1,2,3,4,5,6,7 → sum=28 / 7 = 4
        # Wait: day 10 = i=0 → cost=1; day 9 = i=1 → cost=2; ... day 4 = i=6 → cost=7
        expected = Decimal(str(sum(range(1, 8)))) / Decimal("7")  # 28/7 = 4
        assert result == expected


# ---------------------------------------------------------------------------
# Property 7: Anomaly detection is deterministic and mathematically correct
# Validates: Requirements 2.2
# ---------------------------------------------------------------------------

class TestProperty7AnomalyDetectionBiconditional:
    """
    Property 7: Detecção de Anomalia É Determinística e Matematicamente Correta
    Validates: Requirements 2.2

    Tests the biconditional: anomaly detected ↔ variation_pct > threshold
    using detect_anomalies directly with controlled history.
    """

    @given(
        cost_usd=st.decimals(
            min_value=Decimal("0.01"),
            max_value=Decimal("100000"),
            places=4,
            allow_nan=False,
            allow_infinity=False,
        ),
        ma7=st.decimals(
            min_value=Decimal("0.01"),
            max_value=Decimal("100000"),
            places=4,
            allow_nan=False,
            allow_infinity=False,
        ),
        threshold=st.floats(
            min_value=1.0,
            max_value=200.0,
            allow_nan=False,
            allow_infinity=False,
        ),
    )
    @settings(max_examples=20, deadline=None)
    def test_anomaly_detection_biconditional(self, cost_usd, ma7, threshold):
        """
        Validates: Requirements 2.2
        For any (cost_usd, ma7>0, threshold), the detector must produce an
        anomaly if and only if (cost_usd - ma7) / ma7 * 100 > threshold.
        """
        account_id = "123456789012"
        service_name = "Amazon EC2"

        # Build a controlled config with only the global threshold
        config = ThresholdConfig(
            global_warning_pct=threshold,
            global_critical_pct=50.0,
            global_emergency_pct=100.0,
            per_account={},
            per_service={},
            per_account_service={},
            exceptions=[],
        )

        # Build exactly 7 historical records, each with cost = ma7
        # so that calculate_moving_average(history, 7) == ma7 exactly.
        history_records = []
        for i in range(7):
            d = (date(2025, 1, 7) - timedelta(days=i + 1)).isoformat()
            history_records.append(_make_record(account_id, service_name, d, ma7))

        current_record = _make_record(account_id, service_name, "2025-01-07", cost_usd)
        history_key = f"{account_id}#{service_name}"

        anomalies = detect_anomalies(
            current_costs=[current_record],
            history={history_key: history_records},
            config=config,
        )

        # Compute expected variation
        variation_pct = float((cost_usd - ma7) / ma7 * 100)
        should_be_anomaly = variation_pct > threshold

        if should_be_anomaly:
            assert len(anomalies) == 1, (
                f"Expected 1 anomaly for variation={variation_pct:.2f} > threshold={threshold}, "
                f"got {len(anomalies)}"
            )
            assert abs(anomalies[0].variation_pct - variation_pct) < 1e-6, (
                f"variation_pct mismatch: expected {variation_pct}, got {anomalies[0].variation_pct}"
            )
        else:
            assert len(anomalies) == 0, (
                f"Expected 0 anomalies for variation={variation_pct:.2f} <= threshold={threshold}, "
                f"got {len(anomalies)}"
            )


# ---------------------------------------------------------------------------
# Property 8: Threshold resolution follows the hierarchy
# Validates: Requirements 2.3
# ---------------------------------------------------------------------------

class TestProperty8ThresholdHierarchy:
    """
    Property 8: Resolução de Threshold Segue a Hierarquia de Precedência
    Validates: Requirements 2.3
    """

    @given(
        config=threshold_config_strategy(),
        account_id=st.from_regex(r"\d{12}", fullmatch=True),
        service_name=st.sampled_from(
            ["Amazon EC2", "Amazon S3", "Amazon RDS", "AWS Lambda"]
        ),
    )
    @settings(max_examples=20, deadline=None)
    def test_threshold_hierarchy(self, config, account_id, service_name):
        """
        Validates: Requirements 2.3
        get_effective_threshold must return the most specific value:
          per_account_service > per_account > per_service > global_warning_pct
        """
        composite_key = f"{account_id}#{service_name}"
        result = get_effective_threshold(config, account_id, service_name)

        if composite_key in config.per_account_service:
            assert result == config.per_account_service[composite_key], (
                f"Expected per_account_service[{composite_key!r}]="
                f"{config.per_account_service[composite_key]}, got {result}"
            )
        elif account_id in config.per_account:
            assert result == config.per_account[account_id], (
                f"Expected per_account[{account_id!r}]={config.per_account[account_id]}, "
                f"got {result}"
            )
        elif service_name in config.per_service:
            assert result == config.per_service[service_name], (
                f"Expected per_service[{service_name!r}]={config.per_service[service_name]}, "
                f"got {result}"
            )
        else:
            assert result == config.global_warning_pct, (
                f"Expected global_warning_pct={config.global_warning_pct}, got {result}"
            )

    def test_per_account_service_beats_all(self):
        """Explicit: per_account_service wins over all other levels."""
        config = ThresholdConfig(
            global_warning_pct=20.0,
            per_account={"123456789012": 30.0},
            per_service={"Amazon EC2": 25.0},
            per_account_service={"123456789012#Amazon EC2": 10.0},
        )
        result = get_effective_threshold(config, "123456789012", "Amazon EC2")
        assert result == 10.0

    def test_per_account_beats_per_service_and_global(self):
        """Explicit: per_account wins when no per_account_service key."""
        config = ThresholdConfig(
            global_warning_pct=20.0,
            per_account={"123456789012": 30.0},
            per_service={"Amazon EC2": 25.0},
            per_account_service={},
        )
        result = get_effective_threshold(config, "123456789012", "Amazon EC2")
        assert result == 30.0

    def test_per_service_beats_global(self):
        """Explicit: per_service wins when no per_account_service or per_account key."""
        config = ThresholdConfig(
            global_warning_pct=20.0,
            per_account={},
            per_service={"Amazon EC2": 25.0},
            per_account_service={},
        )
        result = get_effective_threshold(config, "123456789012", "Amazon EC2")
        assert result == 25.0

    def test_global_is_fallback(self):
        """Explicit: global_warning_pct is used when no specific threshold exists."""
        config = ThresholdConfig(global_warning_pct=20.0)
        result = get_effective_threshold(config, "123456789012", "Amazon EC2")
        assert result == 20.0


# ---------------------------------------------------------------------------
# Property 9: Severity classification respects defined intervals
# Validates: Requirements 2.4
# ---------------------------------------------------------------------------

class TestProperty9SeverityClassification:
    """
    Property 9: Classificação de Severidade Respeita os Intervalos Definidos
    Validates: Requirements 2.4
    """

    @given(
        variation=st.floats(
            min_value=20.0,
            max_value=500.0,
            allow_nan=False,
            allow_infinity=False,
        )
    )
    @settings(max_examples=20, deadline=None)
    def test_severity_classification(self, variation):
        """
        Validates: Requirements 2.4
        - 20 <= v < 50  → WARNING
        - 50 <= v < 100 → CRITICAL
        - v >= 100      → EMERGENCY
        """
        result = _classify_severity(variation)

        if variation >= 100.0:
            assert result == "EMERGENCY", (
                f"Expected EMERGENCY for variation={variation}, got {result}"
            )
        elif variation >= 50.0:
            assert result == "CRITICAL", (
                f"Expected CRITICAL for variation={variation}, got {result}"
            )
        else:
            assert result == "WARNING", (
                f"Expected WARNING for variation={variation}, got {result}"
            )

    def test_boundary_50_is_critical(self):
        assert _classify_severity(50.0) == "CRITICAL"

    def test_boundary_100_is_emergency(self):
        assert _classify_severity(100.0) == "EMERGENCY"

    def test_just_below_50_is_warning(self):
        assert _classify_severity(49.99) == "WARNING"

    def test_just_below_100_is_critical(self):
        assert _classify_severity(99.99) == "CRITICAL"


# ---------------------------------------------------------------------------
# Property 10: Exception suppression — no AnomalyRecord for excepted pairs
# Validates: Requirements 2.6
# ---------------------------------------------------------------------------

class TestProperty10ExceptionSuppression:
    """
    Property 10: Anomalia de Conta+Serviço em Lista de Exceções É Sempre Suprimida
    Validates: Requirements 2.6
    """

    @given(
        records=st.lists(cost_record_strategy(), min_size=1, max_size=10),
        base_config=threshold_config_strategy(),
    )
    @settings(max_examples=20, deadline=None)
    def test_exception_suppression(self, records, base_config):
        """
        Validates: Requirements 2.6
        When all (account_id, service_name) pairs from current_costs are in
        config.exceptions, detect_anomalies must return an empty list regardless
        of the cost magnitude.
        """
        # Build exception rules for every (account_id, service_name) in records
        exception_rules = [
            ExceptionRule(
                account_id=r.account_id,
                service_name=r.service_name,
                reason="test suppression",
            )
            for r in records
        ]

        # Replace exceptions in the config
        config = ThresholdConfig(
            global_warning_pct=base_config.global_warning_pct,
            global_critical_pct=base_config.global_critical_pct,
            global_emergency_pct=base_config.global_emergency_pct,
            per_account=base_config.per_account,
            per_service=base_config.per_service,
            per_account_service=base_config.per_account_service,
            exceptions=exception_rules,
        )

        # Provide generous history so suppression — not insufficient history — is tested
        history = {}
        for r in records:
            key = f"{r.account_id}#{r.service_name}"
            if key not in history:
                history[key] = _make_history(
                    r.account_id, r.service_name, n_days=30,
                    base_cost=Decimal("1.00"),
                    start_date=date.fromisoformat(r.date) if r.date else date(2025, 1, 1),
                )

        anomalies = detect_anomalies(
            current_costs=records,
            history=history,
            config=config,
        )

        assert anomalies == [], (
            f"Expected empty anomaly list when all records are in exceptions, "
            f"got {len(anomalies)} anomalies"
        )


# ---------------------------------------------------------------------------
# Property 11: AnomalyRecord contains all required fields
# Validates: Requirements 2.8
# ---------------------------------------------------------------------------

_ISO_8601_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SEVERITIES = {"WARNING", "CRITICAL", "EMERGENCY"}


class TestProperty11AnomalyRecordFields:
    """
    Property 11: AnomalyRecord Retornado Contém Todos os Campos Obrigatórios
    Validates: Requirements 2.8
    """

    @given(
        cost_multiplier=st.decimals(
            min_value=Decimal("2.0"),
            max_value=Decimal("10.0"),
            places=2,
            allow_nan=False,
            allow_infinity=False,
        ),
        base_cost=st.decimals(
            min_value=Decimal("10.00"),
            max_value=Decimal("1000.00"),
            places=2,
            allow_nan=False,
            allow_infinity=False,
        ),
        account_id=st.from_regex(r"\d{12}", fullmatch=True),
        service_name=st.sampled_from(
            ["Amazon EC2", "Amazon S3", "Amazon RDS", "AWS Lambda"]
        ),
    )
    @settings(max_examples=20, deadline=None)
    def test_anomaly_record_fields(
        self, cost_multiplier, base_cost, account_id, service_name
    ):
        """
        Validates: Requirements 2.8
        For CostRecords with >= 7 days of history that exceed the threshold,
        every AnomalyRecord must have all required non-null fields with correct types.
        """
        # current cost is well above baseline to guarantee anomaly
        current_cost = base_cost * cost_multiplier

        # Build 30 days of history so both MA7 and MA30 are calculable
        history_records = _make_history(
            account_id, service_name, n_days=30,
            base_cost=base_cost,
            start_date=date(2025, 2, 1),
        )

        current_record = _make_record(account_id, service_name, "2025-02-01", current_cost)
        history_key = f"{account_id}#{service_name}"

        # Use a very low threshold (1%) so the anomaly is always triggered
        config = ThresholdConfig(global_warning_pct=1.0)

        anomalies = detect_anomalies(
            current_costs=[current_record],
            history={history_key: history_records},
            config=config,
        )

        # With cost_multiplier >= 2 and threshold=1%, there must be exactly 1 anomaly
        assert len(anomalies) == 1, (
            f"Expected 1 anomaly (cost={current_cost}, base={base_cost}, "
            f"multiplier={cost_multiplier}), got {len(anomalies)}"
        )

        anomaly = anomalies[0]

        # Verify all required non-null fields and types
        assert anomaly.account_id is not None and isinstance(anomaly.account_id, str)
        assert anomaly.account_name is not None and isinstance(anomaly.account_name, str)
        assert anomaly.service_name is not None and isinstance(anomaly.service_name, str)

        assert anomaly.current_cost_usd is not None
        assert isinstance(anomaly.current_cost_usd, Decimal)
        assert anomaly.current_cost_usd > Decimal("0")

        assert anomaly.moving_avg_7d_usd is not None
        assert isinstance(anomaly.moving_avg_7d_usd, Decimal)
        assert anomaly.moving_avg_7d_usd > Decimal("0")

        assert anomaly.moving_avg_30d_usd is not None
        assert isinstance(anomaly.moving_avg_30d_usd, Decimal)

        assert anomaly.variation_pct is not None
        assert isinstance(anomaly.variation_pct, float)

        assert anomaly.severity in _SEVERITIES, (
            f"severity must be one of {_SEVERITIES}, got {anomaly.severity!r}"
        )

        assert anomaly.timestamp is not None
        assert _ISO_8601_UTC_RE.match(anomaly.timestamp), (
            f"timestamp must match ISO 8601 UTC format, got {anomaly.timestamp!r}"
        )

        assert anomaly.reference_date is not None
        assert _DATE_RE.match(anomaly.reference_date), (
            f"reference_date must be YYYY-MM-DD, got {anomaly.reference_date!r}"
        )

        # Verify correct field values
        assert anomaly.account_id == account_id
        assert anomaly.service_name == service_name
        assert anomaly.current_cost_usd == current_cost
        assert anomaly.reference_date == "2025-02-01"
