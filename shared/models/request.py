"""
Request domain models — core entities for the Portal DevOps DPSP.

Implements:
  - Request: main entity stored in Request_Table (DynamoDB)
  - RequestStatus: enum for request lifecycle states
  - RequestType: enum for supported operation types
  - ExecutionResult: outcome of orchestrated operations
"""

import re
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class RequestStatus(str, Enum):
    """Lifecycle states for a request."""
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL_FAILURE = "partial_failure"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class RequestType(str, Enum):
    """Types of request the portal supports."""
    CREATE_PROJECT = "criar-projeto"
    CREATE_REPO = "criar-repo"
    GRANT_ACCESS = "liberar-acesso"
    REVOKE_ACCESS = "revogar-acesso"


class OperationType(str, Enum):
    """Individual operations that compose a request."""
    CREATE_SUBGROUP = "create_subgroup"
    CREATE_REPOSITORY = "create_repository"
    CREATE_ECR_REPOSITORY = "create_ecr_repository"
    GENERATE_ARGOCD_MANIFESTS = "generate_argocd_manifests"
    CREATE_MERGE_REQUEST = "create_merge_request"
    GRANT_ACCESS = "grant_access"
    REVOKE_ACCESS = "revoke_access"
    SEND_NOTIFICATION = "send_notification"


class OperationResult(BaseModel):
    """Result of a single operation within a request execution."""
    operation: OperationType
    status: str = "pending"  # pending | success | failed | skipped
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    output: Optional[dict] = None
    error: Optional[str] = None


class ExecutionResult(BaseModel):
    """Aggregated results of all operations for a request."""
    operations: list[OperationResult] = Field(default_factory=list)
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    total_duration_ms: Optional[int] = None


class RequestParameters(BaseModel):
    """Parameters for a request, varying by request type."""
    # Common
    project_name: Optional[str] = None
    description: Optional[str] = None

    # create-project / create-repo
    project_type: Optional[str] = None  # backend, frontend, library, infra
    team: Optional[str] = None
    aws_account_id: Optional[str] = None
    environment: Optional[str] = None  # DEV, QA, PRD

    # access management
    target_user_email: Optional[str] = None
    target_project_path: Optional[str] = None
    access_level: Optional[str] = None  # Reporter, Developer, Maintainer
    expiration_days: Optional[int] = None

    @field_validator("project_name")
    @classmethod
    def validate_project_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if not re.match(r"^[a-z0-9]+(?:-[a-z0-9]+)*$", v):
            raise ValueError(
                "project_name must be kebab-case (lowercase alphanumeric with hyphens)"
            )
        if len(v) > 100:
            raise ValueError("project_name must not exceed 100 characters")
        return v

    @field_validator("aws_account_id")
    @classmethod
    def validate_aws_account_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if not re.match(r"^\d{12}$", v):
            raise ValueError("aws_account_id must be exactly 12 digits")
        return v


class Request(BaseModel):
    """
    Main request entity stored in DynamoDB Request_Table.

    PK: protocol_number
    SK: created_at
    """
    protocol_number: str = Field(default_factory=lambda: str(uuid.uuid4())[:8].upper())
    request_type: RequestType
    status: RequestStatus = RequestStatus.PENDING_APPROVAL
    requester_email: str
    requester_name: str
    parameters: RequestParameters
    execution_results: Optional[ExecutionResult] = None
    approver_email: Optional[str] = None
    approver_name: Optional[str] = None
    approved_at: Optional[str] = None
    rejected_at: Optional[str] = None
    rejection_reason: Optional[str] = None
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    updated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    expires_at: Optional[str] = None  # ISO 8601 — set to created_at + 24h

    @field_validator("requester_email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v):
            raise ValueError("Invalid email format")
        return v.lower()
