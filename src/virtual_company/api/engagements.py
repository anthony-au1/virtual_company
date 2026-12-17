"""Engagement Campaign HTTP endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import ValidationError

from virtual_company.api.dependencies import (
    get_engagement_contact_service,
    get_engagement_outreach_generation_service,
    get_engagement_service,
)
from virtual_company.api.models import (
    ContactDiscoveryExecutionResponse,
    ContactDiscoveryRunCollectionResponse,
    ContactDiscoveryRunDetailResponse,
    ContactDiscoveryRunResponse,
    ContactDiscoveryRunSummaryResponse,
    EngagementCollectionResponse,
    EngagementContactResponse,
    EngagementCreateRequest,
    EngagementResponse,
    EngagementRunCollectionResponse,
    EngagementRunCreatedResponse,
    EngagementRunCreateRequest,
    EngagementRunDetailResponse,
    EngagementRunResponse,
    EngagementRunSummaryResponse,
    EngagementRunTargetResponse,
    EngagementStrategyHypothesisResponse,
    EngagementStrategyResponse,
    EngagementStrategyTargetRoleResponse,
    EngagementUpdateRequest,
    ExplorationReferenceResponse,
    OutreachDraftFailureResponse,
    OutreachDraftGenerationRequest,
    OutreachDraftGenerationResponse,
    OutreachDraftListResponse,
    OutreachDraftResponse,
    OutreachDraftUpdateRequest,
)
from virtual_company.db.models import EngagementOutreachDraft, EngagementStrategy
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
    EngagementConflictError,
    EngagementNotFoundError,
    EngagementOwnershipError,
    EngagementStrategyDispatchError,
    EngagementValidationError,
)
from virtual_company.domain.engagement.dtos import (
    ContactDiscoveryRunCreate,
    EngagementCampaignProjection,
    EngagementCreate,
    EngagementRunCreate,
    EngagementUpdate,
    OutreachDraftUpdate,
    OutreachGenerationRequest,
)
from virtual_company.services import EngagementService
from virtual_company.services.engagement_contact import (
    EngagementContactDiscoveryDispatchError,
    EngagementContactService,
)
from virtual_company.services.engagement_outreach_generation import (
    EngagementOutreachGenerationService,
)

router = APIRouter(prefix="/api/v1/engagements", tags=["engagements"])
EngagementServiceDependency = Annotated[
    EngagementService, Depends(get_engagement_service)
]


def _campaign_response(item: EngagementCampaignProjection) -> EngagementResponse:
    return EngagementResponse(
        id=item.id,
        name=item.name,
        description=item.description,
        exploration_id=item.exploration_id,
        exploration=ExplorationReferenceResponse(
            id=item.exploration_id,
            name=item.exploration_name,
        ),
        run_count=item.run_count,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


EngagementContactServiceDependency = Annotated[
    EngagementContactService, Depends(get_engagement_contact_service)
]
EngagementOutreachGenerationServiceDependency = Annotated[
    EngagementOutreachGenerationService,
    Depends(get_engagement_outreach_generation_service),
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
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Exploration not found"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Exploration Campaign is not eligible for Engagement"
        },
    },
)
async def create_engagement(
    payload: EngagementCreateRequest,
    service: EngagementServiceDependency,
) -> EngagementResponse:
    """Create an Engagement Campaign attached to an Exploration."""
    try:
        engagement = await service.create_campaign(
            EngagementCreate(**payload.model_dump())
        )
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except EngagementValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error
    return _campaign_response(engagement)


@router.get("", response_model=EngagementCollectionResponse)
async def list_engagements(
    service: EngagementServiceDependency,
    exploration_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> EngagementCollectionResponse:
    """List Engagement Campaigns, optionally filtered to one Exploration."""
    page = await service.list_campaigns(exploration_id, limit, offset)
    return EngagementCollectionResponse(
        items=[_campaign_response(item) for item in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get(
    "/{engagement_id}",
    response_model=EngagementResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Campaign not found"}
    },
)
async def get_engagement(
    engagement_id: UUID,
    service: EngagementServiceDependency,
) -> EngagementResponse:
    """Retrieve one Engagement Campaign."""
    item = await service.get_campaign_summary(engagement_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Campaign not found",
        )
    return _campaign_response(item)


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
        engagement = await service.update_campaign(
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
    return _campaign_response(engagement)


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
        started = await service.create_and_schedule_run(run_data)
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except EngagementValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error
    except EngagementStrategyDispatchError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    run_response = EngagementRunResponse.model_validate(started.run)
    return EngagementRunCreatedResponse(
        **run_response.model_dump(),
        targets=[
            EngagementRunTargetResponse.model_validate(item) for item in started.targets
        ],
    )


@router.get(
    "/{engagement_id}/runs",
    response_model=EngagementRunCollectionResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Campaign not found"}
    },
)
async def list_engagement_runs(
    engagement_id: UUID,
    service: EngagementServiceDependency,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> EngagementRunCollectionResponse:
    """List Runs belonging to one Engagement Campaign."""
    try:
        page = await service.list_run_summaries(engagement_id, limit, offset)
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    return EngagementRunCollectionResponse(
        items=[
            EngagementRunSummaryResponse.model_validate(item) for item in page.items
        ],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get(
    "/{engagement_id}/runs/{run_id}",
    response_model=EngagementRunDetailResponse,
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
) -> EngagementRunDetailResponse:
    """Retrieve a Run belonging to the requested Campaign."""
    result = await service.get_run_detail(engagement_id, run_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Engagement Run not found",
        )
    return EngagementRunDetailResponse.model_validate(result)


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
    contacts: EngagementContactServiceDependency,
) -> ContactDiscoveryRunResponse:
    try:
        discovery_run = await contacts.create_discovery_run(
            ContactDiscoveryRunCreate(engagement_strategy_id=strategy_id),
            engagement_id=engagement_id,
            engagement_run_id=run_id,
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
    response_model=ContactDiscoveryRunCollectionResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Engagement Strategy not found"}
    },
    summary="List Contact Discovery Run history",
)
async def list_contact_discovery_runs(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    contacts: EngagementContactServiceDependency,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ContactDiscoveryRunCollectionResponse:
    try:
        page = await contacts.list_discovery_runs(
            strategy_id,
            limit,
            offset,
            engagement_id=engagement_id,
            engagement_run_id=run_id,
        )
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    return ContactDiscoveryRunCollectionResponse(
        items=[
            ContactDiscoveryRunSummaryResponse.model_validate(item)
            for item in page.items
        ],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}",
    response_model=ContactDiscoveryRunDetailResponse,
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
    contacts: EngagementContactServiceDependency,
) -> ContactDiscoveryRunDetailResponse:
    try:
        discovery_run = await contacts.get_nested_discovery_run(
            engagement_id, run_id, strategy_id, discovery_run_id
        )
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    return ContactDiscoveryRunDetailResponse.model_validate(discovery_run)


@router.post(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/execute",
    response_model=ContactDiscoveryExecutionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        status.HTTP_202_ACCEPTED: {
            "description": "Contact Discovery execution scheduled",
            "headers": {
                "Location": {
                    "description": "URL of the scheduled Contact Discovery Run",
                    "schema": {"type": "string"},
                }
            },
        },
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
    contacts: EngagementContactServiceDependency,
) -> ContactDiscoveryExecutionResponse:
    try:
        result = await contacts.schedule_discovery_run(
            discovery_run_id,
            strategy_id,
            engagement_id=engagement_id,
            engagement_run_id=run_id,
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

    response.headers["Location"] = (
        f"{_contact_discovery_strategy_path(engagement_id, run_id, strategy_id)}"
        f"/{discovery_run_id}"
    )
    return ContactDiscoveryExecutionResponse.model_validate(result)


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
    contacts: EngagementContactServiceDependency,
) -> list[EngagementContactResponse]:
    try:
        discovery_contacts = await contacts.list_nested_contacts(
            engagement_id, run_id, strategy_id, discovery_run_id
        )
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    return [
        EngagementContactResponse.model_validate(item) for item in discovery_contacts
    ]


def _outreach_draft_response(
    draft: EngagementOutreachDraft, discovery_run_id: UUID
) -> OutreachDraftResponse:
    return OutreachDraftResponse(
        id=draft.id,
        contact_id=draft.engagement_contact_id,
        contact_discovery_run_id=discovery_run_id,
        message_type=draft.message_type,
        channel=draft.channel,
        subject=draft.subject,
        body=draft.body,
        reason=draft.reason,
        created_at=draft.created_at,
        updated_at=draft.updated_at,
    )


@router.post(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/outreach-drafts/generate",
    response_model=OutreachDraftGenerationResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Nested resource not found"},
        status.HTTP_409_CONFLICT: {"description": "Run or Strategy is not eligible"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Invalid generation request"
        },
    },
    summary="Generate Outreach Drafts",
    description=(
        "Synchronously generate independent drafts for selected contacts. Each "
        "successful draft is persisted; contact-level failures are returned in "
        "the response. This operation does not send messages."
    ),
)
async def generate_outreach_drafts(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    discovery_run_id: UUID,
    payload: OutreachDraftGenerationRequest,
    generator: EngagementOutreachGenerationServiceDependency,
) -> OutreachDraftGenerationResponse:
    request = OutreachGenerationRequest(
        contact_discovery_run_id=discovery_run_id,
        **payload.model_dump(),
    )
    try:
        result = await generator.generate(
            request,
            engagement_id=engagement_id,
            engagement_run_id=run_id,
            strategy_id=strategy_id,
        )
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except EngagementOwnershipError as error:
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
    return OutreachDraftGenerationResponse(
        contact_discovery_run_id=result.contact_discovery_run_id,
        requested_count=result.requested_count,
        successful_count=result.successful_count,
        failed_count=result.failed_count,
        drafts=[OutreachDraftResponse.model_validate(item) for item in result.drafts],
        failures=[
            OutreachDraftFailureResponse(
                contact_id=item.contact_id,
                error_category=item.error_category,
                error=item.error,
            )
            for item in result.failures
        ],
    )


@router.get(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/outreach-drafts",
    response_model=OutreachDraftListResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {
            "description": "Contact Discovery Run not found"
        }
    },
    summary="List Outreach Drafts for a Contact Discovery Run",
)
async def list_outreach_drafts(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    discovery_run_id: UUID,
    contacts: EngagementContactServiceDependency,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OutreachDraftListResponse:
    try:
        page = await contacts.list_nested_drafts(
            engagement_id,
            run_id,
            strategy_id,
            discovery_run_id,
            limit=limit,
            offset=offset,
        )
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    drafts, total = page
    return OutreachDraftListResponse(
        items=[_outreach_draft_response(item, discovery_run_id) for item in drafts],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/outreach-drafts/{draft_id}",
    response_model=OutreachDraftResponse,
    responses={status.HTTP_404_NOT_FOUND: {"description": "Outreach Draft not found"}},
)
async def get_outreach_draft(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    discovery_run_id: UUID,
    draft_id: UUID,
    contacts: EngagementContactServiceDependency,
) -> OutreachDraftResponse:
    try:
        draft = await contacts.get_nested_draft(
            engagement_id, run_id, strategy_id, discovery_run_id, draft_id
        )
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    return _outreach_draft_response(draft, discovery_run_id)


@router.patch(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/outreach-drafts/{draft_id}",
    response_model=OutreachDraftResponse,
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Outreach Draft not found"},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid draft content"},
    },
)
async def update_outreach_draft(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    discovery_run_id: UUID,
    draft_id: UUID,
    payload: OutreachDraftUpdateRequest,
    contacts: EngagementContactServiceDependency,
) -> OutreachDraftResponse:
    try:
        draft = await contacts.update_nested_draft(
            engagement_id,
            run_id,
            strategy_id,
            discovery_run_id,
            draft_id,
            OutreachDraftUpdate(**payload.model_dump(exclude_unset=True)),
        )
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
    except EngagementValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(error)
        ) from error
    return _outreach_draft_response(draft, discovery_run_id)


@router.delete(
    "/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/outreach-drafts/{draft_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={status.HTTP_404_NOT_FOUND: {"description": "Outreach Draft not found"}},
)
async def delete_outreach_draft(
    engagement_id: UUID,
    run_id: UUID,
    strategy_id: UUID,
    discovery_run_id: UUID,
    draft_id: UUID,
    contacts: EngagementContactServiceDependency,
) -> None:
    try:
        await contacts.delete_nested_draft(
            engagement_id, run_id, strategy_id, discovery_run_id, draft_id
        )
    except EngagementNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(error)
        ) from error
