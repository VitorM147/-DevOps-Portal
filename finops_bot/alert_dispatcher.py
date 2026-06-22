"""
AlertDispatcher — formats Slack Block Kit payloads and sends webhook notifications.

Handles:
  - build_cost_explorer_url: generates a deep-link URL to AWS Cost Explorer
  - build_alert_block: builds a Slack Block Kit attachment payload for an anomaly
  - send_alerts: sends alerts via HTTP POST with retry logic
"""

import json
import logging
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta

from finops_bot.models import AlertResult, AnomalyRecord

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Severity mappings
# ---------------------------------------------------------------------------

SEVERITY_COLORS = {
    "WARNING":   "#FFC300",
    "CRITICAL":  "#E74C3C",
    "EMERGENCY": "#7B241C",
}

SEVERITY_EMOJIS = {
    "WARNING":   "🟡",
    "CRITICAL":  "🔴",
    "EMERGENCY": "🚨",
}

# ---------------------------------------------------------------------------
# Cost Explorer URL builder
# ---------------------------------------------------------------------------

def build_cost_explorer_url(account_id: str, service_name: str) -> str:
    """
    Generates a deep-link URL to AWS Cost Explorer pre-filtered by account
    and service, with a date range covering the last 30 days.

    The URL uses the AWS Cost Management console custom view format.
    Both account_id and service_name are URL-encoded as query parameters.
    The query string is appended before the fragment so that urllib.parse
    can correctly parse the parameters.
    """
    end = date.today()
    start = end - timedelta(days=30)

    params = urllib.parse.urlencode({
        "account": account_id,
        "service": service_name,
        "start": start.isoformat(),
        "end": end.isoformat(),
    })

    base = "https://console.aws.amazon.com/cost-management/home"
    return f"{base}?{params}#/custom"


# ---------------------------------------------------------------------------
# Block Kit payload builder
# ---------------------------------------------------------------------------

def build_alert_block(anomaly: AnomalyRecord) -> dict:
    """
    Builds a Slack Block Kit payload for a single AnomalyRecord.

    Uses the attachments[] format so Slack renders a coloured side-bar.
    The attachment contains:
      - a header block with severity emoji and label
      - a section block with key fields as *mrkdwn* fields
      - an actions block with a button linking to AWS Cost Explorer
    """
    severity = anomaly.severity
    color = SEVERITY_COLORS[severity]
    emoji = SEVERITY_EMOJIS[severity]

    cost_explorer_url = build_cost_explorer_url(anomaly.account_id, anomaly.service_name)

    blocks = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"{emoji} FinOps Alert — {severity}",
                "emoji": True,
            },
        },
        {
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Account ID*\n{anomaly.account_id}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Account Name*\n{anomaly.account_name}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Service*\n{anomaly.service_name}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Reference Date*\n{anomaly.reference_date}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Current Cost (USD)*\n${anomaly.current_cost_usd:.4f}",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Variation*\n{anomaly.variation_pct:.2f}%",
                },
                {
                    "type": "mrkdwn",
                    "text": f"*7-day Moving Avg (USD)*\n${anomaly.moving_avg_7d_usd:.4f}",
                },
            ],
        },
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "View in Cost Explorer",
                        "emoji": True,
                    },
                    "url": cost_explorer_url,
                    "action_id": "open_cost_explorer",
                }
            ],
        },
    ]

    return {
        "attachments": [
            {
                "color": color,
                "blocks": blocks,
            }
        ]
    }


# ---------------------------------------------------------------------------
# Send alerts
# ---------------------------------------------------------------------------

def send_alerts(webhook_url: str, anomalies: list) -> AlertResult:
    """
    Sends Slack webhook notifications for each anomaly.

    - If anomalies is empty: returns AlertResult(sent=0, failed=0) without
      making any HTTP request.
    - For each anomaly: builds the Block Kit payload and POSTs to webhook_url.
    - On HTTP response != 200: retries up to 2 more times (3 total attempts)
      with a 5-second sleep between attempts.
    - After 3 failures: logs the error, increments failed counter, and
      continues to the next anomaly (no exception raised).
    - Returns AlertResult with sent/failed/errors counters.
    """
    if not anomalies:
        return AlertResult(sent=0, failed=0, errors=[])

    sent = 0
    failed = 0
    errors: list[str] = []

    for anomaly in anomalies:
        payload = build_alert_block(anomaly)
        payload_bytes = json.dumps(payload).encode("utf-8")

        success = False
        last_error: str = ""

        for attempt in range(3):  # attempts 0, 1, 2
            try:
                req = urllib.request.Request(
                    webhook_url,
                    data=payload_bytes,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as resp:
                    status = resp.getcode()
                    if status == 200:
                        success = True
                        break
                    else:
                        last_error = (
                            f"HTTP {status} for account={anomaly.account_id} "
                            f"service={anomaly.service_name} attempt={attempt + 1}"
                        )
                        logger.warning(last_error)
            except Exception as exc:
                last_error = (
                    f"Exception sending alert for account={anomaly.account_id} "
                    f"service={anomaly.service_name} attempt={attempt + 1}: {exc}"
                )
                logger.warning(last_error)

            # Sleep before the next retry (not after the last attempt)
            if attempt < 2:
                time.sleep(5)

        if success:
            sent += 1
        else:
            failed += 1
            error_msg = (
                f"Failed to send alert after 3 attempts for "
                f"account={anomaly.account_id} service={anomaly.service_name}. "
                f"Last error: {last_error}"
            )
            errors.append(error_msg)
            logger.error(error_msg)

    return AlertResult(sent=sent, failed=failed, errors=errors)
