"""
ECR Service — high-level business logic for ECR repository management.

Orchestrates repository creation, lifecycle policies, access policies,
and tagging in a single operation.
"""

import json
import logging
from typing import Optional

from ecr_service.client import ECRClient
from shared.utils.errors import ConflictError

logger = logging.getLogger(__name__)


class ECRService:
    """
    High-level ECR operations for the DevOps Portal.

    Combines repository creation with lifecycle and access policies.
    """

    def __init__(self, client: ECRClient):
        self._client = client

    def create_repository(
        self,
        app_name: str,
        owner: str,
        product: str,
        target_account_ids: Optional[list[str]] = None,
    ) -> dict:
        """
        Create an ECR repository with full configuration.

        Implements Requirements 3.1, 3.2, 3.3, 3.4, 3.5.

        Parameters:
            app_name: Application name (used as repo name)
            owner: Team/user that owns this repo
            product: Product this app belongs to
            target_account_ids: AWS accounts that can pull from this repo

        Returns:
            Dict with repository_uri, repository_arn, repository_name

        Raises:
            ConflictError: If repository already exists (returns existing info)
        """
        # Tags per Requirement 3.4
        tags = {
            "app_name": app_name,
            "owner": owner,
            "product": product,
            "managed_by": "dpsp-devops-portal",
        }

        try:
            # Create repository
            result = self._client.create_repository(name=app_name, tags=tags)

            # Apply lifecycle policy (Requirement 3.2)
            self._client.set_lifecycle_policy(app_name)

            # Set cross-account access (Requirement 3.3)
            if target_account_ids:
                self._client.set_repository_policy(app_name, target_account_ids)

            logger.info(
                json.dumps(
                    {
                        "component": "ECRService",
                        "message": "ECR repository created",
                        "repository": app_name,
                        "uri": result["repository_uri"],
                    }
                )
            )

            return result

        except ConflictError:
            # Requirement 3.6: return existing info
            existing = self._client.get_repository(app_name)
            if existing:
                logger.info(
                    json.dumps(
                        {
                            "component": "ECRService",
                            "message": "ECR repository already exists, returning info",
                            "repository": app_name,
                        }
                    )
                )
                return existing
            raise
