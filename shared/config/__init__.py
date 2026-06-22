"""
Shared configuration management.

Loads configuration from S3 with caching (5 min) per Requirement 11.1/11.6.
Loads secrets from AWS Secrets Manager per Requirement 11.2.
"""

from shared.config.loader import ConfigLoader, get_config
from shared.config.secrets import SecretsManager

__all__ = ["ConfigLoader", "get_config", "SecretsManager"]
