"""Provider-neutral web-page fetch contract and failures."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel


class WebPage(BaseModel):
    """Result contract for a fetched web page."""

    url: str
    final_url: str | None = None
    title: str | None = None
    content: str
    content_type: str | None = None
    truncated: bool = False


class WebFetchTool(Protocol):
    """Retrieve web-page content for later analysis."""

    async def fetch(self, url: str) -> WebPage:
        """Fetch one web page."""


class WebFetchError(Exception):
    """Base class for all web fetch failures, including configuration errors."""

    category = "unknown"


class WebFetchConfigurationError(ValueError, WebFetchError):
    """Raised when the fetch implementation is not configured correctly."""

    category = "configuration"


class WebFetchSourceError(WebFetchError):
    """Expected failure retrieving one source; callers may skip that source."""


class WebFetchInvalidUrlError(WebFetchSourceError):
    """Raised when a URL cannot safely be fetched."""

    category = "invalid_url"


class WebFetchSsrfError(WebFetchSourceError):
    """Raised when a URL resolves to an internal network address."""

    category = "ssrf_blocked"


class WebFetchTimeoutError(WebFetchSourceError):
    """Raised when a fetch exceeds its configured timeout."""

    category = "timeout"


class WebFetchNetworkError(WebFetchSourceError):
    """Raised for transport-level failures that may succeed on a later attempt."""

    category = "network_error"


class WebFetchHttpError(WebFetchSourceError):
    """Raised for non-successful HTTP responses."""

    category = "http_error"

    def __init__(self, status_code: int) -> None:
        super().__init__(f"Web page request failed with HTTP {status_code}")
        self.status_code = status_code


class WebFetchUnsupportedContentError(WebFetchSourceError):
    """Raised when a response is not supported by this fetch slice."""

    category = "unsupported_content"


class WebFetchResponseTooLargeError(WebFetchSourceError):
    """Raised when a response exceeds the configured byte limit."""

    category = "response_too_large"


class WebFetchEmptyContentError(WebFetchSourceError):
    """Raised when useful readable content cannot be extracted."""

    category = "empty_content"
