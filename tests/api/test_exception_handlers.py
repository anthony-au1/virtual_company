"""HTTP contract tests for application exception handler registration."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from virtual_company.api.exception_handlers import (
    contact_discovery_target_roles_required_handler,
    register_exception_handlers,
    web_search_configuration_error_handler,
)
from virtual_company.domain.engagement.contracts import (
    ContactDiscoveryTargetRolesRequiredError,
)
from virtual_company.main import app
from virtual_company.tools import WebSearchConfigurationError


def test_register_exception_handlers_maps_contact_discovery_error() -> None:
    api = FastAPI()
    register_exception_handlers(api)

    @api.get("/contact-discovery")
    async def contact_discovery() -> None:
        raise ContactDiscoveryTargetRolesRequiredError

    response = TestClient(api).get("/contact-discovery")

    assert api.exception_handlers[ContactDiscoveryTargetRolesRequiredError] is (
        contact_discovery_target_roles_required_handler
    )
    assert response.status_code == 422
    assert response.json() == {
        "detail": {
            "code": "CONTACT_DISCOVERY_TARGET_ROLES_REQUIRED",
            "message": (
                "Contact discovery is unavailable for this strategy because no target "
                "roles were specified. The strategy remains valid and can still be "
                "used for other purposes."
            ),
        }
    }


def test_register_exception_handlers_maps_web_search_configuration_error() -> None:
    api = FastAPI()
    register_exception_handlers(api)
    error_message = "Selected search provider is not configured."

    @api.get("/search")
    async def search() -> None:
        raise WebSearchConfigurationError(error_message)

    response = TestClient(api).get("/search")

    assert api.exception_handlers[WebSearchConfigurationError] is (
        web_search_configuration_error_handler
    )
    assert response.status_code == 503
    assert response.json() == {"detail": error_message}


def test_health_endpoint_remains_available() -> None:
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
