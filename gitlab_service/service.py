"""
GitLab Service — high-level operations orchestrating GitLab API calls.

This module provides the business logic layer on top of GitLabClient,
implementing the composite operations described in Requirement 2.
"""

import json
import logging
from typing import Optional

from gitlab_service.client import GitLabClient
from gitlab_service.templates import get_ci_template
from shared.utils.errors import ConflictError, ValidationError
from shared.utils.naming import validate_kebab_case

logger = logging.getLogger(__name__)

# GitLab access levels
ACCESS_LEVEL_REPORTER = 20
ACCESS_LEVEL_DEVELOPER = 30
ACCESS_LEVEL_MAINTAINER = 40

ACCESS_LEVEL_MAP = {
    "Reporter": ACCESS_LEVEL_REPORTER,
    "Developer": ACCESS_LEVEL_DEVELOPER,
    "Maintainer": ACCESS_LEVEL_MAINTAINER,
}


class GitLabService:
    """
    High-level GitLab operations for the DevOps Portal.

    Coordinates subgroup creation, repository setup, branch protection,
    CI/CD variables, and member management.
    """

    def __init__(self, client: GitLabClient, parent_group_path: str = "grupo-dpsp"):
        self._client = client
        self._parent_group_path = parent_group_path
        self._parent_group_id: Optional[int] = None

    def _get_parent_group_id(self) -> int:
        """Resolve and cache the parent group ID."""
        if self._parent_group_id is not None:
            return self._parent_group_id

        group = self._client.get_group(self._parent_group_path)
        if group is None:
            raise ValidationError(
                message=f"Parent group '{self._parent_group_path}' not found"
            )
        self._parent_group_id = group["id"]
        return self._parent_group_id

    def create_subgroup(
        self,
        name: str,
        description: str = "",
        requester_email: Optional[str] = None,
    ) -> dict:
        """
        Create a subgroup in grupo-dpsp namespace and add requester as maintainer.

        Implements Requirements 2.1 and 2.2.

        Returns:
            Dict with subgroup details (id, web_url, full_path).

        Raises:
            ConflictError: If subgroup already exists (with URL).
            ValidationError: If name doesn't follow kebab-case.
        """
        # Validate name
        error = validate_kebab_case(name, "subgroup name")
        if error:
            raise ValidationError(message=error)

        parent_id = self._get_parent_group_id()

        # Check if subgroup already exists
        full_path = f"{self._parent_group_path}/{name}"
        existing = self._client.get_group(full_path)
        if existing:
            raise ConflictError(
                message=f"Subgroup '{name}' already exists",
                resource_type="subgroup",
                resource_url=existing.get("web_url"),
            )

        # Create subgroup
        subgroup = self._client.create_subgroup(
            parent_id=parent_id,
            name=name,
            path=name,
            description=description,
        )

        logger.info(
            json.dumps(
                {
                    "component": "GitLabService",
                    "message": "Subgroup created",
                    "subgroup_id": subgroup["id"],
                    "path": subgroup.get("full_path"),
                }
            )
        )

        # Add requester as maintainer (Requirement 2.2)
        if requester_email:
            self._add_requester_as_maintainer(subgroup["id"], requester_email)

        return {
            "id": subgroup["id"],
            "web_url": subgroup.get("web_url", ""),
            "full_path": subgroup.get("full_path", full_path),
        }

    def create_repository(
        self,
        subgroup_id: int,
        name: str,
        description: str = "",
        project_type: str = "backend",
        ecr_repo_uri: str = "",
        aws_region: str = "us-east-1",
        gitops_repo: str = "",
    ) -> dict:
        """
        Create a repository with compliance framework, branch protection,
        CI/CD variables, and .gitlab-ci.yml template.

        Implements Requirements 2.3, 2.4, 2.5, 2.6.

        Returns:
            Dict with project details (id, web_url, ssh_url_to_repo).
        """
        # Validate name
        error = validate_kebab_case(name, "repository name")
        if error:
            raise ValidationError(message=error)

        # Create project
        project = self._client.create_project(
            namespace_id=subgroup_id,
            name=name,
            path=name,
            description=description,
        )

        project_id = project["id"]

        # Configure branch protection (Requirement 2.4)
        try:
            self._client.protect_branch(
                project_id=project_id,
                branch="main",
                push_access_level=ACCESS_LEVEL_MAINTAINER,
                merge_access_level=ACCESS_LEVEL_DEVELOPER,
            )
        except Exception as e:
            logger.warning(f"Branch protection setup failed (non-critical): {e}")

        # Add CI/CD variables (Requirement 2.5)
        self._setup_ci_variables(project_id, aws_region, ecr_repo_uri, gitops_repo)

        # Initialize with .gitlab-ci.yml template (Requirement 2.6)
        ci_content = get_ci_template(project_type, ecr_repo_uri)
        try:
            self._client.create_file(
                project_id=project_id,
                file_path=".gitlab-ci.yml",
                content=ci_content,
                commit_message=f"Add CI/CD template for {project_type} project",
            )
        except Exception as e:
            logger.warning(f"CI template creation failed (non-critical): {e}")

        logger.info(
            json.dumps(
                {
                    "component": "GitLabService",
                    "message": "Repository created",
                    "project_id": project_id,
                    "name": name,
                    "type": project_type,
                }
            )
        )

        return {
            "id": project_id,
            "web_url": project.get("web_url", ""),
            "ssh_url_to_repo": project.get("ssh_url_to_repo", ""),
            "http_url_to_repo": project.get("http_url_to_repo", ""),
        }

    def grant_access(
        self,
        group_id: int,
        user_email: str,
        access_level: str = "Developer",
    ) -> dict:
        """
        Add a user to a group with specified access level.

        Implements Requirement 7.1.

        Returns:
            Dict with membership details.
        """
        # Validate access level
        level_int = ACCESS_LEVEL_MAP.get(access_level)
        if level_int is None:
            raise ValidationError(
                message=f"Invalid access level: {access_level}. "
                f"Must be one of: {', '.join(ACCESS_LEVEL_MAP.keys())}"
            )

        # Find user
        user = self._client.find_user_by_email(user_email)
        if user is None:
            raise ValidationError(
                message=f"User not found in GitLab: {user_email}"
            )

        # Add member
        result = self._client.add_group_member(
            group_id=group_id,
            user_id=user["id"],
            access_level=level_int,
        )

        logger.info(
            json.dumps(
                {
                    "component": "GitLabService",
                    "message": "Access granted",
                    "group_id": group_id,
                    "user_email": user_email,
                    "access_level": access_level,
                }
            )
        )

        return {
            "user_id": user["id"],
            "username": user.get("username"),
            "access_level": access_level,
        }

    def revoke_access(self, group_id: int, user_email: str) -> dict:
        """
        Remove a user from a group.

        Implements Requirement 7.5.
        """
        user = self._client.find_user_by_email(user_email)
        if user is None:
            raise ValidationError(
                message=f"User not found in GitLab: {user_email}"
            )

        self._client.remove_group_member(group_id=group_id, user_id=user["id"])

        logger.info(
            json.dumps(
                {
                    "component": "GitLabService",
                    "message": "Access revoked",
                    "group_id": group_id,
                    "user_email": user_email,
                }
            )
        )

        return {"user_id": user["id"], "username": user.get("username")}

    # -----------------------------------------------------------------------
    # Private helpers
    # -----------------------------------------------------------------------

    def _add_requester_as_maintainer(
        self, group_id: int, requester_email: str
    ) -> None:
        """Add requester as maintainer to a group."""
        user = self._client.find_user_by_email(requester_email)
        if user:
            try:
                self._client.add_group_member(
                    group_id=group_id,
                    user_id=user["id"],
                    access_level=ACCESS_LEVEL_MAINTAINER,
                )
            except ConflictError:
                # User already a member — not an error
                pass
            except Exception as e:
                logger.warning(
                    f"Failed to add requester as maintainer: {e}"
                )
        else:
            logger.warning(
                f"Requester email not found in GitLab: {requester_email}"
            )

    def _setup_ci_variables(
        self,
        project_id: int,
        aws_region: str,
        ecr_repo_uri: str,
        gitops_repo: str,
    ) -> None:
        """Set CI/CD variables on a project (Requirement 2.5)."""
        variables = {
            "AWS_REGION": aws_region,
        }
        if ecr_repo_uri:
            variables["ECR_REPO_URI"] = ecr_repo_uri
        if gitops_repo:
            variables["GITOPS_REPO"] = gitops_repo

        for key, value in variables.items():
            try:
                self._client.set_ci_variable(
                    project_id=project_id,
                    key=key,
                    value=value,
                    protected=True,
                )
            except Exception as e:
                logger.warning(f"Failed to set CI variable {key}: {e}")
