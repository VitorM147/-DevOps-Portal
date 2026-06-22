"""
GitLab API client with error handling and retry logic.

Implements Requirements 2.1-2.8 for GitLab operations.
"""

import json
import logging
import time
from typing import Any, Optional
from urllib.parse import quote

import requests

from shared.utils.errors import ConflictError, ExternalServiceError, ValidationError

logger = logging.getLogger(__name__)

# Default timeouts per requirement 6.6 (GitLab: 120s)
_DEFAULT_TIMEOUT = 120
_RETRY_ATTEMPTS = 3
_RETRY_BASE_DELAY = 1.0


class GitLabClient:
    """
    Client for GitLab API v4 with error handling and retry logic.

    Handles:
      - Authentication via private token
      - Rate limiting (429 responses) with exponential backoff
      - Conflict detection (409 responses)
      - Structured error logging
    """

    def __init__(self, base_url: str, token: str):
        self.base_url = base_url.rstrip("/")
        self.api_url = f"{self.base_url}/api/v4"
        self._session = requests.Session()
        self._session.headers.update(
            {
                "PRIVATE-TOKEN": token,
                "Content-Type": "application/json",
            }
        )

    def _request(
        self,
        method: str,
        endpoint: str,
        params: Optional[dict] = None,
        json_data: Optional[dict] = None,
        timeout: int = _DEFAULT_TIMEOUT,
    ) -> requests.Response:
        """
        Make an HTTP request to GitLab API with retry and error handling.

        Retries on 429 (rate limit) and 5xx errors with exponential backoff.
        """
        url = f"{self.api_url}{endpoint}"

        for attempt in range(1, _RETRY_ATTEMPTS + 1):
            try:
                response = self._session.request(
                    method=method,
                    url=url,
                    params=params,
                    json=json_data,
                    timeout=timeout,
                )

                # Success
                if response.status_code < 400:
                    return response

                # Rate limiting — retry with backoff
                if response.status_code == 429:
                    retry_after = int(response.headers.get("Retry-After", 5))
                    logger.warning(
                        json.dumps(
                            {
                                "component": "GitLabClient",
                                "message": "Rate limited",
                                "attempt": attempt,
                                "retry_after": retry_after,
                                "endpoint": endpoint,
                            }
                        )
                    )
                    if attempt < _RETRY_ATTEMPTS:
                        time.sleep(retry_after)
                        continue

                # Conflict — resource already exists
                if response.status_code == 409:
                    raise ConflictError(
                        message=f"Resource already exists: {endpoint}",
                        resource_type="gitlab_resource",
                        resource_url=self._extract_existing_url(response),
                    )

                # Client error (4xx) — not retryable
                if 400 <= response.status_code < 500:
                    error_body = self._safe_json(response)
                    raise ValidationError(
                        message=error_body.get(
                            "message", f"GitLab API error: {response.status_code}"
                        ),
                        field_errors=error_body.get("errors", {}),
                    )

                # Server error (5xx) — retry with backoff
                if response.status_code >= 500:
                    if attempt < _RETRY_ATTEMPTS:
                        delay = _RETRY_BASE_DELAY * (2 ** (attempt - 1))
                        logger.warning(
                            json.dumps(
                                {
                                    "component": "GitLabClient",
                                    "message": "Server error, retrying",
                                    "status": response.status_code,
                                    "attempt": attempt,
                                    "delay": delay,
                                }
                            )
                        )
                        time.sleep(delay)
                        continue
                    raise ExternalServiceError(
                        message=f"GitLab server error: {response.status_code}",
                        service="GitLab",
                    )

            except requests.Timeout:
                if attempt < _RETRY_ATTEMPTS:
                    delay = _RETRY_BASE_DELAY * (2 ** (attempt - 1))
                    time.sleep(delay)
                    continue
                raise ExternalServiceError(
                    message=f"GitLab API timeout after {timeout}s",
                    service="GitLab",
                    retry_after=60,
                )
            except requests.ConnectionError:
                if attempt < _RETRY_ATTEMPTS:
                    delay = _RETRY_BASE_DELAY * (2 ** (attempt - 1))
                    time.sleep(delay)
                    continue
                raise ExternalServiceError(
                    message="Unable to connect to GitLab",
                    service="GitLab",
                )

        # Should not reach here, but just in case
        raise ExternalServiceError(
            message="GitLab API request failed after all retries",
            service="GitLab",
        )

    def _safe_json(self, response: requests.Response) -> dict:
        """Safely parse response JSON."""
        try:
            return response.json()
        except (json.JSONDecodeError, ValueError):
            return {"message": response.text}

    def _extract_existing_url(self, response: requests.Response) -> Optional[str]:
        """Try to extract existing resource URL from conflict response."""
        body = self._safe_json(response)
        return body.get("web_url") or body.get("existing", {}).get("web_url")

    # -----------------------------------------------------------------------
    # Subgroup operations
    # -----------------------------------------------------------------------

    def get_group(self, group_path: str) -> Optional[dict]:
        """Get a group by its full path. Returns None if not found."""
        encoded = quote(group_path, safe="")
        try:
            response = self._request("GET", f"/groups/{encoded}")
            return response.json()
        except ValidationError:
            return None

    def create_subgroup(
        self,
        parent_id: int,
        name: str,
        path: str,
        description: str = "",
        visibility: str = "private",
    ) -> dict:
        """
        Create a subgroup under a parent group.

        Raises ConflictError if subgroup already exists.
        """
        payload = {
            "name": name,
            "path": path,
            "parent_id": parent_id,
            "description": description,
            "visibility": visibility,
        }
        response = self._request("POST", "/groups", json_data=payload)
        return response.json()

    def add_group_member(
        self, group_id: int, user_id: int, access_level: int
    ) -> dict:
        """
        Add a member to a group.

        Access levels: 10=Guest, 20=Reporter, 30=Developer, 40=Maintainer, 50=Owner
        """
        payload = {
            "user_id": user_id,
            "access_level": access_level,
        }
        response = self._request(
            "POST", f"/groups/{group_id}/members", json_data=payload
        )
        return response.json()

    def remove_group_member(self, group_id: int, user_id: int) -> None:
        """Remove a member from a group."""
        self._request("DELETE", f"/groups/{group_id}/members/{user_id}")

    # -----------------------------------------------------------------------
    # Repository operations
    # -----------------------------------------------------------------------

    def create_project(
        self,
        namespace_id: int,
        name: str,
        path: str,
        description: str = "",
        visibility: str = "private",
        initialize_with_readme: bool = True,
    ) -> dict:
        """
        Create a new project (repository) in a namespace.

        Raises ConflictError if project already exists.
        """
        payload = {
            "name": name,
            "path": path,
            "namespace_id": namespace_id,
            "description": description,
            "visibility": visibility,
            "initialize_with_readme": initialize_with_readme,
            "compliance_framework_setting": {"framework": "default"},
        }
        response = self._request("POST", "/projects", json_data=payload)
        return response.json()

    def protect_branch(
        self,
        project_id: int,
        branch: str = "main",
        push_access_level: int = 40,
        merge_access_level: int = 30,
    ) -> dict:
        """Configure branch protection rules."""
        payload = {
            "name": branch,
            "push_access_level": push_access_level,
            "merge_access_level": merge_access_level,
            "allow_force_push": False,
        }
        response = self._request(
            "POST",
            f"/projects/{project_id}/protected_branches",
            json_data=payload,
        )
        return response.json()

    def set_ci_variable(
        self,
        project_id: int,
        key: str,
        value: str,
        protected: bool = True,
        masked: bool = False,
    ) -> dict:
        """Add or update a CI/CD variable on a project."""
        payload = {
            "key": key,
            "value": value,
            "protected": protected,
            "masked": masked,
            "variable_type": "env_var",
        }
        response = self._request(
            "POST",
            f"/projects/{project_id}/variables",
            json_data=payload,
        )
        return response.json()

    def create_file(
        self,
        project_id: int,
        file_path: str,
        content: str,
        branch: str = "main",
        commit_message: str = "Initial commit via DevOps Portal",
    ) -> dict:
        """Create a file in a repository."""
        encoded_path = quote(file_path, safe="")
        payload = {
            "branch": branch,
            "content": content,
            "commit_message": commit_message,
        }
        response = self._request(
            "POST",
            f"/projects/{project_id}/repository/files/{encoded_path}",
            json_data=payload,
        )
        return response.json()

    # -----------------------------------------------------------------------
    # User lookup
    # -----------------------------------------------------------------------

    def find_user_by_email(self, email: str) -> Optional[dict]:
        """Find a user by email. Returns None if not found."""
        response = self._request("GET", "/users", params={"search": email})
        users = response.json()
        for user in users:
            if user.get("email", "").lower() == email.lower():
                return user
        return None

    def get_user(self, user_id: int) -> Optional[dict]:
        """Get user by ID."""
        try:
            response = self._request("GET", f"/users/{user_id}")
            return response.json()
        except ValidationError:
            return None
