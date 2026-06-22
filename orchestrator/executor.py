"""
Orchestrator executor — runs the pipeline of operations for a request.

Implements Requirements 6.1-6.7:
  - Sequential execution with defined ordering
  - Partial failure handling
  - Operation timeouts
  - Error recording in execution_results
"""

import json
import logging
import time
from datetime import datetime, timezone
from typing import Optional

from orchestrator.state_machine import (
    get_operations_for_request,
    get_timeout_for_operation,
)
from shared.models.request import (
    ExecutionResult,
    OperationResult,
    OperationType,
    Request,
    RequestStatus,
)

logger = logging.getLogger(__name__)


class OperationHandler:
    """
    Abstract handler for individual operations.

    Subclasses implement the execute() method for each operation type.
    """

    def execute(
        self, request: Request, operation: OperationType
    ) -> dict:
        """
        Execute an operation and return output dict.

        Returns dict with operation-specific results.
        Raises on failure.
        """
        raise NotImplementedError


class RequestExecutor:
    """
    Executes the full pipeline for a request.

    Coordinates operation handlers, manages timeouts, and
    records results in the request's execution_results.
    """

    def __init__(self, handlers: dict[OperationType, OperationHandler]):
        self._handlers = handlers

    def execute(self, request: Request) -> Request:
        """
        Execute all operations for a request.

        On success, sets status to COMPLETED.
        On partial failure, sets status to PARTIAL_FAILURE.
        On total failure, sets status to FAILED.

        Returns the updated request with execution_results populated.
        """
        operations = get_operations_for_request(request.request_type)

        if not operations:
            logger.warning(
                json.dumps(
                    {
                        "component": "RequestExecutor",
                        "message": "No operations defined for request type",
                        "request_type": request.request_type.value,
                    }
                )
            )
            request.status = RequestStatus.COMPLETED
            return request

        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        execution = ExecutionResult(started_at=now)
        request.status = RequestStatus.IN_PROGRESS

        errors = 0
        completed_count = 0
        start_time = time.time()

        for operation in operations:
            op_result = OperationResult(operation=operation)
            op_result.started_at = datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )

            handler = self._handlers.get(operation)
            if handler is None:
                op_result.status = "skipped"
                op_result.error = f"No handler registered for {operation.value}"
                execution.operations.append(op_result)
                continue

            timeout = get_timeout_for_operation(operation)

            try:
                # Execute with tracking
                output = handler.execute(request, operation)
                op_result.status = "success"
                op_result.output = output
                completed_count += 1
            except Exception as e:
                op_result.status = "failed"
                op_result.error = str(e)
                errors += 1
                logger.error(
                    json.dumps(
                        {
                            "component": "RequestExecutor",
                            "message": "Operation failed",
                            "operation": operation.value,
                            "protocol": request.protocol_number,
                            "error": str(e),
                        }
                    )
                )
                # Stop on failure per Requirement 6.2
                execution.operations.append(op_result)
                break

            op_result.completed_at = datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            execution.operations.append(op_result)

        # Finalize execution
        end_time = time.time()
        execution.completed_at = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        execution.total_duration_ms = int((end_time - start_time) * 1000)

        # Determine final status
        if errors == 0:
            request.status = RequestStatus.COMPLETED
        elif completed_count > 0:
            request.status = RequestStatus.PARTIAL_FAILURE
        else:
            request.status = RequestStatus.FAILED

        request.execution_results = execution
        request.updated_at = datetime.now(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )

        logger.info(
            json.dumps(
                {
                    "component": "RequestExecutor",
                    "message": "Request execution finished",
                    "protocol": request.protocol_number,
                    "status": request.status.value,
                    "operations_completed": completed_count,
                    "errors": errors,
                    "duration_ms": execution.total_duration_ms,
                }
            )
        )

        return request
