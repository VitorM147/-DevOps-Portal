"""
AWS ECR client with assume-role support and retry logic.

Implements Requirement 3 for ECR operations.
"""

import json
import logging
import os
import time
from typing import Optional

import boto3
from botocore.exceptions import ClientError

from shared.utils.errors import ConflictError, ExternalServiceError

logger = logging.getLogger(__name__)

# Exponential backoff per requirement 14.6: 1s, 2s, 4s
_RETRY_ATTEMPTS = 3
_RETRY_BASE_DELAY = 1.0

# Default shared account for ECR
_SHARED_ACCOUNT_ID = "990365368476"


class ECRClient:
    """
    Client for AWS ECR operations with cross-account support.

    Uses STS AssumeRole to operate in the shared account where ECR
    repositories are centrally managed.
    """

    def __init__(
        self,
        role_arn: Optional[str] = None,
        region: str = "us-east-1",
        ecr_client=None,
    ):
        self._region = region
        self._role_arn = role_arn or os.environ.get("ECR_ROLE_ARN", "")
        self._ecr = ecr_client or self._get_ecr_client()

    def _get_ecr_client(self):
        """Get ECR client, optionally assuming a cross-account role."""
        if self._role_arn:
            sts = boto3.client("sts")
            credentials = sts.assume_role(
                RoleArn=self._role_arn,
                RoleSessionName="dpsp-portal-ecr-service",
            )["Credentials"]
            return boto3.client(
                "ecr",
                region_name=self._region,
                aws_access_key_id=credentials["AccessKeyId"],
                aws_secret_access_key=credentials["SecretAccessKey"],
                aws_session_token=credentials["SessionToken"],
            )
        return boto3.client("ecr", region_name=self._region)

    def _retry(self, operation, **kwargs):
        """Execute an operation with exponential backoff on throttling."""
        for attempt in range(1, _RETRY_ATTEMPTS + 1):
            try:
                return operation(**kwargs)
            except ClientError as e:
                error_code = e.response["Error"]["Code"]
                if error_code in ("ThrottlingException", "TooManyRequestsException"):
                    if attempt < _RETRY_ATTEMPTS:
                        delay = _RETRY_BASE_DELAY * (2 ** (attempt - 1))
                        logger.warning(
                            json.dumps(
                                {
                                    "component": "ECRClient",
                                    "message": "Throttled, retrying",
                                    "attempt": attempt,
                                    "delay": delay,
                                }
                            )
                        )
                        time.sleep(delay)
                        continue
                raise
        raise ExternalServiceError(
            message="ECR operation failed after retries", service="ECR"
        )

    def create_repository(
        self,
        name: str,
        tags: Optional[dict] = None,
    ) -> dict:
        """
        Create an ECR repository with image scanning enabled.

        Returns:
            Dict with repository URI and ARN.

        Raises:
            ConflictError if repository already exists.
        """
        try:
            tag_list = [{"Key": k, "Value": v} for k, v in (tags or {}).items()]

            response = self._retry(
                self._ecr.create_repository,
                repositoryName=name,
                imageScanningConfiguration={"scanOnPush": True},
                imageTagMutability="MUTABLE",
                tags=tag_list,
            )

            repo = response["repository"]
            return {
                "repository_uri": repo["repositoryUri"],
                "repository_arn": repo["repositoryArn"],
                "registry_id": repo["registryId"],
                "repository_name": repo["repositoryName"],
            }
        except ClientError as e:
            if e.response["Error"]["Code"] == "RepositoryAlreadyExistsException":
                # Return existing repo info (Requirement 3.6)
                existing = self.get_repository(name)
                if existing:
                    raise ConflictError(
                        message=f"ECR repository '{name}' already exists",
                        resource_type="ecr_repository",
                        resource_url=existing.get("repository_uri"),
                    )
                raise ConflictError(
                    message=f"ECR repository '{name}' already exists",
                    resource_type="ecr_repository",
                )
            raise ExternalServiceError(
                message=f"ECR create_repository failed: {e.response['Error']['Message']}",
                service="ECR",
            )

    def get_repository(self, name: str) -> Optional[dict]:
        """Get repository details by name. Returns None if not found."""
        try:
            response = self._ecr.describe_repositories(repositoryNames=[name])
            repos = response.get("repositories", [])
            if repos:
                repo = repos[0]
                return {
                    "repository_uri": repo["repositoryUri"],
                    "repository_arn": repo["repositoryArn"],
                    "repository_name": repo["repositoryName"],
                }
            return None
        except ClientError as e:
            if e.response["Error"]["Code"] == "RepositoryNotFoundException":
                return None
            raise

    def set_lifecycle_policy(self, repository_name: str) -> None:
        """
        Apply lifecycle policy: keep last 5 develop images, 10 release images.

        Implements Requirement 3.2.
        """
        policy = {
            "rules": [
                {
                    "rulePriority": 1,
                    "description": "Keep last 10 release images",
                    "selection": {
                        "tagStatus": "tagged",
                        "tagPrefixList": ["v", "release"],
                        "countType": "imageCountMoreThan",
                        "countNumber": 10,
                    },
                    "action": {"type": "expire"},
                },
                {
                    "rulePriority": 2,
                    "description": "Keep last 5 develop images",
                    "selection": {
                        "tagStatus": "tagged",
                        "tagPrefixList": ["develop"],
                        "countType": "imageCountMoreThan",
                        "countNumber": 5,
                    },
                    "action": {"type": "expire"},
                },
                {
                    "rulePriority": 10,
                    "description": "Remove untagged images after 7 days",
                    "selection": {
                        "tagStatus": "untagged",
                        "countType": "sinceImagePushed",
                        "countUnit": "days",
                        "countNumber": 7,
                    },
                    "action": {"type": "expire"},
                },
            ]
        }

        self._retry(
            self._ecr.put_lifecycle_policy,
            repositoryName=repository_name,
            lifecyclePolicyText=json.dumps(policy),
        )

    def set_repository_policy(
        self,
        repository_name: str,
        target_account_ids: list[str],
    ) -> None:
        """
        Configure cross-account access policy allowing pull from target accounts.

        Implements Requirement 3.3.
        """
        policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Sid": "AllowPullFromTargetAccounts",
                    "Effect": "Allow",
                    "Principal": {
                        "AWS": [
                            f"arn:aws:iam::{account_id}:root"
                            for account_id in target_account_ids
                        ]
                    },
                    "Action": [
                        "ecr:GetDownloadUrlForLayer",
                        "ecr:BatchGetImage",
                        "ecr:BatchCheckLayerAvailability",
                    ],
                }
            ],
        }

        self._retry(
            self._ecr.set_repository_policy,
            repositoryName=repository_name,
            policyText=json.dumps(policy),
        )
