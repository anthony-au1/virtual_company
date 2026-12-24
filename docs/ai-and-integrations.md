# AI and External Integrations

## LLM abstraction and configuration

Provider interfaces and implementations are under `src/virtual_company/llm/`.
The repository includes OpenAI and Anthropic providers, provider registry,
role configuration, prompt utilities, instrumentation, and usage accounting.
`src/virtual_company/config.py` defines configuration; model and role defaults
can vary by environment. Never copy `.env` contents or credentials into docs,
logs, examples, or generated reports.

Workflow prompt definitions are in `workflows/research/prompts.py` and
`workflows/exploration/prompts.py`; reusable/specialized prompts also live near
service functions. Structured output models constrain parsing/shape, but do not
guarantee factual correctness.

## Where model reasoning is used

- Research uses models for query/candidate/source interpretation and
  Evidence/qualification fact extraction. Final qualification status is
  calculated by deterministic application logic in
  `services/qualification.py`.
- The `research_source_ranking` role uses
  `LLM_RESEARCH_SOURCE_RANKING_PROVIDER`, which falls back to
  `LLM_RESEARCH_PROVIDER` and then `LLM_PROVIDER`.
  `OPENAI_RESEARCH_SOURCE_RANKING_MODEL` defaults to `gpt-6-luna`, and
  `OPENAI_RESEARCH_SOURCE_RANKING_REASONING_EFFORT` defaults to `low`.
  `ANTHROPIC_RESEARCH_SOURCE_RANKING_MODEL` defaults to `claude-sonnet-5`.
  The Anthropic adapter uses provider default reasoning behavior. The ranking
  request records its model, effective reasoning setting and prompt version
  in existing LLM telemetry.
- Exploration uses models for obligation generation, query generation, source
  ranking, Evidence extraction, Fact extraction, and Hypothesis generation.
  The `exploration_source_ranking` role uses
  `LLM_EXPLORATION_SOURCE_RANKING_PROVIDER` or inherits `LLM_PROVIDER`.
  `OPENAI_EXPLORATION_SOURCE_RANKING_MODEL` defaults to `gpt-6-luna`,
  `OPENAI_EXPLORATION_SOURCE_RANKING_REASONING_EFFORT` to `low`, and
  `ANTHROPIC_EXPLORATION_SOURCE_RANKING_MODEL` to `claude-sonnet-5`.
  `EXPLORATION_SOURCE_RANKING_TIMEOUT_SECONDS` defaults to 60. Ranking and
  LLM usage logs carry company and obligation IDs. Graph routing,
  persistence, ownership validation, and lifecycle status are application
  logic.
- Engagement Strategy generation uses the dedicated
  `engagement_strategy_generation` role with the existing structured provider
  abstraction. It receives persisted Campaign/Exploration context, the selected
  company profile, and the Target's selected Hypotheses with linked Facts and
  Evidence; the Facts and Evidence support those Hypotheses and are not
  independent Strategy sources. OpenAI uses the dedicated
  `OPENAI_ENGAGEMENT_STRATEGY_GENERATION_REASONING_EFFORT` setting, defaulting
  to `medium`; Anthropic requests do not receive this OpenAI-specific setting.
  Its service validates output shape and
  Hypothesis references before delegating transactional persistence. It does
  not search the web or start a background workflow; see the [Engagement
  specification](workflows/engagement-specification.md).
- The `engagement_contact_query_generation` role plans prioritized searches
  in one structured request per eligible Contact Discovery Run. Existing
  diagnostics record the prompt identity, effective settings, LLM usage,
  plan validation and query execution counts. The redacted validated plan is
  available in optional trace metadata when `LANGFUSE_CAPTURE_IO` is enabled
  and trace export is configured. The provider wrapper suppresses raw prompt
  and response capture. See the [configuration guide](development-and-operations.md#configuration-and-migrations).
- Engagement Contact Discovery extraction uses the dedicated
  `engagement_contact_discovery` role. Its optional provider override falls
  back to the Extraction provider and then the global LLM provider. Its
  dedicated model settings default to OpenAI `gpt-6-luna` or Anthropic
  `claude-sonnet-5`, depending on the resolved provider. OpenAI Contact
  Extraction reasoning effort is independently configurable and defaults to
  `medium`. The extraction operation interprets appointment, departure, and
  conflicting employment statements using the supplied page text, fetched title,
  and source URL. Its response includes a request-local Target Role reference.
  Application checks resolve that reference, validate the excerpt against the
  supplied page text, check local name and title anchors and the company anchor
  for third-party sources, and validate optional contact details. Current
  employment and the relationship between those anchors remain model judgments.
- The dedicated `engagement_contact_ranking` role takes the complete grounded,
  deduplicated collection when at least two contacts qualify. It returns an
  ordered permutation with a short business justification per reference.
  The service validates the entire response and falls back to the established
  deterministic ordering on provider failure, timeout, or invalid output.
  Provider telemetry records prompt identity, effective settings and usage.
  The ranking event adds counts, validation and fallback metadata, and ordered
  local references. Validated ranking reasons are available in opt-in trace
  metadata via `LANGFUSE_CAPTURE_IO`. Raw provider input and output capture is
  disabled for this operation.
  Contact Discovery also emits a terminal aggregate summary correlated by
  Strategy, Discovery Run, and Workflow Execution IDs. It summarizes
  query/source/fetch/extraction/grounding/deduplication/ranking and committed
  persistence outcomes; LLM and web wrappers continue to report provider-level
  timing and available usage separately.

### Contact Discovery diagnostic traces

With `LANGFUSE_CAPTURE_IO` enabled and trace export configured, Contact
Discovery adds two spans under the existing Strategy, Discovery Run, and
Workflow Execution correlation context.

- `engagement.contact_search_query` records each attempted query, its outcome,
  and up to 12 returned results in provider order. Each preview includes its
  URL, title, snippet, and selection or exclusion outcome. The returned and
  omitted counts account for results beyond the preview. Selected and
  duplicate results reference the same run-local source index.
- `engagement.contact_discovery_source` records each attempted fetch by source
  index, including the redacted request and final locator, fetch and processing
  outcomes, and extraction, acceptance, and rejection counts. Acceptance here
  means grounding succeeded before deduplication and ranking. Input-presence
  flags identify address and LinkedIn profile patterns in the extraction input.
  The per-channel counts distinguish absent values, attributed values, omitted
  values, and supplied values on rejected candidates that did not reach
  attribution. They also include fetched and extraction-input character counts,
  source-level rejection reasons, candidate rejection reason counts, and the
  matched target-role reference distribution.

Query, title, and snippet previews are limited to 500, 160, and 320 characters
respectively. URL previews are limited to 500 characters and strip user info,
queries, and fragments. The trace redactor suppresses recognizable email,
LinkedIn profile, phone, and credential patterns in free text. These previews
can still include public names and other text from search results. Page bodies,
contact records, and raw provider prompts and responses stay out of these spans.

The above is a high-level map; inspect each workflow graph and service before
changing call counts or semantics.

## Search and page retrieval

`src/virtual_company/tools/web_search.py` defines the search contract;
`exa_web_search.py` and `tavily_web_search.py` provide adapters, selected via
configuration/registry. Search results are candidate sources and do not by
themselves constitute persisted Evidence.

Fetching is defined by `tools/web_fetch.py` and implemented through
`httpx_web_fetch.py`; instrumentation wrappers record activity. Fetch limits
include timeout, response-byte/content-character bounds, and concurrency
settings. URL normalization is in `utils/url_normalization.py`. Inspect the
current implementation/tests for redirect, scheme, address/range, and response
handling before making security claims or changing fetch behavior.

`HttpxWebFetchTool` in `tools/httpx_web_fetch.py` accepts only absolute HTTP (S)
URLs without embedded credentials, resolves the host, rejects non-public/special
IP destinations, and connects to an already approved numeric address. Redirects
are not followed automatically: each hop is validated and limited to five
redirects. The client disables environment proxy trust, accepts HTML/plain text,
and bounds timeout, response bytes, and extracted text length. URL normalization
and telemetry sanitization are in `utils/url_normalization.py`. These are
concrete SSRF/resource controls, not a guarantee against every deployment-level
network policy issue. Test coverage is in `tests/tools/` and
`tests/services/test_exploration_fetch.py`; tests should use mocked providers
and local fixtures, not live company pages.

Contact Discovery treats a typed `WebFetchTimeoutError` as a recoverable
individual-source failure. The source diagnostic records the timeout and the
run continues within its existing selected-source limit; the HTTPX fetch
contract and other workflows are unchanged.

## Observability and usage

`src/virtual_company/observability/` provides structured logs and workflow/node,
HTTP, and LLM instrumentation. LLM usage accounting is under `llm/usage.py` and
instrumented provider modules. Web tools have instrumented search/fetch
wrappers. Optional OpenTelemetry and Langfuse behavior is configured in the
runtime/configuration. README states the current OpenTelemetry provider setup
does not include a configured span exporter or metric reader; therefore
`OTEL_ENABLED=true` alone does not export data. Langfuse is optional and
requires explicit configuration. Review current config and runtime before
relying on this operational limitation.

Research-oriented observability scripts/Make targets summarize retained logs;
they are not proof of provider billing. Token counts/costs may be unavailable
when providers do not report usage. See README “Observability.”

## Offline verification

Use unit tests with mocked provider clients, deterministic fixtures, and local
fetch fixtures. Examples include `tests/llm/`, `tests/tools/`,
`tests/services/test_exploration_search.py`, and
`tests/services/test_exploration_fetch.py`. Do not run provider-backed tests or
real web searches as a routine documentation or code check unless explicitly
requested and safely configured.
