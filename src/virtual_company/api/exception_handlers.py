"""HTTP exception handlers for API-facing domain and integration errors."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
)
from virtual_company.tools import WebSearchConfigurationError


async def contact_discovery_target_roles_required_handler(
    _request: Request, error: ContactDiscoveryTargetRolesRequiredError
) -> JSONResponse:
    """Return a stable, user-facing eligibility error for future API routes."""
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content={"detail": {"code": error.code, "message": error.message}},
    )


async def web_search_configuration_error_handler(
    _request: Request, error: WebSearchConfigurationError
) -> JSONResponse:
    """Expose selected-provider configuration failures as service-unavailable."""
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": str(error)},
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Register explicit HTTP translations for application exceptions."""
    app.add_exception_handler(
        ContactDiscoveryTargetRolesRequiredError,
        contact_discovery_target_roles_required_handler,
    )
    app.add_exception_handler(
        WebSearchConfigurationError,
        web_search_configuration_error_handler,
    )
