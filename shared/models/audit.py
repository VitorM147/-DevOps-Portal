"""
Audit domain models — events for compliance tracking.

Implements:
  - AuditEvent: entity stored in Audit_Table (DynamoDB) with 365-day TTL
  - AuditAction: enum for trackable actions
"""

import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class AuditAction(str, Enum):
    """Trackable actions in the audit system."""
    REQUEST_SUBMITTED = "request_submitted"
    REQUEST_APPROVED = "request_approved"
    REQUEST_REJECTED = "request_rejected"
    REQUEST_EXPIRED = "request_expired"
    OPERATION_STARTED = "operation_started"
    OPERATION_COMPLETED = "operation_completed"
    OPERATION_FAILED = "operation_failed"
    ACCESS_GRANTED = "access_granted"
    ACCESS_REVOKED = "access_revoked"
    NOTIFICATION_SENT = "notification_sent"
    CONFIG_RELOADED = "config_reloaded"


class AuditEvent(BaseModel):
    """
    Audit event stored in DynamoDB Audit_Table.

    PK: event_id
    SK: timestamp
    TTL: 365 days from creation
    """
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    action: AuditAction
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    protocol_number: Optional[str] = None
    actor_email: str
    actor_name: str
    service: str  # which microservice generated this event
    details: dict = Field(default_factory=dict)
    ip_address: Optional[str] = None
    ttl: Optional[int] = None  # Unix timestamp for DynamoDB TTL

    def compute_ttl(self) -> int:
        """Compute TTL as timestamp + 365 days in unix seconds."""
        from dateutil.parser import isoparse
        ts = isoparse(self.timestamp)
        return int(ts.timestamp()) + (365 * 86400)

    def with_ttl(self) -> "AuditEvent":
        """Return a copy with TTL computed."""
        self.ttl = self.compute_ttl()
        return self
