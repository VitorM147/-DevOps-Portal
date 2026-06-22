"""
ConfigLoader — loads and validates threshold configuration from S3.

On missing file (NoSuchKey) or invalid/schema-broken JSON, returns a
ThresholdConfig with default values and emits a structured JSON log.
"""

import json
import logging
from botocore.exceptions import ClientError

from finops_bot.models import ThresholdConfig, ExceptionRule

logger = logging.getLogger(__name__)

# Default threshold values
_DEFAULT_WARNING_PCT = 20.0
_DEFAULT_CRITICAL_PCT = 50.0
_DEFAULT_EMERGENCY_PCT = 100.0


def _log_structured(level: str, message: str, **kwargs) -> None:
    """Emit a structured JSON log entry at the given level."""
    log_entry = {"level": level, "component": "ConfigLoader", "message": message, **kwargs}
    if level == "WARNING":
        logger.warning(json.dumps(log_entry))
    elif level == "ERROR":
        logger.error(json.dumps(log_entry))


def _default_config() -> ThresholdConfig:
    """Return a ThresholdConfig populated with default values."""
    return ThresholdConfig(
        global_warning_pct=_DEFAULT_WARNING_PCT,
        global_critical_pct=_DEFAULT_CRITICAL_PCT,
        global_emergency_pct=_DEFAULT_EMERGENCY_PCT,
    )


def _parse_config(raw: dict) -> ThresholdConfig:
    """
    Map a validated dict (from JSON) onto a ThresholdConfig.

    Raises TypeError or KeyError if required nested structures are wrong.
    """
    global_section = raw.get("global", {})

    # Validate types for global values when present
    for key in ("warning_pct", "critical_pct", "emergency_pct"):
        if key in global_section and not isinstance(global_section[key], (int, float)):
            raise TypeError(f"global.{key} must be numeric, got {type(global_section[key])}")

    global_warning = float(global_section.get("warning_pct", _DEFAULT_WARNING_PCT))
    global_critical = float(global_section.get("critical_pct", _DEFAULT_CRITICAL_PCT))
    global_emergency = float(global_section.get("emergency_pct", _DEFAULT_EMERGENCY_PCT))

    # per_account: { account_id -> { "warning_pct": float } }
    per_account_raw = raw.get("per_account", {})
    if not isinstance(per_account_raw, dict):
        raise TypeError("per_account must be a dict")
    per_account: dict[str, float] = {}
    for account_id, cfg in per_account_raw.items():
        if not isinstance(cfg, dict):
            raise TypeError(f"per_account[{account_id!r}] must be a dict")
        if "warning_pct" in cfg and not isinstance(cfg["warning_pct"], (int, float)):
            raise TypeError(f"per_account[{account_id!r}].warning_pct must be numeric")
        per_account[account_id] = float(cfg.get("warning_pct", _DEFAULT_WARNING_PCT))

    # per_service: { service_name -> { "warning_pct": float } }
    per_service_raw = raw.get("per_service", {})
    if not isinstance(per_service_raw, dict):
        raise TypeError("per_service must be a dict")
    per_service: dict[str, float] = {}
    for service_name, cfg in per_service_raw.items():
        if not isinstance(cfg, dict):
            raise TypeError(f"per_service[{service_name!r}] must be a dict")
        if "warning_pct" in cfg and not isinstance(cfg["warning_pct"], (int, float)):
            raise TypeError(f"per_service[{service_name!r}].warning_pct must be numeric")
        per_service[service_name] = float(cfg.get("warning_pct", _DEFAULT_WARNING_PCT))

    # per_account_service: { "account_id#service_name" -> { "warning_pct": float } }
    per_account_service_raw = raw.get("per_account_service", {})
    if not isinstance(per_account_service_raw, dict):
        raise TypeError("per_account_service must be a dict")
    per_account_service: dict[str, float] = {}
    for key, cfg in per_account_service_raw.items():
        if not isinstance(cfg, dict):
            raise TypeError(f"per_account_service[{key!r}] must be a dict")
        if "warning_pct" in cfg and not isinstance(cfg["warning_pct"], (int, float)):
            raise TypeError(f"per_account_service[{key!r}].warning_pct must be numeric")
        per_account_service[key] = float(cfg.get("warning_pct", _DEFAULT_WARNING_PCT))

    # exceptions: list of { account_id, service_name, reason }
    exceptions_raw = raw.get("exceptions", [])
    if not isinstance(exceptions_raw, list):
        raise TypeError("exceptions must be a list")
    exceptions: list[ExceptionRule] = []
    for item in exceptions_raw:
        if not isinstance(item, dict):
            raise TypeError("each exception entry must be a dict")
        # All three fields are required in each exception entry
        account_id = item["account_id"]
        service_name = item["service_name"]
        reason = item["reason"]
        exceptions.append(ExceptionRule(
            account_id=str(account_id),
            service_name=str(service_name),
            reason=str(reason),
        ))

    return ThresholdConfig(
        global_warning_pct=global_warning,
        global_critical_pct=global_critical,
        global_emergency_pct=global_emergency,
        per_account=per_account,
        per_service=per_service,
        per_account_service=per_account_service,
        exceptions=exceptions,
    )


def load_config(s3_client, bucket: str, key: str) -> ThresholdConfig:
    """
    Load and validate thresholds.json from S3.

    Returns ThresholdConfig with default values when:
      - The object does not exist (NoSuchKey) → WARNING log
      - The body is not valid JSON or schema is wrong → ERROR log

    Returns fully populated ThresholdConfig when the file is valid.
    """
    # --- Fetch from S3 ---
    try:
        response = s3_client.get_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code", "")
        if error_code == "NoSuchKey":
            _log_structured(
                "WARNING",
                "Config file not found in S3; using default thresholds",
                bucket=bucket,
                key=key,
            )
        else:
            _log_structured(
                "ERROR",
                "Unexpected S3 error loading config; using default thresholds",
                bucket=bucket,
                key=key,
                error_code=error_code,
                error_message=str(exc),
            )
        return _default_config()

    # --- Parse JSON ---
    try:
        body = response["Body"].read()
        raw = json.loads(body)
    except (json.JSONDecodeError, ValueError, UnicodeDecodeError) as exc:
        _log_structured(
            "ERROR",
            "Config file contains invalid JSON; using default thresholds",
            bucket=bucket,
            key=key,
            error=str(exc),
        )
        return _default_config()

    # --- Validate: must be a dict ---
    if not isinstance(raw, dict):
        _log_structured(
            "ERROR",
            "Config file root must be a JSON object; using default thresholds",
            bucket=bucket,
            key=key,
        )
        return _default_config()

    # --- Map to ThresholdConfig ---
    try:
        config = _parse_config(raw)
    except (TypeError, KeyError, ValueError) as exc:
        _log_structured(
            "ERROR",
            "Config file schema is invalid; using default thresholds",
            bucket=bucket,
            key=key,
            error=str(exc),
        )
        return _default_config()

    return config
