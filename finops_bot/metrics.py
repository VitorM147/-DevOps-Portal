"""
MetricsPublisher — publishes custom CloudWatch metrics and provides
structured JSON logging utilities for all FinOps Bot components.

Public API
----------
publish_execution_metrics(cw_client, anomalies_detected, alerts_sent,
                          collection_errors, execution_duration_ms)
    Publishes the four core execution metrics to the "FinOpsBot" CloudWatch
    namespace via PutMetricData.

structured_log(level, component, message, **kwargs)
    Emits a structured JSON log line following the canonical log format
    defined in the design document.

Structured log format (design.md § Error Handling):
{
  "timestamp": "2025-01-13T11:00:00Z",
  "level":     "ERROR",
  "component": "Collector",
  ...extra fields...
  "message":   "Cost Explorer throttling. Retrying in 4s."
}
"""

import json
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# CloudWatch namespace for all FinOps Bot metrics
METRIC_NAMESPACE = "FinOpsBot"


# ---------------------------------------------------------------------------
# Structured logging
# ---------------------------------------------------------------------------

def structured_log(level: str, component: str, message: str, **kwargs) -> None:
    """
    Emit a structured JSON log entry following the canonical format.

    All components in the FinOps Bot should use this function (or their own
    local wrapper that delegates here) so that CloudWatch Logs Insights
    can parse every log line uniformly.

    Parameters
    ----------
    level:
        Log severity string — one of "DEBUG", "INFO", "WARNING", "ERROR",
        "CRITICAL".  Case-insensitive; stored as upper-case in the payload.
    component:
        Logical name of the emitting component, e.g. "Collector",
        "AnomalyDetector", "MetricsPublisher".
    message:
        Human-readable description of the event.
    **kwargs:
        Additional context fields (e.g. account_id, error_type, attempt).
        These are merged into the log payload alongside the fixed fields.
    """
    level_upper = level.upper()
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    log_entry: dict = {
        "timestamp": timestamp,
        "level": level_upper,
        "component": component,
        **kwargs,
        "message": message,
    }

    log_line = json.dumps(log_entry)

    if level_upper == "DEBUG":
        logger.debug(log_line)
    elif level_upper == "INFO":
        logger.info(log_line)
    elif level_upper in ("WARNING", "WARN"):
        logger.warning(log_line)
    elif level_upper == "ERROR":
        logger.error(log_line)
    elif level_upper == "CRITICAL":
        logger.critical(log_line)
    else:
        logger.info(log_line)


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

def publish_execution_metrics(
    cw_client,
    anomalies_detected: int,
    alerts_sent: int,
    collection_errors: int,
    execution_duration_ms: int,
) -> None:
    """
    Publish the four core execution metrics to CloudWatch.

    Metrics published (namespace: ``FinOpsBot``):

    ========================  ===========  =================
    Metric name               Unit         Dimensions
    ========================  ===========  =================
    AnomaliesDetected         Count        (none)
    AlertsSent                Count        (none)
    CollectionErrors          Count        (none)
    ExecutionDuration         Milliseconds (none)
    ========================  ===========  =================

    All metrics are published in a single ``PutMetricData`` call to minimise
    API round-trips and CloudWatch costs.

    Parameters
    ----------
    cw_client:
        A boto3 CloudWatch client (``boto3.client("cloudwatch")``).
    anomalies_detected:
        Total number of anomalies detected in this execution.
    alerts_sent:
        Total number of Slack alerts successfully sent.
    collection_errors:
        Total number of account-level collection errors encountered.
    execution_duration_ms:
        Wall-clock duration of the Lambda invocation in milliseconds.

    Raises
    ------
    Does *not* raise — any ``ClientError`` from CloudWatch is caught, logged
    as a structured WARNING, and swallowed so that a metrics failure never
    breaks the main execution pipeline.
    """
    metric_data = [
        {
            "MetricName": "AnomaliesDetected",
            "Value": float(anomalies_detected),
            "Unit": "Count",
        },
        {
            "MetricName": "AlertsSent",
            "Value": float(alerts_sent),
            "Unit": "Count",
        },
        {
            "MetricName": "CollectionErrors",
            "Value": float(collection_errors),
            "Unit": "Count",
        },
        {
            "MetricName": "ExecutionDuration",
            "Value": float(execution_duration_ms),
            "Unit": "Milliseconds",
        },
    ]

    try:
        cw_client.put_metric_data(
            Namespace=METRIC_NAMESPACE,
            MetricData=metric_data,
        )
        structured_log(
            "INFO",
            "MetricsPublisher",
            "Execution metrics published to CloudWatch",
            namespace=METRIC_NAMESPACE,
            anomalies_detected=anomalies_detected,
            alerts_sent=alerts_sent,
            collection_errors=collection_errors,
            execution_duration_ms=execution_duration_ms,
        )
    except Exception as exc:  # pylint: disable=broad-except
        structured_log(
            "WARNING",
            "MetricsPublisher",
            "Failed to publish execution metrics to CloudWatch",
            namespace=METRIC_NAMESPACE,
            error=str(exc),
        )
