"""
S3-based configuration loader with caching.

Implements Requirement 11.1 (load from S3) and 11.6 (auto-reload within 5 minutes).
"""

import json
import logging
import os
import time
from typing import Any, Optional

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

# Cache TTL in seconds (5 minutes per requirement 15.6)
_CACHE_TTL = 300


class ConfigLoader:
    """
    Loads and caches JSON configuration from S3.

    Configuration is reloaded automatically when the cache expires (every 5 min).
    """

    def __init__(
        self,
        bucket: Optional[str] = None,
        key: Optional[str] = None,
        s3_client=None,
    ):
        self._bucket = bucket or os.environ.get("CONFIG_BUCKET", "dpsp-portal-config")
        self._key = key or os.environ.get("CONFIG_KEY", "portal-config.json")
        self._s3 = s3_client or boto3.client("s3")
        self._config: dict = {}
        self._loaded_at: float = 0

    @property
    def is_stale(self) -> bool:
        """True if cache has expired and needs refresh."""
        return time.time() - self._loaded_at > _CACHE_TTL

    def load(self) -> dict:
        """
        Load configuration from S3 (or return cached version if fresh).

        Returns the full config dict. Falls back to empty dict on error.
        """
        if not self.is_stale and self._config:
            return self._config

        try:
            response = self._s3.get_object(Bucket=self._bucket, Key=self._key)
            body = response["Body"].read().decode("utf-8")
            self._config = json.loads(body)
            self._loaded_at = time.time()
            logger.info(
                json.dumps(
                    {
                        "component": "ConfigLoader",
                        "message": "Configuration loaded from S3",
                        "bucket": self._bucket,
                        "key": self._key,
                    }
                )
            )
        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            logger.warning(
                json.dumps(
                    {
                        "component": "ConfigLoader",
                        "message": "Failed to load config from S3, using cached/defaults",
                        "error": error_code,
                        "bucket": self._bucket,
                        "key": self._key,
                    }
                )
            )
            if not self._config:
                self._config = self._defaults()
        except (json.JSONDecodeError, Exception) as e:
            logger.warning(
                json.dumps(
                    {
                        "component": "ConfigLoader",
                        "message": "Invalid config JSON, using defaults",
                        "error": str(e),
                    }
                )
            )
            if not self._config:
                self._config = self._defaults()

        return self._config

    def get(self, key: str, default: Any = None) -> Any:
        """Get a specific config value by dot-notation key (e.g., 'gitlab.base_url')."""
        config = self.load()
        parts = key.split(".")
        current = config
        for part in parts:
            if isinstance(current, dict):
                current = current.get(part)
            else:
                return default
            if current is None:
                return default
        return current

    def reload(self) -> dict:
        """Force reload from S3, bypassing cache."""
        self._loaded_at = 0
        return self.load()

    @staticmethod
    def _defaults() -> dict:
        """Default configuration when S3 file is not available."""
        return {
            "gitlab": {
                "base_url": "https://gitlab.dpsp.com.br",
                "parent_group": "grupo-dpsp",
            },
            "ecr": {
                "shared_account_id": "990365368476",
                "region": "us-east-1",
            },
            "approval": {
                "timeout_hours": 24,
            },
            "rate_limit": {
                "requests_per_minute": 1000,
            },
        }


# Singleton instance
_instance: Optional[ConfigLoader] = None


def get_config() -> ConfigLoader:
    """Get the singleton ConfigLoader instance."""
    global _instance
    if _instance is None:
        _instance = ConfigLoader()
    return _instance
