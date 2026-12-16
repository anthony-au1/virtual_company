"""Cross-workflow availability endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends

from virtual_company.api.dependencies import get_workflow_availability_service
from virtual_company.api.models import WorkflowAvailabilityResponse
from virtual_company.services import WorkflowAvailabilityService

router = APIRouter(prefix="/api/v1/workflows", tags=["workflows"])
WorkflowAvailabilityServiceDependency = Annotated[
    WorkflowAvailabilityService, Depends(get_workflow_availability_service)
]


@router.get("/availability", response_model=WorkflowAvailabilityResponse)
async def get_workflow_availability(
    service: WorkflowAvailabilityServiceDependency,
) -> WorkflowAvailabilityResponse:
    """Return current workflow availability flags."""
    availability = await service.get_availability()
    return WorkflowAvailabilityResponse(
        research=availability.research,
        exploration=availability.exploration,
        engagement=availability.engagement,
    )
