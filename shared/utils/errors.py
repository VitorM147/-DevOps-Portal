"""
Shared error hierarchy for DPSP DevOps Portal.

Implements structured error responses per Requirement 14.
"""

from typing import Optional


class PortalError(Exception):
    """Base exception for all portal errors."""

    status_code: int = 500
    error_code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, details: Optional[dict] = None):
        self.message = message
        self.details = details or {}
        super().__init__(message)

    def to_response(self) -> dict:
        """Convert to API error response dict."""
        return {
            "error": self.error_code,
            "message": self.message,
            "details": self.details,
        }


class ValidationError(PortalError):
    """HTTP 400 — Invalid input data."""

    status_code = 400
    error_code = "VALIDATION_ERROR"

    def __init__(self, message: str, field_errors: Optional[dict] = None):
        super().__init__(message, details={"field_errors": field_errors or {}})


class ConflictError(PortalError):
    """HTTP 409 — Resource already exists."""

    status_code = 409
    error_code = "CONFLICT"

    def __init__(
        self, message: str, resource_type: str, resource_url: Optional[str] = None
    ):
        details = {"resource_type": resource_type}
        if resource_url:
            details["existing_url"] = resource_url
        super().__init__(message, details=details)


class ExternalServiceError(PortalError):
    """HTTP 502 — External service unavailable."""

    status_code = 502
    error_code = "EXTERNAL_SERVICE_ERROR"

    def __init__(self, message: str, service: str, retry_after: int = 30):
        super().__init__(
            message, details={"service": service, "retry_after": retry_after}
        )


class TimeoutError(PortalError):
    """HTTP 504 — Operation timeout."""

    status_code = 504
    error_code = "TIMEOUT"

    def __init__(self, message: str, operation: str, timeout_seconds: int):
        super().__init__(
            message,
            details={"operation": operation, "timeout_seconds": timeout_seconds},
        )


class NotFoundError(PortalError):
    """HTTP 404 — Resource not found."""

    status_code = 404
    error_code = "NOT_FOUND"


class ForbiddenError(PortalError):
    """HTTP 403 — Insufficient permissions."""

    status_code = 403
    error_code = "FORBIDDEN"
