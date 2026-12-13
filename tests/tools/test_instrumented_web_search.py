"""Tests for provider-neutral search observability."""

from __future__ import annotations

import json
import logging
from contextlib import contextmanager

import pytest

from virtual_company.tools.instrumented_web_fetch import InstrumentedWebFetchTool
from virtual_company.tools.instrumented_web_search import InstrumentedWebSearchTool
from virtual_company.tools.web_fetch import WebPage
from virtual_company.tools.web_search import SearchResponse, SearchResult, SearchUsage


class ObservabilityFake:
    def __init__(self) -> None:
        self.events: list[str] = []
        self.event_contexts: list[tuple[str, dict[str, object]]] = []
        self.metrics: list[tuple[str, dict[str, object]]] = []
        self.spans: list[tuple[str, dict[str, object], dict[str, object]]] = []

    def event(self, name: str, **context: object) -> None:
        self.events.append(name)
        self.event_contexts.append((name, context))

    def record(self, name: str, _value: float = 1, **attributes: object) -> None:
        self.metrics.append((name, attributes))

    @contextmanager
    def span(self, name: str, **attributes: object):
        updated: dict[str, object] = {}
        self.spans.append((name, attributes, updated))
        yield SpanFake(updated)


class SpanFake:
    def __init__(self, updated: dict[str, object]) -> None:
        self.updated = updated

    def update(self, *, metadata: dict[str, object]) -> None:
        self.updated.update(metadata)


class ToolFake:
    provider = "tavily"
    search_depth = "basic"

    async def search(self, _query: str, _limit: int) -> list[SearchResult]:
        return [SearchResult(title="Acme", url="https://acme.example")]


class FetchToolFake:
    provider = "httpx"

    async def fetch(self, url: str) -> WebPage:
        return WebPage(
            url=url,
            final_url=url,
            content="Useful content",
            content_type="text/html",
            truncated=True,
        )


@pytest.mark.asyncio
async def test_instrumented_search_records_low_cardinality_metrics() -> None:
    observability = ObservabilityFake()
    tool = InstrumentedWebSearchTool(ToolFake(), observability=observability)  # type: ignore[arg-type]

    await tool.search("not a metric attribute", limit=1)

    assert observability.events == ["web_search_started", "web_search_completed"]
    assert (
        "web_search_requests_total",
        {"status": "completed", "provider": "tavily", "search_depth": "basic"},
    ) in observability.metrics
    assert (
        "web_search_results_total",
        {"provider": "tavily", "search_depth": "basic"},
    ) in observability.metrics
    name, attributes, updated = observability.spans[0]
    assert name == "web_search"
    assert attributes["query"] == "not a metric attribute"
    assert attributes["max_results"] == 1
    assert json.loads(str(updated["search_results_json"])) == [
        {
            "rank": 1,
            "title": "Acme",
            "url": "https://acme.example",
        }
    ]


@pytest.mark.asyncio
async def test_search_trace_preserves_order_and_omits_full_snippets() -> None:
    long_snippet = "x" * 900
    returned = SearchResponse(
        results=[
            SearchResult(
                title="First",
                url="https://example.com/first",
                snippet=long_snippet,
            ),
            SearchResult(
                title="Second",
                url="https://example.com/second",
                snippet="Second snippet",
            ),
        ]
    )

    class ResultsToolFake(ToolFake):
        async def search(self, _query: str, _limit: int) -> SearchResponse:
            return returned

    observability = ObservabilityFake()
    tool = InstrumentedWebSearchTool(
        ResultsToolFake(),
        observability=observability,  # type: ignore[arg-type]
    )

    response = await tool.search("exact Tavily query", limit=7)

    assert response is returned
    assert response.results[0].snippet == long_snippet
    _name, attributes, updated = observability.spans[0]
    assert attributes["query"] == "exact Tavily query"
    assert attributes["max_results"] == 7
    assert attributes["search_depth"] == "basic"
    traced_results = json.loads(str(updated["search_results_json"]))
    assert [item["rank"] for item in traced_results] == [1, 2]
    assert [item["url"] for item in traced_results] == [
        "https://example.com/first",
        "https://example.com/second",
    ]
    assert [item["title"] for item in traced_results] == ["First", "Second"]
    assert "snippet" not in traced_results[0]
    assert "snippet" not in traced_results[1]


@pytest.mark.asyncio
async def test_empty_search_results_are_recorded_as_empty_json_list() -> None:
    class EmptyToolFake(ToolFake):
        async def search(self, _query: str, _limit: int) -> SearchResponse:
            return SearchResponse(results=[])

    observability = ObservabilityFake()
    tool = InstrumentedWebSearchTool(
        EmptyToolFake(),
        observability=observability,  # type: ignore[arg-type]
    )

    response = await tool.search("no matching results")

    assert response.results == []
    assert json.loads(str(observability.spans[0][2]["search_results_json"])) == []


@pytest.mark.asyncio
async def test_instrumented_search_emits_provider_usage_as_actual() -> None:
    class UsageToolFake(ToolFake):
        async def search(self, _query: str, _limit: int) -> SearchResponse:
            return SearchResponse(
                results=[SearchResult(title="Acme", url="https://acme.example")],
                usage=SearchUsage(amount=2, unit="credits", is_actual=True),
            )

    observability = ObservabilityFake()
    tool = InstrumentedWebSearchTool(
        UsageToolFake(),
        observability=observability,  # type: ignore[arg-type]
    )

    response = await tool.search("query", limit=1)

    assert response.usage == SearchUsage(amount=2, unit="credits", is_actual=True)
    assert any(name == "web_search_usage_reported" for name in observability.events)


@pytest.mark.asyncio
async def test_instrumented_fetch_records_low_cardinality_metrics() -> None:
    observability = ObservabilityFake()
    tool = InstrumentedWebFetchTool(FetchToolFake(), observability=observability)  # type: ignore[arg-type]

    await tool.fetch("https://acme.example/careers/backend")

    assert observability.events == ["web_fetch_started", "web_fetch_completed"]
    assert (
        "web_fetch_requests_total",
        {"status": "completed", "provider": "httpx", "content_type": "html"},
    ) in observability.metrics
    assert (
        "web_pages_truncated_total",
        {"provider": "httpx", "content_type": "html"},
    ) in observability.metrics


@pytest.mark.asyncio
async def test_discovery_can_omit_search_results_and_profile_urls_from_telemetry(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class ProfileFetch:
        async def fetch(self, url: str) -> WebPage:
            logging.getLogger("httpx").info("HTTP Request: %s", url)
            return WebPage(url=url, final_url=url, content="Public profile")

    observability = ObservabilityFake()
    search = InstrumentedWebSearchTool(
        ToolFake(), observability=observability, capture_results=False  # type: ignore[arg-type]
    )
    await search.search("Query that should be omitted", limit=1)
    tool = InstrumentedWebFetchTool(
        ProfileFetch(), observability=observability, capture_urls=False  # type: ignore[arg-type]
    )
    url = "https://example.test/speakers/person-name"
    with caplog.at_level(logging.INFO, logger="httpx"):
        await tool.fetch(url)
        logging.getLogger("httpx").info("Outside discovery")
    assert "person-name" not in caplog.text
    assert "Outside discovery" in caplog.text
    assert "person-name" not in repr(observability.event_contexts)
    assert observability.spans == []
    assert "web_search_completed" in observability.events
    assert "web_fetch_completed" in observability.events


@pytest.mark.asyncio
async def test_search_trace_sanitizes_result_urls_without_persisting_snippets() -> None:
    class UnsafeResultTool(ToolFake):
        async def search(self, _query: str, _limit: int) -> list[SearchResult]:
            return [
                SearchResult(
                    title="Job",
                    url="https://user:password@example.com/job?access_token=secret#details",
                    snippet="private body-like provider highlight",
                )
            ]

    observability = ObservabilityFake()
    tool = InstrumentedWebSearchTool(
        UnsafeResultTool(),
        observability=observability,  # type: ignore[arg-type]
    )

    await tool.search("query")

    trace_json = str(observability.spans[0][2]["search_results_json"])
    assert "password" not in trace_json
    assert "secret" not in trace_json
    assert "private body-like" not in trace_json
    assert "https://example.com/job" in trace_json


@pytest.mark.asyncio
async def test_fetch_failure_records_status_and_sanitized_url() -> None:
    from virtual_company.tools.web_fetch import WebFetchHttpError

    class FailedFetchTool:
        provider = "httpx"

        async def fetch(self, _url: str) -> WebPage:
            raise WebFetchHttpError(403)

    observability = ObservabilityFake()
    tool = InstrumentedWebFetchTool(
        FailedFetchTool(),
        observability=observability,  # type: ignore[arg-type]
    )
    unsafe_url = "https://user:password@example.com/job?token=secret#details"

    with pytest.raises(WebFetchHttpError):
        await tool.fetch(unsafe_url)

    name, event = observability.event_contexts[-1]
    assert name == "web_fetch_failed"
    assert event["http_status"] == 403
    assert event["url"] == "https://example.com/job"
    assert "secret" not in repr(observability.event_contexts)
