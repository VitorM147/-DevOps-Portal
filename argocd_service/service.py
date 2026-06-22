"""
ArgoCD Service — high-level business logic.

Generates manifests and creates merge requests in the GitOps repository.
"""

import json
import logging
from typing import Optional

from argocd_service.manifest_generator import generate_manifests
from gitlab_service.client import GitLabClient

logger = logging.getLogger(__name__)


class ArgoCDService:
    """
    Orchestrates ArgoCD manifest generation and MR creation.
    """

    def __init__(
        self,
        gitlab_client: GitLabClient,
        gitops_repo_path: str = "grupo-dpsp/argocd-global-manifests",
    ):
        self._gitlab = gitlab_client
        self._gitops_repo_path = gitops_repo_path
        self._gitops_project_id: Optional[int] = None

    def _resolve_project_id(self) -> int:
        """Resolve the GitOps repository project ID."""
        if self._gitops_project_id is not None:
            return self._gitops_project_id

        from urllib.parse import quote

        encoded = quote(self._gitops_repo_path, safe="")
        response = self._gitlab._request("GET", f"/projects/{encoded}")
        project = response.json()
        self._gitops_project_id = project["id"]
        return self._gitops_project_id

    def generate_and_push(
        self,
        app_name: str,
        ecr_repo_uri: str,
        namespace: str = "default",
        environments: Optional[list[str]] = None,
        requester_name: str = "DevOps Portal",
    ) -> dict:
        """
        Generate manifests, push to a branch, and create a merge request.

        Implements Requirements 4.1-4.7.

        Returns:
            Dict with merge_request_url, branch_name, files_created
        """
        # Generate manifests
        manifests = generate_manifests(
            app_name=app_name,
            ecr_repo_uri=ecr_repo_uri,
            namespace=namespace,
            environments=environments,
        )

        project_id = self._resolve_project_id()
        branch_name = f"feature/add-{app_name}"

        # Create branch from main
        self._create_branch(project_id, branch_name)

        # Push all manifest files
        actions = []
        for file_path, content in manifests.items():
            full_path = f"apps/{app_name}/{file_path}"
            actions.append(
                {
                    "action": "create",
                    "file_path": full_path,
                    "content": content,
                }
            )

        self._commit_files(
            project_id=project_id,
            branch=branch_name,
            actions=actions,
            commit_message=f"feat: add manifests for {app_name}\n\nRequested by {requester_name}",
        )

        # Create merge request (Requirement 4.6)
        mr = self._create_merge_request(
            project_id=project_id,
            source_branch=branch_name,
            title=f"[DevOps Portal] Add manifests for {app_name}",
            description=f"Automated manifest generation for **{app_name}**.\n\n"
            f"Requested by: {requester_name}\n"
            f"ECR: `{ecr_repo_uri}`\n\n"
            f"Files: {len(manifests)} manifests generated",
        )

        logger.info(
            json.dumps(
                {
                    "component": "ArgoCDService",
                    "message": "Manifests generated and MR created",
                    "app_name": app_name,
                    "mr_url": mr.get("web_url"),
                    "files": len(manifests),
                }
            )
        )

        return {
            "merge_request_url": mr.get("web_url", ""),
            "merge_request_iid": mr.get("iid"),
            "branch_name": branch_name,
            "files_created": list(manifests.keys()),
        }

    def _create_branch(self, project_id: int, branch_name: str) -> None:
        """Create a new branch from main."""
        try:
            self._gitlab._request(
                "POST",
                f"/projects/{project_id}/repository/branches",
                json_data={"branch": branch_name, "ref": "main"},
            )
        except Exception as e:
            logger.warning(f"Branch creation (might already exist): {e}")

    def _commit_files(
        self,
        project_id: int,
        branch: str,
        actions: list[dict],
        commit_message: str,
    ) -> None:
        """Commit multiple files in a single commit."""
        self._gitlab._request(
            "POST",
            f"/projects/{project_id}/repository/commits",
            json_data={
                "branch": branch,
                "commit_message": commit_message,
                "actions": actions,
            },
        )

    def _create_merge_request(
        self,
        project_id: int,
        source_branch: str,
        title: str,
        description: str,
    ) -> dict:
        """Create a merge request."""
        response = self._gitlab._request(
            "POST",
            f"/projects/{project_id}/merge_requests",
            json_data={
                "source_branch": source_branch,
                "target_branch": "main",
                "title": title,
                "description": description,
                "remove_source_branch": True,
            },
        )
        return response.json()
