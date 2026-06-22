"""
Property-based tests for config_loader.py

Property 20: load_config com Entrada Inválida Retorna Sempre os Valores Padrão
  Validates: Requirements 7.2, 7.5

Property 21: load_config com Entrada Válida Preserva Todos os Valores Configurados
  Validates: Requirements 7.1, 7.3
"""

import json
import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st
import boto3
from moto import mock_s3

from finops_bot.config_loader import load_config
from finops_bot.models import ThresholdConfig

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

BUCKET = "finops-config"
KEY = "thresholds.json"

DEFAULT_WARNING = 20.0
DEFAULT_CRITICAL = 50.0
DEFAULT_EMERGENCY = 100.0


def _make_s3_client_with_object(body: bytes):
    """
    Create a real (moto-mocked) S3 client that has BUCKET/KEY populated with `body`.
    Must be called inside an active @mock_s3 context.
    """
    client = boto3.client("s3", region_name="us-east-1")
    client.create_bucket(Bucket=BUCKET)
    client.put_object(Bucket=BUCKET, Key=KEY, Body=body)
    return client


def _make_s3_client_empty():
    """
    Create a real (moto-mocked) S3 client where BUCKET exists but KEY is absent.
    Must be called inside an active @mock_s3 context.
    """
    client = boto3.client("s3", region_name="us-east-1")
    client.create_bucket(Bucket=BUCKET)
    # Do NOT put the key — simulates NoSuchKey
    return client


def _assert_defaults(config: ThresholdConfig) -> None:
    assert config.global_warning_pct == DEFAULT_WARNING
    assert config.global_critical_pct == DEFAULT_CRITICAL
    assert config.global_emergency_pct == DEFAULT_EMERGENCY


# ---------------------------------------------------------------------------
# Strategies for Property 20 (invalid inputs)
# ---------------------------------------------------------------------------

# Random bytes that are almost certainly not valid JSON
random_bytes_strategy = st.binary(min_size=1, max_size=512)

# JSON scalars (not a dict at the root level) — valid JSON but wrong schema
json_scalar_strategy = st.one_of(
    st.integers().map(lambda v: json.dumps(v).encode()),
    st.floats(allow_nan=False, allow_infinity=False).map(lambda v: json.dumps(v).encode()),
    st.text(max_size=100).map(lambda v: json.dumps(v).encode()),
    st.lists(st.integers(), max_size=10).map(lambda v: json.dumps(v).encode()),
    # Note: booleans are excluded because in Python bool is a subclass of int,
    # so `isinstance(True, (int, float))` is True — the config_loader treats
    # them as valid numeric values (1 / 0), which is correct behaviour.
)

# JSON dict with wrong types for numeric threshold fields
# Exclude bool since Python treats bool as int
@st.composite
def invalid_schema_dict_strategy(draw):
    """Generate a JSON dict whose global threshold value is non-numeric (string, list, or dict)."""
    bad_value = draw(st.one_of(
        st.text(min_size=1, max_size=20).filter(lambda s: not s.lstrip('-').replace('.', '', 1).isdigit()),
        st.lists(st.integers(), min_size=1, max_size=3),
        st.just({}),
        st.just({"nested": "value"}),
    ))
    field = draw(st.sampled_from(["warning_pct", "critical_pct", "emergency_pct"]))
    payload = {"global": {field: bad_value}}
    return json.dumps(payload).encode()


# JSON dict missing all required exception fields
@st.composite
def missing_exception_fields_strategy(draw):
    """Generate a JSON dict with malformed exceptions list (missing required fields)."""
    # Only include account_id, intentionally omit service_name and reason
    bad_exception = {"account_id": draw(st.text(min_size=1, max_size=12))}
    payload = {"exceptions": [bad_exception]}
    return json.dumps(payload).encode()


# ---------------------------------------------------------------------------
# Property 20: Invalid inputs always return default ThresholdConfig
# ---------------------------------------------------------------------------

class TestProperty20InvalidInputReturnsDefaults:
    """
    Property 20: load_config com Entrada Inválida Retorna Sempre os Valores Padrão
    Validates: Requirements 7.2, 7.5
    """

    @mock_s3
    def test_missing_key_returns_defaults(self):
        """NoSuchKey → default config, no exception."""
        s3_client = _make_s3_client_empty()
        config = load_config(s3_client, BUCKET, KEY)
        _assert_defaults(config)

    @mock_s3
    @given(body=random_bytes_strategy)
    @settings(max_examples=20, deadline=None)
    def test_random_bytes_returns_defaults(self, body):
        """Random bytes (invalid JSON) → default config, no exception."""
        # Skip bytes that happen to be valid JSON — covered by Property 21
        try:
            json.loads(body)
            assume(False)
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            pass

        s3_client = _make_s3_client_with_object(body)
        config = load_config(s3_client, BUCKET, KEY)
        _assert_defaults(config)

    @mock_s3
    @given(body=json_scalar_strategy)
    @settings(max_examples=20, deadline=None)
    def test_json_non_dict_root_returns_defaults(self, body):
        """JSON whose root is not a dict → default config, no exception."""
        s3_client = _make_s3_client_with_object(body)
        config = load_config(s3_client, BUCKET, KEY)
        _assert_defaults(config)

    @mock_s3
    @given(body=invalid_schema_dict_strategy())
    @settings(max_examples=20, deadline=None)
    def test_invalid_numeric_fields_returns_defaults(self, body):
        """JSON dict with non-numeric threshold values → default config, no exception."""
        s3_client = _make_s3_client_with_object(body)
        config = load_config(s3_client, BUCKET, KEY)
        _assert_defaults(config)

    @mock_s3
    @given(body=missing_exception_fields_strategy())
    @settings(max_examples=20, deadline=None)
    def test_malformed_exceptions_returns_defaults(self, body):
        """JSON dict with incomplete exception entries → default config, no exception."""
        s3_client = _make_s3_client_with_object(body)
        config = load_config(s3_client, BUCKET, KEY)
        _assert_defaults(config)

    @mock_s3
    def test_empty_bytes_returns_defaults(self):
        """Empty body → default config, no exception."""
        s3_client = _make_s3_client_with_object(b"")
        config = load_config(s3_client, BUCKET, KEY)
        _assert_defaults(config)

    @mock_s3
    def test_null_json_returns_defaults(self):
        """JSON null (not a dict) → default config, no exception."""
        s3_client = _make_s3_client_with_object(b"null")
        config = load_config(s3_client, BUCKET, KEY)
        _assert_defaults(config)


# ---------------------------------------------------------------------------
# Strategies for Property 21 (valid inputs)
# ---------------------------------------------------------------------------

# Threshold value: positive float
threshold_float = st.floats(min_value=0.1, max_value=999.0, allow_nan=False, allow_infinity=False)

# Account ID: 12 digits
account_id_strategy = st.from_regex(r'\d{12}', fullmatch=True)

# Service name
service_name_strategy = st.sampled_from([
    "Amazon EC2", "Amazon S3", "Amazon RDS", "AWS Lambda",
    "Amazon CloudFront", "Amazon DynamoDB", "Amazon EKS",
])

# per_account: { account_id -> {"warning_pct": float} }
per_account_strategy = st.dictionaries(
    account_id_strategy,
    st.fixed_dictionaries({"warning_pct": threshold_float}),
    max_size=5,
)

# per_service: { service_name -> {"warning_pct": float} }
per_service_strategy = st.dictionaries(
    service_name_strategy,
    st.fixed_dictionaries({"warning_pct": threshold_float}),
    max_size=5,
)

# per_account_service key: "account_id#service_name"
@st.composite
def per_account_service_key_strategy(draw):
    account = draw(account_id_strategy)
    service = draw(service_name_strategy)
    return f"{account}#{service}"

per_account_service_strategy = st.dictionaries(
    per_account_service_key_strategy(),
    st.fixed_dictionaries({"warning_pct": threshold_float}),
    max_size=5,
)

# exceptions: list of {account_id, service_name, reason}
exception_entry_strategy = st.fixed_dictionaries({
    "account_id": account_id_strategy,
    "service_name": service_name_strategy,
    "reason": st.text(min_size=1, max_size=100).filter(lambda s: s.strip()),
})

exceptions_strategy = st.lists(exception_entry_strategy, max_size=5)


@st.composite
def valid_config_json_strategy(draw):
    """Generate a fully valid thresholds.json payload as a dict."""
    payload = {}

    # Optional: global section
    include_global = draw(st.booleans())
    if include_global:
        payload["global"] = {
            "warning_pct": draw(threshold_float),
            "critical_pct": draw(threshold_float),
            "emergency_pct": draw(threshold_float),
        }

    # Optional: per_account
    include_per_account = draw(st.booleans())
    if include_per_account:
        payload["per_account"] = draw(per_account_strategy)

    # Optional: per_service
    include_per_service = draw(st.booleans())
    if include_per_service:
        payload["per_service"] = draw(per_service_strategy)

    # Optional: per_account_service
    include_per_account_service = draw(st.booleans())
    if include_per_account_service:
        payload["per_account_service"] = draw(per_account_service_strategy)

    # Optional: exceptions
    include_exceptions = draw(st.booleans())
    if include_exceptions:
        payload["exceptions"] = draw(exceptions_strategy)

    return payload


# ---------------------------------------------------------------------------
# Property 21: Valid inputs preserve all configured values
# ---------------------------------------------------------------------------

class TestProperty21ValidInputPreservesValues:
    """
    Property 21: load_config com Entrada Válida Preserva Todos os Valores Configurados
    Validates: Requirements 7.1, 7.3
    """

    @mock_s3
    @given(payload=valid_config_json_strategy())
    @settings(max_examples=20, deadline=None)
    def test_valid_config_is_parsed_correctly(self, payload):
        """
        For any valid thresholds.json, load_config must return a ThresholdConfig
        that preserves all configured values without data loss.
        """
        body = json.dumps(payload).encode()
        s3_client = _make_s3_client_with_object(body)
        config = load_config(s3_client, BUCKET, KEY)

        # --- global section ---
        if "global" in payload:
            g = payload["global"]
            if "warning_pct" in g:
                assert config.global_warning_pct == float(g["warning_pct"]), (
                    f"global_warning_pct mismatch: expected {g['warning_pct']}, got {config.global_warning_pct}"
                )
            if "critical_pct" in g:
                assert config.global_critical_pct == float(g["critical_pct"]), (
                    f"global_critical_pct mismatch: expected {g['critical_pct']}, got {config.global_critical_pct}"
                )
            if "emergency_pct" in g:
                assert config.global_emergency_pct == float(g["emergency_pct"]), (
                    f"global_emergency_pct mismatch: expected {g['emergency_pct']}, got {config.global_emergency_pct}"
                )
        else:
            # No global section → defaults must be applied
            assert config.global_warning_pct == DEFAULT_WARNING
            assert config.global_critical_pct == DEFAULT_CRITICAL
            assert config.global_emergency_pct == DEFAULT_EMERGENCY

        # --- per_account ---
        if "per_account" in payload:
            for account_id, cfg in payload["per_account"].items():
                assert account_id in config.per_account, (
                    f"per_account key {account_id!r} missing from config"
                )
                assert config.per_account[account_id] == float(cfg["warning_pct"]), (
                    f"per_account[{account_id!r}] mismatch"
                )
        else:
            assert config.per_account == {}, "per_account should be empty when not in payload"

        # --- per_service ---
        if "per_service" in payload:
            for service_name, cfg in payload["per_service"].items():
                assert service_name in config.per_service, (
                    f"per_service key {service_name!r} missing from config"
                )
                assert config.per_service[service_name] == float(cfg["warning_pct"]), (
                    f"per_service[{service_name!r}] mismatch"
                )
        else:
            assert config.per_service == {}, "per_service should be empty when not in payload"

        # --- per_account_service ---
        if "per_account_service" in payload:
            for key, cfg in payload["per_account_service"].items():
                assert key in config.per_account_service, (
                    f"per_account_service key {key!r} missing from config"
                )
                assert config.per_account_service[key] == float(cfg["warning_pct"]), (
                    f"per_account_service[{key!r}] mismatch"
                )
        else:
            assert config.per_account_service == {}, (
                "per_account_service should be empty when not in payload"
            )

        # --- exceptions ---
        if "exceptions" in payload:
            assert len(config.exceptions) == len(payload["exceptions"]), (
                f"exceptions length mismatch: expected {len(payload['exceptions'])}, "
                f"got {len(config.exceptions)}"
            )
            for i, (expected, actual) in enumerate(zip(payload["exceptions"], config.exceptions)):
                assert actual.account_id == str(expected["account_id"]), (
                    f"exceptions[{i}].account_id mismatch"
                )
                assert actual.service_name == str(expected["service_name"]), (
                    f"exceptions[{i}].service_name mismatch"
                )
                assert actual.reason == str(expected["reason"]), (
                    f"exceptions[{i}].reason mismatch"
                )
        else:
            assert config.exceptions == [], "exceptions should be empty when not in payload"

    @mock_s3
    def test_full_config_all_sections(self):
        """Smoke test: a fully populated valid config is mapped without loss."""
        payload = {
            "global": {"warning_pct": 25.0, "critical_pct": 60.0, "emergency_pct": 110.0},
            "per_account": {"123456789012": {"warning_pct": 30.0}},
            "per_service": {"Amazon EC2": {"warning_pct": 35.0}},
            "per_account_service": {"123456789012#Amazon RDS": {"warning_pct": 15.0}},
            "exceptions": [
                {
                    "account_id": "123456789012",
                    "service_name": "Amazon EC2",
                    "reason": "Renovação de Reserved Instances",
                }
            ],
        }
        body = json.dumps(payload).encode()
        s3_client = _make_s3_client_with_object(body)
        config = load_config(s3_client, BUCKET, KEY)

        assert config.global_warning_pct == 25.0
        assert config.global_critical_pct == 60.0
        assert config.global_emergency_pct == 110.0
        assert config.per_account["123456789012"] == 30.0
        assert config.per_service["Amazon EC2"] == 35.0
        assert config.per_account_service["123456789012#Amazon RDS"] == 15.0
        assert len(config.exceptions) == 1
        exc = config.exceptions[0]
        assert exc.account_id == "123456789012"
        assert exc.service_name == "Amazon EC2"
        assert exc.reason == "Renovação de Reserved Instances"

    @mock_s3
    def test_empty_dict_returns_all_defaults(self):
        """Empty JSON object → all defaults, no exception."""
        s3_client = _make_s3_client_with_object(b"{}")
        config = load_config(s3_client, BUCKET, KEY)
        _assert_defaults(config)
        assert config.per_account == {}
        assert config.per_service == {}
        assert config.per_account_service == {}
        assert config.exceptions == []
