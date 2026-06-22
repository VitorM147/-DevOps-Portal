"""
Request state machine — defines valid transitions and operation sequences.

Implements Requirement 6.1: execute operations in defined sequence.
"""

from typing import Optional

from shared.models.request import OperationType, RequestStatus, RequestType

# Operation sequences per request type
OPERATION_SEQUENCES: dict[RequestType, list[OperationType]] = {
    RequestType.CREATE_PROJECT: [
        OperationType.CREATE_SUBGROUP,
        OperationType.CREATE_REPOSITORY,
        OperationType.CREATE_ECR_REPOSITORY,
        OperationType.GENERATE_ARGOCD_MANIFESTS,
        OperationType.CREATE_MERGE_REQUEST,
        OperationType.SEND_NOTIFICATION,
    ],
    RequestType.CREATE_REPO: [
        OperationType.CREATE_REPOSITORY,
        OperationType.CREATE_ECR_REPOSITORY,
        OperationType.SEND_NOTIFICATION,
    ],
    RequestType.GRANT_ACCESS: [
        OperationType.GRANT_ACCESS,
        OperationType.SEND_NOTIFICATION,
    ],
    RequestType.REVOKE_ACCESS: [
        OperationType.REVOKE_ACCESS,
        OperationType.SEND_NOTIFICATION,
    ],
}

# Timeouts per operation type (seconds) — Requirement 6.6
OPERATION_TIMEOUTS: dict[OperationType, int] = {
    OperationType.CREATE_SUBGROUP: 120,        # GitLab
    OperationType.CREATE_REPOSITORY: 120,      # GitLab
    OperationType.CREATE_ECR_REPOSITORY: 60,   # AWS ECR
    OperationType.GENERATE_ARGOCD_MANIFESTS: 180,  # ArgoCD
    OperationType.CREATE_MERGE_REQUEST: 120,   # GitLab
    OperationType.GRANT_ACCESS: 120,           # GitLab
    OperationType.REVOKE_ACCESS: 120,          # GitLab
    OperationType.SEND_NOTIFICATION: 30,       # Teams
}

# Valid state transitions
VALID_TRANSITIONS: dict[RequestStatus, set[RequestStatus]] = {
    RequestStatus.PENDING_APPROVAL: {
        RequestStatus.APPROVED,
        RequestStatus.REJECTED,
        RequestStatus.EXPIRED,
        RequestStatus.CANCELLED,
    },
    RequestStatus.APPROVED: {
        RequestStatus.IN_PROGRESS,
    },
    RequestStatus.IN_PROGRESS: {
        RequestStatus.COMPLETED,
        RequestStatus.FAILED,
        RequestStatus.PARTIAL_FAILURE,
    },
    RequestStatus.FAILED: {
        RequestStatus.IN_PROGRESS,  # retry
    },
    RequestStatus.PARTIAL_FAILURE: {
        RequestStatus.IN_PROGRESS,  # retry
    },
}


def get_operations_for_request(request_type: RequestType) -> list[OperationType]:
    """Get the ordered sequence of operations for a request type."""
    return OPERATION_SEQUENCES.get(request_type, [])


def get_timeout_for_operation(operation: OperationType) -> int:
    """Get the timeout in seconds for an operation type."""
    return OPERATION_TIMEOUTS.get(operation, 60)


def can_transition(
    current: RequestStatus, target: RequestStatus
) -> bool:
    """Check if a state transition is valid."""
    valid = VALID_TRANSITIONS.get(current, set())
    return target in valid
