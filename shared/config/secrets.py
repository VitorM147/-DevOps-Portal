"""
AWS Secrets Manager integration.

Implements Requirement 11.2: tokens and webhooks stored in Secrets Manager.
"""

import json
import logging
import os
import time
from typing import Optional

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

# Cache secrets for 5 minutes
_SECRET_CACHE_TTL = 300


class SecretsManager:
    """
    Loads and caches secrets from AWS Secrets Manager.

    Secrets are cached in memory to reduce API calls.
    """

    def __init__(self, client=None):
        self._client = client or boto3.client(
            "secretsmanager",
            region_name=os.environ.get("AWS_REGION", "us-east-1"),
        )
        self._cache: dict[str, tuple[str, float]] = {}  # name -> (value, fetched_at)

    def get_secret(self, secret_name: str) -> Optional[str]:
        """
        Retrieve a secret value by name.

        Returns the secret string, or None if not found.
        """
        # Check cache
        if secret_name in self._cache:
            value, fetched_at = self._cache[secret_name]
            if time.time() - fetched_at < _SECRET_CACHE_TTL:
                return value

        try:
            response = self._client.get_secret_value(SecretId=secret_name)
            secret_value = response.get("SecretString", "")
            self._cache[secret_name] = (secret_value, time.time())
            return secret_value
        except ClientError as e:
            error_code = e.response["Error"]["Code"]
            logger.error(
                json.dumps(
                    {
                        "component": "SecretsManager",
                        "message": "Failed to retrieve secret",
                        "secret_name": secret_name,
                        "error": error_code,
                    }
                )
            )
            return None

    def get_secret_json(self, secret_name: str) -> Optional[dict]:
        """Retrieve a secret and parse it as JSON."""
        value = self.get_secret(secret_name)
        if value is None:
            return None
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            logger.error(f"Secret {secret_name} is not valid JSON")
            return None

    def get_gitlab_token(self) -> Optional[str]:
        """Get GitLab API token from Secrets Manager."""
        return self.get_secret("dpsp-portal/gitlab-token")

    def get_teams_webhook_url(self) -> Optional[str]:
        """Get Microsoft Teams webhook URL from Secrets Manager."""
        return self.get_secret("dpsp-portal/teams-webhook-url")
