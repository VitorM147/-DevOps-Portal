"""
Approval Service — manages approval flows via Microsoft Teams.

Implements Requirements 5.1-5.7.
"""

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests

from approval_service.adaptive_cards import build_approval_card
from shared.models.request import Request, RequestStatus
from shared.utils.errors import ExternalServiceError

logger = logging.getLogger(__name__)

# Approval timeout (Requirement 5.7)
_APPROVAL_TIMEOUT_HOURS = 24
_SEND_RETRIES = 3


class ApprovalService:
    """
    Manages the approval workflow for requests.

    Sends Adaptive Cards to Teams, processes callbacks, and handles expiration.
    """

    def __init__(self, webhook_url: str, callback_base_url: str):
        """
        Args:
            webhook_url: Microsoft Teams incoming webhook URL
            callback_base_url: Base URL for webhook callbacks (e.g., API Gateway)
        """
        self._webhook_url = webhook_url
        self._callback_base_url = callback_base_url

    def send_approval_request(self, request: Request) -> dict:
        """
        Send an Adaptive Card to Teams for approval.

        Implements Requirements 5.1, 5.2, 5.3.

        Returns:
            Dict with sent_at, expires_at, success status
        """
        # Build Adaptive Card (Requirement 5.2, 5.3)
        card = build_approval_card(
            request=request,
            callback_base_url=self._callback_base_url,
        )

        # Send to Teams with retry
        payload = {
            "type": "message",
            "attachments": [
                {
                    "contentType": "application/vnd.microsoft.card.adaptive",
                    "contentUrl": None,
                    "content": card,
                }
            ],
        }

        sent_at = datetime.now(timezone.utc)
        expires_at = sent_at + timedelta(hours=_APPROVAL_TIMEOUT_HOURS)

        success = self._send_to_teams(payload)

        if not success:
            raise ExternalServiceError(
                message="Failed to send approval card to Teams after retries",
                service="Microsoft Teams",
            )

        return {
            "sent_at": sent_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "expires_at": expires_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "success": True,
        }

    def process_approval(
        self,
        request: Request,
        approver_email: str,
        approver_name: str,
    ) -> Request:
        """
        Process an approval callback.

        Implements Requirements 5.4, 5.6.
        """
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        request.status = RequestStatus.APPROVED
        request.approver_email = approver_email
        request.approver_name = approver_name
        request.approved_at = now
        request.updated_at = now

        logger.info(
            json.dumps(
                {
                    "component": "ApprovalService",
                    "message": "Request approved",
                    "protocol": request.protocol_number,
                    "approver": approver_email,
                }
            )
        )

        return request

    def process_rejection(
        self,
        request: Request,
        approver_email: str,
        approver_name: str,
        reason: str = "",
    ) -> Request:
        """
        Process a rejection callback.

        Implements Requirement 5.5.
        """
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        request.status = RequestStatus.REJECTED
        request.approver_email = approver_email
        request.approver_name = approver_name
        request.rejected_at = now
        request.rejection_reason = reason
        request.updated_at = now

        logger.info(
            json.dumps(
                {
                    "component": "ApprovalService",
                    "message": "Request rejected",
                    "protocol": request.protocol_number,
                    "approver": approver_email,
                    "reason": reason,
                }
            )
        )

        return request

    def expire_request(self, request: Request) -> Request:
        """
        Expire a request that wasn't approved within timeout.

        Implements Requirement 5.7.
        """
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        request.status = RequestStatus.EXPIRED
        request.updated_at = now

        logger.info(
            json.dumps(
                {
                    "component": "ApprovalService",
                    "message": "Request expired",
                    "protocol": request.protocol_number,
                }
            )
        )

        return request

    def is_expired(self, request: Request) -> bool:
        """Check if a pending request has exceeded the timeout."""
        if request.status != RequestStatus.PENDING_APPROVAL:
            return False

        if not request.expires_at:
            return False

        from dateutil.parser import isoparse

        expires = isoparse(request.expires_at)
        return datetime.now(timezone.utc) > expires

    def _send_to_teams(self, payload: dict) -> bool:
        """
        Send payload to Teams webhook with retry.

        Returns True if successful.
        """
        for attempt in range(1, _SEND_RETRIES + 1):
            try:
                response = requests.post(
                    self._webhook_url,
                    json=payload,
                    timeout=30,
                    headers={"Content-Type": "application/json"},
                )
                if response.status_code == 200:
                    return True

                logger.warning(
                    json.dumps(
                        {
                            "component": "ApprovalService",
                            "message": "Teams webhook returned non-200",
                            "status": response.status_code,
                            "attempt": attempt,
                        }
                    )
                )
            except requests.RequestException as e:
                logger.warning(
                    json.dumps(
                        {
                            "component": "ApprovalService",
                            "message": "Teams webhook request failed",
                            "error": str(e),
                            "attempt": attempt,
                        }
                    )
                )

        return False
