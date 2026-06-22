"""
ECR Service — FastAPI application.

Provides REST endpoints for ECR repository operations.
"""

import os
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from ecr_service.client import ECRClient
from ecr_service.service import ECRService
from shared.auth.jwt_validator import get_current_user
from shared.models.user import User
from shared.utils.errors import ConflictError, PortalError

_service: Optional[ECRService] = None


def _get_ecr_service() -> ECRService:
    """Lazily initialize ECR service."""
    global _service
    if _service is None:
        role_arn = os.environ.get("ECR_ROLE_ARN", "")
        region = os.environ.get("ECR_REGION", "us-east-1")
        client = ECRClient(role_arn=role_arn, region=region)
        _service = ECRService(client=client)
    return _service


class CreateECRRepositoryRequest(BaseModel):
    app_name: str = Field(..., description="Application/repository name")
    owner: str = Field(..., description="Owner team name")
    product: str = Field(..., description="Product this app belongs to")
    target_account_ids: list[str] = Field(
        default_factory=list,
        description="AWS accounts to grant pull access",
    )


class ECRRepositoryResponse(BaseModel):
    repository_uri: str
    repository_arn: Optional[str] = None
    repository_name: str
    registry_id: Optional[str] = None


app = FastAPI(
    title="ECR Service",
    description="Microserviço para operações de ECR na AWS",
    version="0.1.0",
)


@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "ecr_service"}


@app.post(
    "/repositories",
    response_model=ECRRepositoryResponse,
    status_code=201,
)
async def create_repository(
    request: CreateECRRepositoryRequest,
    user: User = Depends(get_current_user),
):
    """Create an ECR repository with lifecycle and access policies."""
    service = _get_ecr_service()

    try:
        result = service.create_repository(
            app_name=request.app_name,
            owner=request.owner,
            product=request.product,
            target_account_ids=request.target_account_ids,
        )
        return ECRRepositoryResponse(**result)
    except ConflictError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())
    except PortalError as e:
        raise HTTPException(status_code=e.status_code, detail=e.to_response())
