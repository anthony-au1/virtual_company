"""Engagement Campaign HTTP endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import ValidationError

from virtual_company.api.dependencies import get_engagement_service
from virtual_company.api.models import (
    EngagementCreateRequest,
    EngagementResponse,
    EngagementRunCreatedResponse,
    EngagementRunCreateRequest,
    EngagementRunResponse,
    EngagementRunTargetResponse,
    EngagementUpdateRequest,
)
from virtual_company.domain.engagement.contracts import (
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import (
    EngagementCreate,
    EngagementRunCreate,
    EngagementUpdate,
)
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


@router.post(
    "/{engagement_id}/runs",
    response_model=EngagementRunCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Campaign or selected Exploration data not found"
        }
    },
)
async def create_engagement_run(
    engagement_id: UUID,
    payload: EngagementRunCreateRequest,
    service: EngagementServiceDependency,
) -> EngagementRunCreatedResponse:
    """Create a Run and its target without starting strategy generation."""
    try:
        run_data = EngagementRunCreate(
            engagement_id=engagement_id,
            **payload.model_dump(exclude_unset=True),
        )
    except ValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error
    try:
        started = await service.create_run(run_data)
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except EngagementValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error
    run_response = EngagementRunResponse.model_validate(started.run)
    return EngagementRunCreatedResponse(
        **run_response.model_dump(),
        targets=[EngagementRunTargetResponse.model_validate(item) for item in started.targets],
    )


@router.get(
    "/{engagement_id}/runs",
    response_model=list[EngagementRunResponse],
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Campaign not found"}
    },
)
async def list_engagement_runs(
    engagement_id: UUID,
    service: EngagementServiceDependency,
) -> list[EngagementRunResponse]:
    """List Runs belonging to one Engagement Campaign."""
    try:
        runs = await service.list_runs(engagement_id)
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    return [EngagementRunResponse.model_validate(run) for run in runs]


@router.get(
    "/{engagement_id}/runs/{run_id}",
    response_model=EngagementRunResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Campaign or Run not found"}
    },
)
async def get_engagement_run(
    engagement_id: UUID,
    run_id: UUID,
    service: EngagementServiceDependency,
) -> EngagementRunResponse:
    """Retrieve a Run belonging to the requested Campaign."""
    run = await service.get_run(engagement_id, run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Run not found",
        )
    return EngagementRunResponse.model_validate(run)


@router.delete(
    "/{engagement_id}/runs/{run_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Campaign or Run not found"},
        status.HTTP_409_CONFLICT: {
            "description": "Run has active execution or Contact Discovery history"
        },
    },
)
async def delete_engagement_run(
    engagement_id: UUID,
    run_id: UUID,
    service: EngagementServiceDependency,
) -> None:
    """Delete a Run when allowed by its existing lifecycle constraints."""
    try:
        deleted = await service.delete_run(engagement_id, run_id)
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except EngagementConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Run not found",
        )
