"""
GitLab Service — FastAPI application.

Provides REST endpoints for GitLab operations, authenticated via Azure AD JWT.
"""

import logging
import os
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from gitlab_service.client import GitLabClient
from gitlab_service.service import GitLabService
from shared.auth.jwt_validator import get_current_user
from shared.config import SecretsManager, get_config
from shared.models.user import User
from shared.utils.errors import ConflictError, PortalError, ValidationError

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Request/Response schemas
# ---------------------------------------------------------------------------


class CreateSubgroupRequest(BaseModel):
    name: str = Field(..., description="Subgroup name (kebab-case)")
    description: str = Field(default="", description="Subgroup description")


class CreateSubgroupResponse(BaseModel):
    id: int
    web_url: str
    full_path: str


class CreateRepositoryRequest(BaseModel):
    name: str = Field(..., description="Repository name (kebab-case)")
    description: str = Field(default="", description="Repository description")
    project_type: str = Field(default="backend", description="backend|frontend|library|infra")
    ecr_repo_uri: str = Field(default="", description="ECR repository URI")
    aws_region: str = Field(default="us-east-1")
    gitops_repo: str = Field(default="", description="GitOps manifest repository")


class CreateRepositoryResponse(BaseModel):
    id: int
    web_url: str
    ssh_url_to_repo: str
    http_url_to_repo: str


class GrantAccessRequest(BaseModel):
    user_email: str = Field(..., description="Email of user to grant access")
    access_level: str = Field(default="Developer", description="Reporter|Developer|Maintainer")


class GrantAccessResponse(BaseModel):
    user_id: int
    username: Optional[str]
    access_level: str


class RevokeAccessRequest(BaseModel):
    user_email: str = Field(..., description="Email of user to revoke")


class RevokeAccessResponse(BaseModel):
    user_id: int
    username: Optional[str]


# ---------------------------------------------------------------------------
# App lifecycle
# ---------------------------------------------------------------------------

_service: Optional[GitLabService] = None


def _get_gitlab_service() -> GitLabService:
    """Lazily initialize GitLab service with token from Secrets Manager."""
    global _service
    if _service is not None:
        return _service

    config = get_config()
    secrets = SecretsManager()

    base_url = config.get("gitlab.base_url", "https://gitlab.dpsp.com.br")
    token = secrets.get_gitlab_token()

    if not token:
        # Fallback to env var for local development
        token = os.environ.get("GITLAB_TOKEN", "")

    if not token:
        raise HTTPException(
            status_code=503,
            detail="GitLab token not configured",
        )

    client = GitLabClient(base_url=base_url, token=token)
    parent_group = config.get("gitlab.parent_group", "grupo-dpsp")
    _service = GitLabService(client=client, parent_group_path=parent_group)
    return _service


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

app = FastAPI(
    title="GitLab Service",
    description="Microserviço para operações na API do GitLab",
    version="0.1.0",
)


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "gitlab_service"}


@app.post(
    "/subgroups",
    response_model=CreateSubgroupResponse,
    status_code=201,
)
async def create_subgroup(
    request: CreateSubgroupRequest,
    user: User = Depends(get_current_user),
):
    """
    Create a subgroup in grupo-dpsp namespace.

    The authenticated user is automatically added as maintainer.
    """
    service = _get_gitlab_service()

    try:
        result = service.create_subgroup(
            name=request.name,
            description=request.description,
            requester_email=user.email,
        )
        return CreateSubgroupResponse(**result)
    except ConflictError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())
    except ValidationError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())
    except PortalError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())


@app.post(
    "/subgroups/{subgroup_id}/repositories",
    response_model=CreateRepositoryResponse,
    status_code=201,
)
async def create_repository(
    subgroup_id: int,
    request: CreateRepositoryRequest,
    user: User = Depends(get_current_user),
):
    """
    Create a repository within a subgroup.

    Configures branch protection, CI/CD variables, and initializes
    with a .gitlab-ci.yml template based on project type.
    """
    service = _get_gitlab_service()

    try:
        result = service.create_repository(
            subgroup_id=subgroup_id,
            name=request.name,
            description=request.description,
            project_type=request.project_type,
            ecr_repo_uri=request.ecr_repo_uri,
            aws_region=request.aws_region,
            gitops_repo=request.gitops_repo,
        )
        return CreateRepositoryResponse(**result)
    except ConflictError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())
    except ValidationError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())
    except PortalError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())


@app.post(
    "/groups/{group_id}/access",
    response_model=GrantAccessResponse,
    status_code=201,
)
async def grant_access(
    group_id: int,
    request: GrantAccessRequest,
    user: User = Depends(get_current_user),
):
    """Grant a user access to a GitLab group."""
    service = _get_gitlab_service()

    try:
        result = service.grant_access(
            group_id=group_id,
            user_email=request.user_email,
            access_level=request.access_level,
        )
        return GrantAccessResponse(**result)
    except ValidationError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())
    except PortalError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())


@app.delete(
    "/groups/{group_id}/access",
    response_model=RevokeAccessResponse,
)
async def revoke_access(
    group_id: int,
    request: RevokeAccessRequest,
    user: User = Depends(get_current_user),
):
    """Revoke a user's access to a GitLab group."""
    service = _get_gitlab_service()

    try:
        result = service.revoke_access(
            group_id=group_id,
            user_email=request.user_email,
        )
        return RevokeAccessResponse(**result)
    except ValidationError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())
    except PortalError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())
