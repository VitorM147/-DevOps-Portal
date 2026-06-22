"""
Property-based tests for alert_dispatcher.py

Property 12: build_alert_block Produz Payload Block Kit Completo e Correto por Severidade
             Validates: Requirements 3.2, 3.3

Property 13: URL do Cost Explorer Contém account_id e service_name como Filtros
             Validates: Requirements 3.4

Property 14: Retry do Slack Respeita o Número Máximo de Tentativas
             Validates: Requirements 3.7

Property 15: Lista Vazia de Anomalias Não Dispara Envio ao Slack
             Validates: Requirements 3.8
"""

import json
import urllib.parse
import urllib.request
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from finops_bot.alert_dispatcher import (
    SEVERITY_COLORS,
    SEVERITY_EMOJIS,
    build_alert_block,
    build_cost_explorer_url,
    send_alerts,
)
from finops_bot.models import AlertResult, AnomalyRecord

# ---------------------------------------------------------------------------
# Helpers / strategies
# ---------------------------------------------------------------------------

SEVERITIES = ["WARNING", "CRITICAL", "EMERGENCY"]


@st.composite
def anomaly_record_strategy(draw, severity=None):
    """Generates an arbitrary AnomalyRecord, optionally with a fixed severity."""
    if severity is None:
        severity = draw(st.sampled_from(SEVERITIES))

    base_cost = draw(
        st.decimals(
            min_value=Decimal("1.00"),
            max_value=Decimal("100000.00"),
            places=4,
            allow_nan=False,
            allow_infinity=False,
        )
    )
    ma7 = draw(
        st.decimals(
            min_value=Decimal("0.50"),
            max_value=Decimal("50000.00"),
            places=4,
            allow_nan=False,
            allow_infinity=False,
        )
    )
    ma30 = draw(
        st.decimals(
            min_value=Decimal("0.50"),
            max_value=Decimal("50000.00"),
            places=4,
            allow_nan=False,
            allow_infinity=False,
        )
    )

    return AnomalyRecord(
        account_id=draw(st.from_regex(r"\d{12}", fullmatch=True)),
        account_name=draw(
            st.text(min_size=1, max_size=50).filter(lambda s: s.strip())
        ),
        service_name=draw(
            st.sampled_from(
                ["Amazon EC2", "Amazon S3", "Amazon RDS", "AWS Lambda", "Amazon DynamoDB"]
            )
        ),
        current_cost_usd=base_cost,
        moving_avg_7d_usd=ma7,
        moving_avg_30d_usd=ma30,
        variation_pct=draw(
            st.floats(min_value=20.0, max_value=500.0, allow_nan=False, allow_infinity=False)
        ),
        severity=severity,
        timestamp="2025-01-13T11:00:00Z",
        reference_date=draw(
            st.dates(
                min_value=__import__("datetime").date(2024, 1, 1),
                max_value=__import__("datetime").date(2025, 12, 31),
            ).map(str)
        ),
    )


def _flatten_block_text(payload: dict) -> str:
    """
    Extracts all text strings from the blocks in the first attachment
    and concatenates them for easy substring searching.
    """
    parts = []
    attachments = payload.get("attachments", [])
    if attachments:
        for block in attachments[0].get("blocks", []):
            # header text
            if block.get("type") == "header":
                txt = block.get("text", {}).get("text", "")
                parts.append(txt)
            # section fields
            if block.get("type") == "section":
                for field in block.get("fields", []):
                    parts.append(field.get("text", ""))
            # actions button text
            if block.get("type") == "actions":
                for elem in block.get("elements", []):
                    parts.append(elem.get("text", {}).get("text", ""))
                    parts.append(elem.get("url", ""))
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Property 12: build_alert_block produces correct Block Kit payload per severity
# Validates: Requirements 3.2, 3.3
# ---------------------------------------------------------------------------

class TestProperty12BuildAlertBlock:
    """
    Property 12: build_alert_block Produz Payload Block Kit Completo e Correto por Severidade
    Validates: Requirements 3.2, 3.3
    """

    @given(severity=st.sampled_from(SEVERITIES))
    @settings(max_examples=20, deadline=None)
    def test_correct_color_per_severity(self, severity):
        """
        **Validates: Requirements 3.2**
        build_alert_block must set the correct color in the attachment
        for each severity level.
        """
        anomaly = AnomalyRecord(
            account_id="123456789012",
            account_name="test-account",
            service_name="Amazon EC2",
            current_cost_usd=Decimal("1500.00"),
            moving_avg_7d_usd=Decimal("800.00"),
            moving_avg_30d_usd=Decimal("750.00"),
            variation_pct=87.5,
            severity=severity,
            timestamp="2025-01-13T11:00:00Z",
            reference_date="2025-01-12",
        )

        payload = build_alert_block(anomaly)

        assert "attachments" in payload, "Payload must contain 'attachments' key"
        assert len(payload["attachments"]) > 0, "attachments must be non-empty"

        attachment = payload["attachments"][0]
        expected_color = SEVERITY_COLORS[severity]
        assert attachment["color"] == expected_color, (
            f"Expected color {expected_color!r} for severity {severity!r}, "
            f"got {attachment['color']!r}"
        )

    @given(anomaly=anomaly_record_strategy())
    @settings(max_examples=20, deadline=None)
    def test_correct_emoji_in_header(self, anomaly):
        """
        **Validates: Requirements 3.2**
        The header block must contain the correct emoji for the severity.
        """
        payload = build_alert_block(anomaly)
        text_content = _flatten_block_text(payload)

        expected_emoji = SEVERITY_EMOJIS[anomaly.severity]
        assert expected_emoji in text_content, (
            f"Expected emoji {expected_emoji!r} for severity {anomaly.severity!r} "
            f"not found in block text"
        )

    @given(anomaly=anomaly_record_strategy())
    @settings(max_examples=20, deadline=None)
    def test_required_fields_present_in_payload(self, anomaly):
        """
        **Validates: Requirements 3.3**
        The payload must contain all required fields: account_id, account_name,
        service_name, current_cost_usd, variation_pct, moving_avg_7d_usd,
        reference_date.
        """
        payload = build_alert_block(anomaly)
        text_content = _flatten_block_text(payload)

        # account_id must appear somewhere in the blocks
        assert anomaly.account_id in text_content, (
            f"account_id {anomaly.account_id!r} not found in block text"
        )

        # account_name
        assert anomaly.account_name in text_content, (
            f"account_name {anomaly.account_name!r} not found in block text"
        )

        # service_name
        assert anomaly.service_name in text_content, (
            f"service_name {anomaly.service_name!r} not found in block text"
        )

        # reference_date
        assert anomaly.reference_date in text_content, (
            f"reference_date {anomaly.reference_date!r} not found in block text"
        )

        # current_cost_usd — check the numeric representation
        cost_str = f"{anomaly.current_cost_usd:.4f}"
        assert cost_str in text_content, (
            f"current_cost_usd value {cost_str!r} not found in block text"
        )

        # variation_pct
        variation_str = f"{anomaly.variation_pct:.2f}"
        assert variation_str in text_content, (
            f"variation_pct value {variation_str!r} not found in block text"
        )

        # moving_avg_7d_usd
        ma7_str = f"{anomaly.moving_avg_7d_usd:.4f}"
        assert ma7_str in text_content, (
            f"moving_avg_7d_usd value {ma7_str!r} not found in block text"
        )

    @given(anomaly=anomaly_record_strategy())
    @settings(max_examples=20, deadline=None)
    def test_payload_structure_is_valid(self, anomaly):
        """
        **Validates: Requirements 3.2**
        The returned payload must have the expected Block Kit structure:
        attachments[0].blocks must contain header, section, and actions blocks.
        """
        payload = build_alert_block(anomaly)

        assert isinstance(payload, dict)
        assert "attachments" in payload
        attachments = payload["attachments"]
        assert isinstance(attachments, list)
        assert len(attachments) == 1

        attachment = attachments[0]
        assert "color" in attachment
        assert "blocks" in attachment

        blocks = attachment["blocks"]
        block_types = [b.get("type") for b in blocks]

        assert "header" in block_types, "Must have a header block"
        assert "section" in block_types, "Must have a section block"
        assert "actions" in block_types, "Must have an actions block"


# ---------------------------------------------------------------------------
# Property 13: Cost Explorer URL contains account_id and service_name
# Validates: Requirements 3.4
# ---------------------------------------------------------------------------

class TestProperty13CostExplorerUrl:
    """
    Property 13: URL do Cost Explorer Contém account_id e service_name como Filtros
    Validates: Requirements 3.4
    """

    @given(
        account_id=st.from_regex(r"[0-9]{12}", fullmatch=True),
        service_name=st.sampled_from(
            [
                "Amazon EC2",
                "Amazon S3",
                "Amazon RDS",
                "AWS Lambda",
                "Amazon DynamoDB",
                "Amazon CloudFront",
            ]
        ),
    )
    @settings(max_examples=20, deadline=None)
    def test_url_contains_account_id_and_service_name(self, account_id, service_name):
        """
        **Validates: Requirements 3.4**
        For any (account_id, service_name), the URL must contain both values
        (or their URL-encoded equivalents) as query parameters.
        """
        url = build_cost_explorer_url(account_id, service_name)

        assert isinstance(url, str), "URL must be a string"
        assert url.startswith("https://"), "URL must use HTTPS"
        assert "cost-management" in url, "URL must point to AWS Cost Management console"

        # Parse query params from the URL (before the fragment '#')
        base_url = url.split("#")[0]
        parsed = urllib.parse.urlparse(base_url)
        params = urllib.parse.parse_qs(parsed.query)

        assert "account" in params, f"URL must have 'account' param, got: {url!r}"
        assert params["account"][0] == account_id, (
            f"account param {params['account'][0]!r} != {account_id!r}"
        )

        assert "service" in params, f"URL must have 'service' param, got: {url!r}"
        assert params["service"][0] == service_name, (
            f"service param {params['service'][0]!r} != {service_name!r}"
        )

    def test_url_is_valid_and_parseable(self):
        """URL must be parseable by urllib.parse and contain expected fragments."""
        url = build_cost_explorer_url("123456789012", "Amazon EC2")
        # Split off fragment before parsing so query params are accessible
        base_url = url.split("#")[0]
        parsed = urllib.parse.urlparse(base_url)

        assert parsed.scheme == "https"
        assert "console.aws.amazon.com" in parsed.netloc
        assert "cost-management" in parsed.path

        # Query params must include account and service
        params = urllib.parse.parse_qs(parsed.query)
        assert "account" in params, "URL must have 'account' query param"
        assert "service" in params, "URL must have 'service' query param"
        assert params["account"][0] == "123456789012"
        assert params["service"][0] == "Amazon EC2"

    @given(
        account_id=st.from_regex(r"[0-9]{12}", fullmatch=True),
        service_name=st.text(
            alphabet=st.characters(
                whitelist_categories=("Lu", "Ll", "Nd"),
                whitelist_characters=" -_/",
            ),
            min_size=1,
            max_size=60,
        ).filter(lambda s: s.strip() and all(ord(c) < 128 for c in s)),
    )
    @settings(max_examples=20, deadline=None)
    def test_url_contains_encoded_service_name(self, account_id, service_name):
        """
        **Validates: Requirements 3.4**
        For service names that require URL encoding, the encoded value
        must appear in the URL.
        """
        url = build_cost_explorer_url(account_id, service_name)

        # Parse the query string to check decoded values (split off fragment first)
        base_url = url.split("#")[0]
        parsed = urllib.parse.urlparse(base_url)
        params = urllib.parse.parse_qs(parsed.query)

        assert "service" in params, f"URL must have 'service' param, got: {url!r}"
        assert params["service"][0] == service_name, (
            f"Decoded service param {params['service'][0]!r} != {service_name!r}"
        )

        assert "account" in params, f"URL must have 'account' param, got: {url!r}"
        assert params["account"][0] == account_id


# ---------------------------------------------------------------------------
# Property 14: Retry respects maximum 3 attempts
# Validates: Requirements 3.7
# ---------------------------------------------------------------------------

class TestProperty14RetryMaxAttempts:
    """
    Property 14: Retry do Slack Respeita o Número Máximo de Tentativas
    Validates: Requirements 3.7
    """

    @given(
        anomaly=anomaly_record_strategy(),
    )
    @settings(max_examples=20, deadline=None)
    def test_retry_exactly_3_attempts_on_all_failures(self, anomaly):
        """
        **Validates: Requirements 3.7**
        When every HTTP response returns a non-200 status code,
        send_alerts must make exactly 3 attempts and return failed=1
        without raising an exception.
        """
        call_count = 0

        def mock_urlopen(req, **kwargs):
            nonlocal call_count
            call_count += 1
            mock_resp = MagicMock()
            mock_resp.getcode.return_value = 500
            mock_resp.__enter__ = lambda s: s
            mock_resp.__exit__ = MagicMock(return_value=False)
            return mock_resp

        with patch("urllib.request.urlopen", side_effect=mock_urlopen):
            with patch("time.sleep"):  # avoid actual sleeping
                result = send_alerts("https://hooks.slack.com/test", [anomaly])

        assert result.failed == 1, (
            f"Expected failed=1 after 3 failed attempts, got failed={result.failed}"
        )
        assert result.sent == 0, (
            f"Expected sent=0 when all attempts fail, got sent={result.sent}"
        )
        assert call_count == 3, (
            f"Expected exactly 3 HTTP attempts, got {call_count}"
        )
        # No exception should have been raised (test reaching this point confirms it)

    @given(
        anomaly=anomaly_record_strategy(),
    )
    @settings(max_examples=20, deadline=None)
    def test_no_exception_raised_on_all_failures(self, anomaly):
        """
        **Validates: Requirements 3.7**
        send_alerts must not raise any exception even when all 3 attempts fail.
        """
        def mock_urlopen(req, **kwargs):
            mock_resp = MagicMock()
            mock_resp.getcode.return_value = 429  # Too Many Requests
            mock_resp.__enter__ = lambda s: s
            mock_resp.__exit__ = MagicMock(return_value=False)
            return mock_resp

        # Should not raise
        with patch("urllib.request.urlopen", side_effect=mock_urlopen):
            with patch("time.sleep"):
                result = send_alerts("https://hooks.slack.com/test", [anomaly])

        assert isinstance(result, AlertResult)
        assert len(result.errors) == 1, "Must record exactly 1 error for the failed anomaly"

    @given(
        anomaly=anomaly_record_strategy(),
    )
    @settings(max_examples=20, deadline=None)
    def test_retry_on_exception_counts_as_failure(self, anomaly):
        """
        **Validates: Requirements 3.7**
        When urlopen raises an exception (network error), each raise counts
        as a failed attempt; after 3 exceptions the anomaly is marked failed.
        """
        call_count = 0

        def mock_urlopen_raises(req, **kwargs):
            nonlocal call_count
            call_count += 1
            raise OSError("Connection refused")

        with patch("urllib.request.urlopen", side_effect=mock_urlopen_raises):
            with patch("time.sleep"):
                result = send_alerts("https://hooks.slack.com/test", [anomaly])

        assert result.failed == 1
        assert result.sent == 0
        assert call_count == 3, (
            f"Expected 3 attempts even with exceptions, got {call_count}"
        )

    def test_success_on_first_attempt_increments_sent(self):
        """A 200 response on the first attempt must increment sent and not retry."""
        anomaly = AnomalyRecord(
            account_id="123456789012",
            account_name="test-account",
            service_name="Amazon EC2",
            current_cost_usd=Decimal("1500.00"),
            moving_avg_7d_usd=Decimal("800.00"),
            moving_avg_30d_usd=Decimal("750.00"),
            variation_pct=87.5,
            severity="CRITICAL",
            timestamp="2025-01-13T11:00:00Z",
            reference_date="2025-01-12",
        )

        call_count = 0

        def mock_urlopen(req, **kwargs):
            nonlocal call_count
            call_count += 1
            mock_resp = MagicMock()
            mock_resp.getcode.return_value = 200
            mock_resp.__enter__ = lambda s: s
            mock_resp.__exit__ = MagicMock(return_value=False)
            return mock_resp

        with patch("urllib.request.urlopen", side_effect=mock_urlopen):
            result = send_alerts("https://hooks.slack.com/test", [anomaly])

        assert result.sent == 1
        assert result.failed == 0
        assert call_count == 1, "Should only call once when first attempt succeeds"


# ---------------------------------------------------------------------------
# Property 15: Empty anomaly list does not trigger HTTP request
# Validates: Requirements 3.8
# ---------------------------------------------------------------------------

class TestProperty15EmptyListNoHttp:
    """
    Property 15: Lista Vazia de Anomalias Não Dispara Envio ao Slack
    Validates: Requirements 3.8
    """

    def test_empty_anomalies_returns_zero_counts(self):
        """
        **Validates: Requirements 3.8**
        send_alerts with an empty list must return AlertResult(sent=0, failed=0)
        without making any HTTP request.
        """
        with patch("urllib.request.urlopen") as mock_urlopen:
            result = send_alerts("https://hooks.slack.com/test", [])

        mock_urlopen.assert_not_called()
        assert result.sent == 0, f"Expected sent=0 for empty list, got {result.sent}"
        assert result.failed == 0, f"Expected failed=0 for empty list, got {result.failed}"
        assert result.errors == [], f"Expected no errors for empty list, got {result.errors}"

    def test_empty_anomalies_returns_alert_result_type(self):
        """Return type must be AlertResult even for empty input."""
        result = send_alerts("https://hooks.slack.com/test", [])
        assert isinstance(result, AlertResult)

    def test_empty_anomalies_no_sleep_called(self):
        """No sleep should occur when the anomaly list is empty."""
        with patch("time.sleep") as mock_sleep:
            send_alerts("https://hooks.slack.com/test", [])
        mock_sleep.assert_not_called()
