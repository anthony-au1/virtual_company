"""Engagement Campaign HTTP endpoints."""

from __future__ import annotations

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import ValidationError
from redis.exceptions import ResponseError
from taskiq import SendTaskError

from virtual_company.api.dependencies import (
    get_engagement_contact_service,
    get_engagement_service,
)
from virtual_company.api.models import (
    ContactDiscoveryExecutionResponse,
    ContactDiscoveryRunResponse,
    EngagementContactResponse,
    EngagementCreateRequest,
    EngagementResponse,
    EngagementRunCreatedResponse,
    EngagementRunCreateRequest,
    EngagementRunResponse,
    EngagementRunTargetResponse,
    EngagementStrategyHypothesisResponse,
    EngagementStrategyResponse,
    EngagementStrategyTargetRoleResponse,
    EngagementUpdateRequest,
)
from virtual_company.db.models import EngagementStrategy
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementOwnershipError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import (
    ContactDiscoveryRunCreate,
    EngagementCreate,
    EngagementRunCreate,
    EngagementUpdate,
)
from virtual_company.services import EngagementService
from virtual_company.services.engagement_contact import (
    EngagementContactDiscoveryDispatchError,
    EngagementContactService,
)
from virtual_company.task_queue.tasks import execute_workflow
from virtual_company.task_queue.workflow_types import WorkflowType

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/engagements", tags=["engagements"])
EngagementServiceDependency = Annotated[
    EngagementService, Depends(get_engagement_service)
]
EngagementContactServiceDependency = Annotated[
    EngagementContactService, Depends(get_engagement_contact_service)
]


def _strategy_response(strategy: EngagementStrategy) -> EngagementStrategyResponse:
    """Project the loaded Strategy and its public Hypothesis details."""
    return EngagementStrategyResponse(
        id=strategy.id,
        engagement_target_id=strategy.engagement_target_id,
        status=strategy.status,
        name=strategy.name,
        value_proposition=strategy.value_proposition,
        outreach_angle=strategy.outreach_angle,
        target_roles=[
            EngagementStrategyTargetRoleResponse.model_validate(role)
            for role in strategy.target_roles
        ],
        reasoning=strategy.reasoning,
        hypotheses=[
            EngagementStrategyHypothesisResponse(
                id=association.exploration_hypothesis.id,
                statement=association.exploration_hypothesis.statement,
            )
            for association in sorted(
                strategy.hypothesis_associations,
                key=lambda item: str(item.exploration_hypothesis.id),
            )
        ],
        created_at=strategy.created_at,
        updated_at=strategy.updated_at,
    )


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
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Task publication failed"},
    },
)
async def create_engagement_run(
    engagement_id: UUID,
    payload: EngagementRunCreateRequest,
    service: EngagementServiceDependency,
) -> EngagementRunCreatedResponse:
    """Create an Engagement Run and queue its Strategy generation."""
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
        started = await service.prepare_queued_run(run_data)
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except EngagementValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error
    run_response = EngagementRunResponse.model_validate(started.run)
    response = EngagementRunCreatedResponse(
        **run_response.model_dump(),
        targets=[
            EngagementRunTargetResponse.model_validate(item) for item in started.targets
        ],
    )
    await _publish_strategy_execution(response.id, service)
    return response


async def _publish_strategy_execution(run_id: UUID, service: EngagementService) -> None:
    try:
        await execute_workflow.kiq(WorkflowType.ENGAGEMENT_STRATEGY.value, str(run_id))
    except Exception as error:
        definitive = isinstance(error, SendTaskError) and isinstance(
            error.__cause__, ResponseError
        )
        if definitive:
            try:
                await service.fail_queued_execution(run_id)
            except Exception as transition_error:  # noqa: BLE001 - preserve publish failure
                logger.error(
                    "engagement_enqueue_compensation_failed",
                    extra={
                        "context": {
                            "run_id": str(run_id),
                            "error_type": type(transition_error).__name__,
                        }
                    },
                )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Execution could not be scheduled"
                if definitive
                else "Execution publish outcome is unknown"
            ),
        ) from error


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
        status.HTTP_404_NOT_FOUND: {
            "description": "Engagement Campaign or Run not found"
        }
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
        status.HTTP_404_NOT_FOUND: {
            "description": "Engagement Campaign or Run not found"
        },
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


@router.get(
    "/{engagement_id}/runs/{run_id}/strategies",
    response_model=list[EngagementStrategyResponse],
    responses={status.HTTP_404_NOT_FOUND: {"description": "Engagement Run not found"}},
)
async def list_engagement_strategies(
    engagement_id: UUID,
    run_id: UUID,
    service: EngagementServiceDependency,
) -> list[EngagementStrategyResponse]:
    """List Strategies belonging to the requested Campaign Run."""
    strategies = await service.list_strategies_for_run(engagement_id, run_id)
    if strategies is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Run not found",
        )
    return [_strategy_response(item) for item in strategies]


@router.get(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}",
    response_model=EngagementStrategyResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Strategy not found"}
    },
)
async def get_engagement_strategy(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    service: EngagementServiceDependency,
) -> EngagementStrategyResponse:
    """Retrieve one Strategy owned by the requested Campaign Run."""
    strategy = await service.get_strategy(engagement_id, run_id, strategy_id)
    if strategy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Strategy not found",
        )
    return _strategy_response(strategy)


@router.post(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/approve",
    response_model=EngagementStrategyResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Strategy not found"},
        status.HTTP_409_CONFLICT: {"description": "Strategy is already finalized"},
    },
)
async def approve_engagement_strategy(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    service: EngagementServiceDependency,
) -> EngagementStrategyResponse:
    """Approve a proposed Strategy without starting Contact Discovery."""
    try:
        strategy = await service.approve_strategy(engagement_id, run_id, strategy_id)
    except EngagementConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    if strategy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Strategy not found",
        )
    return _strategy_response(strategy)


@router.post(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/discard",
    response_model=EngagementStrategyResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Strategy not found"},
        status.HTTP_409_CONFLICT: {"description": "Strategy is already finalized"},
    },
)
async def discard_engagement_strategy(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    service: EngagementServiceDependency,
) -> EngagementStrategyResponse:
    """Discard a proposed Strategy."""
    try:
        strategy = await service.discard_strategy(engagement_id, run_id, strategy_id)
    except EngagementConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    if strategy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Strategy not found",
        )
    return _strategy_response(strategy)


@router.delete(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Strategy not found"},
        status.HTTP_409_CONFLICT: {
            "description": "Strategy has Contact Discovery history"
        },
    },
)
async def delete_engagement_strategy(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    service: EngagementServiceDependency,
) -> None:
    """Explicitly delete a Strategy with no downstream business history."""
    try:
        deleted = await service.delete_strategy(engagement_id, run_id, strategy_id)
    except EngagementConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Strategy not found",
        )


def _contact_discovery_strategy_path(
    engagement_id: UUID, run_id: UUID, strategy_id: UUID
) -> str:
    return (
        f"/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/"
        f"{strategy_id}/contact-discovery-runs"
    )


async def _require_nested_strategy(
    service: EngagementService,
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
) -> None:
    if await service.get_strategy(engagement_id, run_id, strategy_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Strategy not found",
        )


@router.post(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs",
    response_model=ContactDiscoveryRunResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Strategy not found"},
        status.HTTP_409_CONFLICT: {"description": "Strategy is not approved"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Strategy has no usable target roles"
        },
    },
    summary="Create a Contact Discovery Run",
    description=(
        "Create a new history record for an approved Strategy. Creation does not "
        "start Contact Discovery; use the execute operation separately."
    ),
)
async def create_contact_discovery_run(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    service: EngagementServiceDependency,
    contacts: EngagementContactServiceDependency,
) -> ContactDiscoveryRunResponse:
    await _require_nested_strategy(service, engagement_id, run_id, strategy_id)
    try:
        discovery_run = await contacts.create_discovery_run(
            ContactDiscoveryRunCreate(engagement_strategy_id=strategy_id)
        )
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except EngagementConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    except ContactDiscoveryTargetRolesRequiredError:
        raise
    except EngagementOwnershipError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contact Discovery Strategy context not found",
        ) from error
    except EngagementValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error
    return ContactDiscoveryRunResponse.model_validate(discovery_run)


@router.get(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs",
    response_model=list[ContactDiscoveryRunResponse],
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Strategy not found"}
    },
    summary="List Contact Discovery Run history",
)
async def list_contact_discovery_runs(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    service: EngagementServiceDependency,
    contacts: EngagementContactServiceDependency,
) -> list[ContactDiscoveryRunResponse]:
    await _require_nested_strategy(service, engagement_id, run_id, strategy_id)
    try:
        discovery_runs = await contacts.list_discovery_runs(strategy_id)
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    return [ContactDiscoveryRunResponse.model_validate(item) for item in discovery_runs]


@router.get(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}",
    response_model=ContactDiscoveryRunResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Contact Discovery Run not found"}
    },
    summary="Get Contact Discovery Run status",
)
async def get_contact_discovery_run(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    discovery_run_id: UUID,
    service: EngagementServiceDependency,
    contacts: EngagementContactServiceDependency,
) -> ContactDiscoveryRunResponse:
    await _require_nested_strategy(service, engagement_id, run_id, strategy_id)
    discovery_run = await contacts.get_discovery_run_for_strategy(
        discovery_run_id, strategy_id
    )
    if discovery_run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contact Discovery Run not found",
        )
    return ContactDiscoveryRunResponse.model_validate(discovery_run)


@router.post(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/execute",
    response_model=ContactDiscoveryExecutionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Contact Discovery Run not found"},
        status.HTTP_409_CONFLICT: {
            "description": "Contact Discovery Run is not eligible"
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Strategy has no usable target roles"
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {"description": "Task publication failed"},
    },
    summary="Schedule Contact Discovery execution",
    description=(
        "Queue the existing Discovery Run for asynchronous execution. Poll the "
        "run detail endpoint to observe lifecycle status."
    ),
)
async def execute_contact_discovery_run(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    discovery_run_id: UUID,
    response: Response,
    service: EngagementServiceDependency,
    contacts: EngagementContactServiceDependency,
) -> ContactDiscoveryExecutionResponse:
    await _require_nested_strategy(service, engagement_id, run_id, strategy_id)
    try:
        execution_id = await contacts.schedule_discovery_run(
            discovery_run_id, strategy_id
        )
    except EngagementContactDiscoveryDispatchError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)
        ) from error
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except EngagementConflictError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(error)
        ) from error
    except EngagementOwnershipError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contact Discovery Run not found",
        ) from error
    except ContactDiscoveryTargetRolesRequiredError:
        raise
    except EngagementValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error

    discovery_run = await contacts.get_discovery_run_for_strategy(
        discovery_run_id, strategy_id
    )
    if discovery_run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contact Discovery Run not found",
        )
    response.headers["Location"] = (
        f"{_contact_discovery_strategy_path(engagement_id, run_id, strategy_id)}"
        f"/{discovery_run_id}"
    )
    return ContactDiscoveryExecutionResponse(
        **ContactDiscoveryRunResponse.model_validate(discovery_run).model_dump(),
        workflow_execution_id=execution_id,
    )


@router.get(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/contacts",
    response_model=list[EngagementContactResponse],
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Contact Discovery Run not found"}
    },
    summary="List contacts for a Contact Discovery Run",
)
async def list_contact_discovery_contacts(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    discovery_run_id: UUID,
    service: EngagementServiceDependency,
    contacts: EngagementContactServiceDependency,
) -> list[EngagementContactResponse]:
    await _require_nested_strategy(service, engagement_id, run_id, strategy_id)
    discovery_contacts = await contacts.list_contacts_for_strategy(
        discovery_run_id, strategy_id
    )
    if discovery_contacts is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contact Discovery Run not found",
        )
    return [
        EngagementContactResponse.model_validate(item) for item in discovery_contacts
    ]
