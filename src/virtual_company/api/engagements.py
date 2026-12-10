"""Engagement Campaign HTTP endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from virtual_company.api.dependencies import get_engagement_service
from virtual_company.api.models import (
    EngagementCreateRequest,
    EngagementResponse,
    EngagementUpdateRequest,
)
from virtual_company.domain.engagement.contracts import (
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import EngagementCreate, EngagementUpdate
from virtual_company.services import EngagementService

router = APIRouter(prefix="/api/v1/engagements", tags=["engagements"])
EngagementServiceDependency = Annotated[
    EngagementService, Depends(get_engagement_service)
]


@router.post(
    "",
    response_model=EngagementResponse,
    status_code=status.HTTP_201_CREATED,
    responses={status.HTTP_404_NOT_FOUND: {"description": "Exploration not found"}},
)
async def create_engagement(
    payload: EngagementCreateRequest,
    service: EngagementServiceDependency,
) -> EngagementResponse:
    """Create an Engagement Campaign attached to an Exploration."""
    try:
        engagement = await service.create(EngagementCreate(**payload.model_dump()))
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    return EngagementResponse.model_validate(engagement)


@router.get("", response_model=list[EngagementResponse])
async def list_engagements(
    service: EngagementServiceDependency,
    exploration_id: Annotated[UUID, Query()],
) -> list[EngagementResponse]:
    """List Engagement Campaigns for one Exploration."""
    engagements = await service.list_by_exploration_id(exploration_id)
    return [EngagementResponse.model_validate(item) for item in engagements]


@router.get("/{engagement_id}", response_model=EngagementResponse)
async def get_engagement(
    engagement_id: UUID,
    service: EngagementServiceDependency,
) -> EngagementResponse:
    """Retrieve one Engagement Campaign."""
    engagement = await service.get_by_id(engagement_id)
    if engagement is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Campaign not found",
        )
    return EngagementResponse.model_validate(engagement)


@router.patch(
    "/{engagement_id}",
    response_model=EngagementResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Engagement Campaign or Exploration not found"
        },
        status.HTTP_409_CONFLICT: {
            "description": "Campaign has current Engagement Runs"
        },
    },
)
async def update_engagement(
    engagement_id: UUID,
    payload: EngagementUpdateRequest,
    service: EngagementServiceDependency,
) -> EngagementResponse:
    """Partially update an Engagement Campaign."""
    try:
        engagement = await service.update(
            engagement_id,
            EngagementUpdate(**payload.model_dump(exclude_unset=True)),
        )
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except EngagementConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    except EngagementValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error
    if engagement is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Campaign not found",
        )
    return EngagementResponse.model_validate(engagement)


@router.delete(
    "/{engagement_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Campaign not found"},
        status.HTTP_409_CONFLICT: {
            "description": "Campaign has current Engagement Runs"
        },
    },
)
async def delete_engagement(
    engagement_id: UUID,
    service: EngagementServiceDependency,
) -> None:
    """Delete an Engagement Campaign that has no current Runs."""
    try:
        deleted = await service.delete(engagement_id)
    except EngagementConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Campaign not found",
        )
