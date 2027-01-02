# AI and External Integrations

## LLM abstraction and configuration

Workflows and services request schema-constrained output through
`LLMProvider.generate_structured`. The inputs are a system prompt, a user
prompt and a Pydantic response model. `LLMRegistry.for_role` selects and
constructs the OpenAI or Anthropic implementation for an `LLMRole`.
`InstrumentedLLMProvider` adds correlation, operation timing and optional
capture at the call boundary. Application services validate the result
before using it. Provider code, role definitions and usage reporting live
in `src/virtual_company/llm/`.

### Configuration precedence

- **Code defaults** come from `src/virtual_company/config.py`. The public
  `.env.example` is a setup template. Once copied and loaded, its values
  are environment overrides, even when they equal the defaults. Historical
  observed model settings describe those runs. See
  [Operational configuration](development-and-operations.md#operational-configuration)
  for process environment and Compose precedence.
- **Provider selection** uses the first nonempty provider in the role's
  documented chain. `LLM_PROVIDER` defaults to `openai`. Overrides choose
  a provider for a role, without automatic failover on provider errors.
  Provider names are case-insensitive. A selected provider needs its own
  `OPENAI_API_KEY` or `ANTHROPIC_API_KEY` and usable model configuration.
  Keys are optional in Settings and required when the corresponding adapter
  is constructed.
- **Model selection** follows the resolved provider, then the field in the
  matrix. OpenAI has a dedicated field for every role and no shared global
  model field. Anthropic shares `ANTHROPIC_MODEL` for Research, Extraction
  and Qualification. Other Anthropic roles have dedicated fields. Dedicated
  model fields use their own defaults and do not fall back on blank.
- **OpenAI effort** uses the dedicated field where shown. For `research`,
  a nonempty `OPENAI_RESEARCH_REASONING_EFFORT` takes precedence over
  `OPENAI_REASONING_EFFORT`. Other roles without a dedicated effort field
  use the global setting. Both optional fields default to unset and
  normalize blank to unset. When the resolved value is unset, the adapter
  omits the reasoning parameter. Supported Settings literals are `none`,
  `minimal`, `low`, `medium`, `high`, `xhigh` and `max`. The selected
  model must also support the value. Anthropic receives no OpenAI effort
  setting.
- **Settings propagation** uses the instance supplied to `LLMRegistry`
  or the cached `get_settings()` instance when omitted. The registry
  passes its resolved model, key, role, token limit, reasoning effort and
  the same Settings instance on the OpenAI path. `OpenAIProvider` uses
  that instance to initialize transport when it constructs its SDK client.
  An injected SDK client retains its own transport. Anthropic receives its
  model, key and role and constructs its client with SDK defaults.

### LLM configuration matrix

Each row corresponds to a registry role. Some roles serve several prompt
operations. Unless a chain is shown, a blank or omitted role provider
override inherits `LLM_PROVIDER`. All Anthropic model fields in the
table default to `claude-sonnet-5`. “Global” in the effort column means
`OPENAI_REASONING_EFFORT`, default unset. A dash in the deadline column
means the operation relies on the provider transport without a dedicated
service deadline. The listed deadlines cover the logical provider call.
The fixed service deadlines have no environment variable.

| Role and purpose                                                                        | Provider override                                                                | OpenAI model field and code default                                | OpenAI reasoning effort                                               | Anthropic model field                                | Operation deadline                                                  |
|-----------------------------------------------------------------------------------------|----------------------------------------------------------------------------------|--------------------------------------------------------------------|-----------------------------------------------------------------------|------------------------------------------------------|---------------------------------------------------------------------|
| `research` · discovery, company and follow-up queries, company candidate ranking        | `LLM_RESEARCH_PROVIDER`                                                          | `OPENAI_RESEARCH_MODEL` · `gpt-6.1-terra`                          | `OPENAI_RESEARCH_REASONING_EFFORT` → global                           | `ANTHROPIC_MODEL`                                    | —                                                                   |
| `research_source_ranking` · order eligible company sources                              | `LLM_RESEARCH_SOURCE_RANKING_PROVIDER` → `LLM_RESEARCH_PROVIDER` → global        | `OPENAI_RESEARCH_SOURCE_RANKING_MODEL` · `gpt-6-luna`              | `OPENAI_RESEARCH_SOURCE_RANKING_REASONING_EFFORT` · low               | `ANTHROPIC_RESEARCH_SOURCE_RANKING_MODEL`            | —                                                                   |
| `extraction` · candidate mentions, Research page attribution and Evidence               | `LLM_EXTRACTION_PROVIDER`                                                        | `OPENAI_EXTRACTION_MODEL` · `gpt-6-luna`                           | Global                                                                | `ANTHROPIC_MODEL`                                    | —                                                                   |
| `qualification_fact_extraction` · facts for deterministic Research qualification        | Uses `LLM_EXTRACTION_PROVIDER` → global                                          | `OPENAI_QUALIFICATION_FACT_EXTRACTION_MODEL` · `gpt-6.1-terra`     | Global                                                                | `ANTHROPIC_MODEL`                                    | 30 s                                                                |
| `obligation_generation` · shared questions from Business Context                        | `LLM_OBLIGATION_GENERATION_PROVIDER`                                             | `OPENAI_OBLIGATION_GENERATION_MODEL` · `gpt-6.1-terra`             | Global                                                                | `ANTHROPIC_OBLIGATION_GENERATION_MODEL`              | 30 s                                                                |
| `exploration_query_generation` · company-and-obligation search plan                     | `LLM_EXPLORATION_QUERY_GENERATION_PROVIDER`                                      | `OPENAI_EXPLORATION_QUERY_GENERATION_MODEL` · `gpt-6.1-terra`      | Global                                                                | `ANTHROPIC_EXPLORATION_QUERY_GENERATION_MODEL`       | 30 s                                                                |
| `exploration_source_ranking` · order the over-limit source pool                         | `LLM_EXPLORATION_SOURCE_RANKING_PROVIDER`                                        | `OPENAI_EXPLORATION_SOURCE_RANKING_MODEL` · `gpt-6.1-terra`        | `OPENAI_EXPLORATION_SOURCE_RANKING_REASONING_EFFORT` · medium         | `ANTHROPIC_EXPLORATION_SOURCE_RANKING_MODEL`         | `EXPLORATION_SOURCE_RANKING_TIMEOUT_SECONDS` · 60 s                 |
| `exploration_evidence_extraction` · ground claims in fetched page text                  | `LLM_EXPLORATION_EVIDENCE_EXTRACTION_PROVIDER`                                   | `OPENAI_EXPLORATION_EVIDENCE_EXTRACTION_MODEL` · `gpt-6-luna`      | Global                                                                | `ANTHROPIC_EXPLORATION_EVIDENCE_EXTRACTION_MODEL`    | —                                                                   |
| `exploration_fact_extraction` · normalize Evidence into supported Facts                 | `LLM_EXPLORATION_FACT_EXTRACTION_PROVIDER`                                       | `OPENAI_EXPLORATION_FACT_EXTRACTION_MODEL` · `gpt-6.1-terra`       | Global                                                                | `ANTHROPIC_EXPLORATION_FACT_EXTRACTION_MODEL`        | `EXPLORATION_FACT_EXTRACTION_TIMEOUT_SECONDS` · 60 s per chunk      |
| `exploration_hypothesis_generation` · propose interpretations of company Facts          | `LLM_EXPLORATION_HYPOTHESIS_GENERATION_PROVIDER`                                 | `OPENAI_EXPLORATION_HYPOTHESIS_GENERATION_MODEL` · `gpt-6.1-terra` | Global                                                                | `ANTHROPIC_EXPLORATION_HYPOTHESIS_GENERATION_MODEL`  | `EXPLORATION_HYPOTHESIS_GENERATION_TIMEOUT_SECONDS` · 60 s          |
| `engagement_strategy_generation` · propose mutual-value Strategies and Target Roles     | `LLM_ENGAGEMENT_STRATEGY_GENERATION_PROVIDER`                                    | `OPENAI_ENGAGEMENT_STRATEGY_GENERATION_MODEL` · `gpt-6.1-terra`    | `OPENAI_ENGAGEMENT_STRATEGY_GENERATION_REASONING_EFFORT` · medium     | `ANTHROPIC_ENGAGEMENT_STRATEGY_GENERATION_MODEL`     | 60 s                                                                |
| `engagement_contact_query_generation` · plan prioritized contact searches               | `LLM_CONTACT_DISCOVERY_QUERY_GENERATION_PROVIDER`                                | `OPENAI_CONTACT_DISCOVERY_QUERY_GENERATION_MODEL` · `gpt-6-luna`   | `OPENAI_CONTACT_DISCOVERY_QUERY_GENERATION_REASONING_EFFORT` · medium | `ANTHROPIC_CONTACT_DISCOVERY_QUERY_GENERATION_MODEL` | 30 s                                                                |
| `engagement_contact_source_ranking` · order an over-limit Contact Discovery source pool | `LLM_CONTACT_DISCOVERY_SOURCE_RANKING_PROVIDER`                                  | `OPENAI_CONTACT_DISCOVERY_SOURCE_RANKING_MODEL` · `gpt-6-luna`     | `OPENAI_CONTACT_DISCOVERY_SOURCE_RANKING_REASONING_EFFORT` · medium   | `ANTHROPIC_CONTACT_DISCOVERY_SOURCE_RANKING_MODEL`   | `CONTACT_DISCOVERY_SOURCE_RANKING_TIMEOUT_SECONDS` · 30 s           |
| `engagement_contact_discovery` · extract Contact candidates and match roles             | `LLM_ENGAGEMENT_CONTACT_DISCOVERY_PROVIDER` → `LLM_EXTRACTION_PROVIDER` → global | `OPENAI_ENGAGEMENT_CONTACT_DISCOVERY_MODEL` · `gpt-6-luna`         | `OPENAI_ENGAGEMENT_CONTACT_DISCOVERY_REASONING_EFFORT` · medium       | `ANTHROPIC_ENGAGEMENT_CONTACT_DISCOVERY_MODEL`       | 60 s per source                                                     |
| `engagement_contact_ranking` · order grounded Contacts                                  | `LLM_CONTACT_DISCOVERY_RANKING_PROVIDER`                                         | `OPENAI_CONTACT_DISCOVERY_RANKING_MODEL` · `gpt-6-luna`            | `OPENAI_CONTACT_DISCOVERY_RANKING_REASONING_EFFORT` · low             | `ANTHROPIC_CONTACT_DISCOVERY_RANKING_MODEL`          | 60 s                                                                |
| `engagement_outreach_generation` · INITIAL and contextual FOLLOW_UP drafts              | `LLM_ENGAGEMENT_OUTREACH_GENERATION_PROVIDER`                                    | `OPENAI_ENGAGEMENT_OUTREACH_GENERATION_MODEL` · `gpt-6.1-terra`    | Global                                                                | `ANTHROPIC_ENGAGEMENT_OUTREACH_GENERATION_MODEL`     | `ENGAGEMENT_OUTREACH_GENERATION_TIMEOUT_SECONDS` · 60 s per Contact |

The public example keeps OpenAI as the global provider, leaves the role
provider overrides blank, and repeats the table's model and effort defaults
except for two explicit overrides. It sets
`OPENAI_QUALIFICATION_FACT_EXTRACTION_MODEL=gpt-6-luna` instead of the
Settings default `gpt-6.1-terra`, and
`OPENAI_RESEARCH_REASONING_EFFORT=low` instead of unset. Qualification
inherits Extraction's **provider selection** and selects its **own OpenAI
model**. Outreach uses its own model fields and inherits global OpenAI
effort. There is no Outreach-specific effort variable.

## Provider reliability

### OpenAI Responses API

OpenAI uses the SDK's Responses structured parser with the response model
as `text_format`. The raw response wrapper's second parse step is local
and makes no additional request. The adapter rejects any present response
status other than `completed`, including `incomplete`, and rejects
missing parsed output. An absent status can pass if parsed output is
present. Response usage is reported before completion checks where
available. Local parse errors can emit metadata-only diagnostics, with
validation, content-filter and length parse failures translated into
structured-output errors. The operation may apply further semantic,
ownership or format checks.

| Settings field                                              | Default | Constraint and effect                                                                       |
|-------------------------------------------------------------|--------:|---------------------------------------------------------------------------------------------|
| `OPENAI_CONNECT_TIMEOUT_SECONDS`                            |       5 | Positive seconds, HTTPX connect timeout                                                     |
| `OPENAI_READ_TIMEOUT_SECONDS`                               |     120 | Positive seconds, HTTPX read, write and pool timeouts                                       |
| `OPENAI_MAX_RETRIES`                                        |       1 | Nonnegative integer, SDK retry budget                                                       |
| `OPENAI_MAX_OUTPUT_TOKENS`                                  |  32,768 | Positive integer, shared request output limit                                               |
| `OPENAI_RESEARCH_MAX_OUTPUT_TOKENS`                         |   4,096 | Positive integer or blank, for the `research` role only. Blank resolves to the shared limit |
| `OPENAI_CONTACT_DISCOVERY_SOURCE_RANKING_MAX_OUTPUT_TOKENS` |   4,096 | Positive integer, OpenAI output limit for Contact Discovery source ranking                  |

The transport values apply across OpenAI roles and use the supplied
Settings instance. The read timeout limits socket inactivity. Total
duration can include SDK retries, backoff and other transport phases.
With one retry, a retryable SDK request may make up to two attempts.
Output limits include reasoning tokens counted by the provider and
depend on the model's supported capacity.

### Anthropic Messages API

Anthropic uses `messages.parse` with the response model as `output_format`
and a fixed `max_tokens` of 4,096. The adapter accepts only `end_turn`
and `stop_sequence` as successful stop reasons, and still requires
`parsed_output`. It identifies `max_tokens` and
`model_context_window_exceeded` as incomplete and rejects all other
stop reasons, including `tool_use`, an unknown reason or an absent
reason. A parsed object alone is insufficient. The adapter uses SDK
timeout and retry defaults and has no application-level Anthropic
transport variables corresponding to the OpenAI fields.

### Error and retry boundaries

Both adapters translate SDK authentication and rate-limit failures to
`LLMAuthenticationError` and `LLMRateLimitError`, SDK timeouts to
`TimeoutError`, SDK response-validation failures to
`LLMStructuredOutputError`, and other SDK API errors to `LLMError`.
Unsupported provider names and missing required configuration produce
`LLMConfigurationError`. Unexpected exceptions can propagate. A service
deadline can end a logical call before the SDK exhausts its retries.
Ranking fallback, any application-level reattempt, and worker lifecycle
recovery are distinct from SDK retries.

## Prompt inventory and versioning

The workflow prompt modules declare 20 active identities. Each remains
`v1` during the current pre-release period. Pre-release prompt corrections
do not require a version increment. Preserve recorded prompt identity,
version and other telemetry for historical runs as emitted. A historical
`v1` identifies the pre-release contract and may refer to different text
than today's `v1`. After the first release, preserve appropriate version
traceability when prompts evolve. Treat fetched pages, snippets, evidence,
prior drafts and other contextual content as data. The prompts define how
to use that data, and the application validates the resulting shape and
supported references.

### Research prompts

Source: [Research prompts](../src/virtual_company/workflows/research/prompts.py).

| Identity                            | Version | Role                            | Inputs → output                                                                                           |
|-------------------------------------|---------|---------------------------------|-----------------------------------------------------------------------------------------------------------|
| `generate_search_queries`           | v1      | `research`                      | Campaign definition → discovery queries                                                                   |
| `extract_company_candidates`        | v1      | `extraction`                    | Search result metadata → candidate mentions and identity hints                                            |
| `rank_company_candidates`           | v1      | `research`                      | Aggregated candidates, source provenance and Campaign criteria → bounded ranked selection                 |
| `rank_company_sources`              | v1      | `research_source_ranking`       | Company, criteria, retrieval target and source metadata → ordered source references and reasons           |
| `generate_company_queries`          | v1      | `research`                      | Selected company and criteria → company-specific queries                                                  |
| `generate_followup_company_queries` | v1      | `research`                      | Company, unresolved criteria, Evidence and query history → targeted follow-up queries                     |
| `validate_company_page_attribution` | v1      | `extraction`                    | Company identity and fetched page → page attribution decision                                             |
| `extract_company_evidence`          | v1      | `extraction`                    | Attributed page and target criteria → claims with literal excerpts                                        |
| `extract_qualification_facts`       | v1      | `qualification_fact_extraction` | Criteria and Evidence labeled `E1`, `E2`, … → categorical and employee-count facts citing `evidence_refs` |

Research user prompts omit Campaign and Company UUIDs from serialized context.
The application keeps those IDs for workflow state, observability and persistence.

Research qualification assigns local Evidence refs in prompt order after
scope and eligibility checks. Exact refs resolve to persistent Evidence UUIDs
before domain validation, caching, and qualification persistence. Unknown
refs fail the extraction under its existing retry policy.

### Exploration prompts

Source: [Exploration prompts](../src/virtual_company/workflows/exploration/prompts.py).

| Identity                           | Version | Role                                | Inputs → output                                                                                 |
|------------------------------------|---------|-------------------------------------|-------------------------------------------------------------------------------------------------|
| `generate_exploration_obligations` | v1      | `obligation_generation`             | Business Context and obligation limit → shared research questions                               |
| `generate_exploration_queries`     | v1      | `exploration_query_generation`      | Selected company, Business Context and obligation → search queries                              |
| `rank_exploration_sources`         | v1      | `exploration_source_ranking`        | Company, context, obligation, limit and source metadata → ordered source references and reasons |
| `extract_exploration_evidence`     | v1      | `exploration_evidence_extraction`   | Company, obligation and fetched page → company-specific claims with excerpts                    |
| `extract_exploration_facts`        | v1      | `exploration_fact_extraction`       | Company Evidence chunk → Facts linked to supplied Evidence references                           |
| `generate_exploration_hypotheses`  | v1      | `exploration_hypothesis_generation` | Company, Business Context and Facts → Hypotheses linked to supplied Fact references             |

### Engagement prompts

Source: [Engagement prompts](../src/virtual_company/workflows/engagement/prompts.py).

| Identity                              | Version | Role                                  | Inputs → output                                                                                                               |
|---------------------------------------|---------|---------------------------------------|-------------------------------------------------------------------------------------------------------------------------------|
| `generate_engagement_strategies`      | v1      | `engagement_strategy_generation`      | Campaign, company, Business Context and selected Hypotheses with support → Strategies, Target Roles and Hypothesis references |
| `engagement_contact_query_generation` | v1      | `engagement_contact_query_generation` | Company, approved Strategy, roles and budget → prioritized plan with role references and reasons                              |
| `engagement_contact_source_ranking`   | v1      | `engagement_contact_source_ranking`   | Company, approved Target Roles, selection limit and complete eligible search metadata → ordered source IDs with reasons       |
| `engagement_contact_extraction`       | v1      | `engagement_contact_discovery`        | Strategy and role context, fetched page and limits → candidate roles, titles, excerpts and optional channel details           |
| `engagement_contact_ranking`          | v1      | `engagement_contact_ranking`          | Strategy, Target Roles and grounded candidate summaries → ordered Contact references with reasons                             |
| `generate_engagement_outreach_draft`  | v1      | `engagement_outreach_generation`      | Request format/type, Strategy, Contact, Business Context, support and prior INITIAL for FOLLOW_UP → subject and body          |

## Where model reasoning is used

The [Research guide](workflows/research.md#graph-execution) separates
semantic ranking and Evidence interpretation from deterministic candidate
validation, literal excerpt checks and qualification. In
[Exploration](workflows/exploration.md#evidence-facts-hypotheses-and-traceability),
the selected company is the subject and the obligation and Business Context
shape the research objective. The model judges whether a third-party page
supports a claim about that subject. The application checks the literal
excerpt and enforces same-company ownership across Evidence, Facts and
Hypotheses. It does not independently verify semantic attribution.

[Strategy Generation](workflows/engagement-specification.md#strategy-generation-and-persistence)
uses selected Hypotheses with linked support to propose feasible mutual
value. Runtime validates shape, count and selected references. Approval is
an individual human decision. In
[Contact Discovery](workflows/engagement-specification.md#contact-discovery),
the model proposes searches, interprets current company affiliation using
the full supplied page and matches supplied Target Roles semantically.
The application checks query plan constraints, literal excerpts, local
person and title anchors, role references and optional channel attribution.
PARTIALLY_VERIFIED describes those grounding and attribution checks.
Current employment, identity, deliverability and commercial fit require
review.

### Ranking and fallback

| Operation                        | Invocation and validation                                                                                                                                                                     | Failure behavior                                                                                                                                                                                                                                |
|----------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Research company ranking         | One Research-role call on the grouped pool. Returns a bounded selection rather than an exact permutation. App matches candidate identities and filters supporting URLs to supplied provenance | No deterministic company-ranking fallback. Invalid identities or references are excluded. A provider error can fail the Run                                                                                                                     |
| Research source ranking          | Two or more eligible results per company and stage. Requires a reason and complete permutation of local `s1`, `s2`, … references                                                              | Invalid output or call failure uses original eligible order. The provider transport governs timeout                                                                                                                                             |
| Exploration source ranking       | Pool strictly exceeds the successful fetch limit. Requires a reason and complete permutation of local source references                                                                       | Missing configured ranking provider, timeout, call failure or invalid permutation uses original deduplicated order                                                                                                                              |
| Contact Discovery source ranking | Pool strictly exceeds the fetch attempt limit. Requires reasons and a complete permutation of local source IDs. The existing attempt limit applies after ordering.                            | Timeout, invalid response or permutation, and handled LLM errors use the round-robin prefix. Configuration errors, unexpected exceptions and cancellation propagate.                                                                            |
| Contact ranking                  | At least two grounded deduplicated Contacts. Requires reasons and complete permutation of local `c1`, `c2`, … references                                                                      | Timeout, response validation, invalid permutation and handled LLM errors use deterministic incoming order (role priority, first-party preference and stable tie-breaks). Configuration errors, unexpected exceptions and cancellation propagate |

Ranked orders guide retrieval in Research, Exploration and Contact Discovery. Contact ranking
guides selection before run-scoped Contact ranks are persisted. Reasons and
fallback information may be available in diagnostics, depending on stage
and capture. They are separate from persisted rank or Evidence.
See [Research source ranking](workflows/research.md#research-source-ranking)
and [Exploration source ranking](workflows/exploration.md#exploration-source-ranking).

## Search and page retrieval

`src/virtual_company/tools/registry.py` selects Tavily (default) or Exa
through `WEB_SEARCH_PROVIDER` and builds the HTTPX page fetcher. The
application chooses queries, per-query limits and workflow-specific pool
limits. The adapters return candidate URLs and metadata.

- **Tavily** uses general search at basic or advanced depth. It requests
  usage and omits generated answers, raw content and images. Reported
  numeric credits produce an actual usage event. The adapter translates
  invalid credentials, quota/rate limits, HTTPX timeout and other search
  errors. It adds no application retry loop.
- **Exa** uses instant search with highlights capped at 500 characters per
  result request. Its adapter can attempt up to three calls for HTTP
  502/503/504 and HTTPX timeout or transport errors, with bounded
  exponential backoff and jitter. Authentication (401/403) and rate
  limits (429) are translated directly. The adapter returns no search
  usage amount. In Contact Discovery, each logical search has a
  30-second service deadline, including retry time.
- **HTTPX fetch** accepts absolute HTTP (S) URLs without user credentials,
  checks public destinations and revalidates each redirect up to five
  hops. The client disables environment proxy trust. The adapter enforces
  transport timeout, response byte and extracted character limits,
  accepts HTML/plain text and preserves requested versus final URL. It
  converts HTML with the shared lxml-based, content-preserving converter and
  retains explicit contact link destinations. It may try another approved
  address after connection failure. Workflow retry and backfill rules remain separate.
  Research may revisit eligible
  transient failures once. Exploration backfills within its requested-URL
  pool. Contact Discovery proceeds through selected sources after typed
  unavailable errors or fetch timeouts. Unexpected fetch and invalid
  search/extraction failures can fail its Run.

Interpret counters in stage order. Search returns rows, often with
duplicates. Source selection uses distinct eligible candidates. Fetch
attempts and successful slots are separate. A successful fetch can still
fail attribution or yield no accepted Evidence. One accepted page can
support multiple persisted Evidence records. Requested URL and final URL
grouping also differ by workflow.

## Outreach integration

INITIAL and contextual FOLLOW_UP use the shared
`generate_engagement_outreach_draft` v1 system prompt and Outreach role.
The service validates a nonempty body and an Email subject or a null
LinkedIn subject. It bounds serialized input to 24,000 characters.
FOLLOW_UP treats the selected saved INITIAL as untrusted continuity data
and preserves it during context reduction. A database read supplies that
context, leaving one logical generation call per eligible Contact with
any transport retries handled by the provider. Draft content is for human
review. The configured service disables raw prompt and response capture.
See the [canonical FOLLOW_UP contract](workflows/engagement-specification.md#contextual-follow-up-generation)
for selection, failures and persistence.

## Observability and usage

Application context can bind business Run, execution, node, capability,
prompt identity and version to provider events. A wrapped LLM operation has
a `logical_llm_call_id` for correlating its start, completion, failure
and available provider usage. Provider request or response IDs are useful
when supplied. These events provide operational correlation. Historical
availability depends on emission, export and retention. See
[Observability and telemetry collection](development-and-operations.md#observability-and-telemetry-collection).

### AI usage and cost accounting

| Layer       | Available telemetry                                                                                                                                                                                                               |
|-------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| LLM wrapper | Logical request outcomes and duration. A single call may produce several transport attempts. Configured retry count is a budget, not an observed attempt count                                                                    |
| OpenAI      | Reported input, output, total, reasoning and cached input tokens, cache-write metadata where present, IDs, status, incomplete reason and service tier. Local parse-failure diagnostics may contain a subset of usage and metadata |
| Anthropic   | Reported input/output tokens, cache-read and cache-creation input tokens, IDs and stop reason. This adapter does not emit separate reasoning or total-token fields                                                                |
| Search      | Logical adapter timing, result counts and failures. Tavily can emit actual provider-reported credits. Exa may emit retry warnings but supplies no usage total                                                                     |
| Fetch       | Attempt outcomes and durations, failure category, applicable HTTP status, content type/length and truncation. These are resource metrics, without a provider charge field                                                         |

`llm_usage_reported` records response usage when available, including
some incomplete responses. Missing usage, SDK retries, transport failure
and unretained logs can leave gaps. The Research summary groups available
LLM tokens by provider/model/role and reports search usage. The Research
cost view renders reported search credits and displays estimated credits
separately if such usage events exist. Current adapters emit actual
numeric Tavily credits and no Exa credits. Missing usage is unavailable,
not zero. No runtime model-specific price configuration or monetary LLM
charge calculation is implemented in this report path. A monetary
estimate would need a separate pricing schedule and the relevant model,
service tier and cache/token categories. Provider-reported credits and
local estimates cannot establish actual billing. The Research summary
labels its retry count as fact-extraction retries. It does not enumerate
SDK transport attempts.

### Contact Discovery diagnostic traces

The Contact Discovery summary reports aggregate stage outcomes, counters
and durations. `engagement_contact_source_ranking_completed` records the
ranking decision, pool size, source limit, selected count, duration,
provider, model, prompt identity and fallback reason. Existing LLM
events account for the logical call and available provider usage. The
Contact ranking event covers the separate downstream operation on
grounded Contacts.

With `LANGFUSE_CAPTURE_IO=true` and working trace export,
`engagement.contact_search_query` can report prioritized queries and up
to 12 result previews per query, including selection dispositions and a
run-local source index. Query, title and snippet previews are capped at
500, 160 and 320 characters respectively.
`engagement.contact_discovery_source` can report
requested/final URL previews, failure classification, extraction size,
grounding and optional channel-attribution counts. The grounding validator's
rejection codes cover required fields, excerpt integrity and local name/title
association.
Validated plan and ranking reasons can appear in opt-in observations.
Ranking reasons are not business records.

Contact Discovery LLM wrappers follow the global `LANGFUSE_CAPTURE_IO`
setting, which defaults to false. When Langfuse and capture are enabled,
provider observations can include raw source-ranking prompts and responses,
page content and structured contact findings. Search-result and fetch-URL
capture remain disabled in the configured tools. Separate opt-in query
and source previews are bounded and redact recognizable address, profile,
phone and credential patterns, but may still contain public names or
contextual content. The global capture flag also does not govern every
ordinary metadata span. For example, a search wrapper configured to
capture results includes query, title and sanitized URL data independently.
Treat exported diagnostics and logs as potentially sensitive.

### Outreach diagnostic correlation

For FOLLOW_UP, provider metadata correlates the Contact, format, type and
selected INITIAL ID. After a successful write,
`engagement_outreach_follow_up_draft_generated` links the INITIAL and
new draft IDs with Contact and channel.
`engagement_outreach_generation_completed` reports batch counts, Discovery
Run and prompt identity/version. Batch responses provide the per-Contact
failure categories. Raw Outreach input and output remain disabled even
with global capture enabled. No draft proves prior sending or receipt.

## Offline verification

Use the source and test assertions in `tests/llm/`, `tests/tools/` and
workflow-specific service tests to check integration contracts. Mock
provider clients or use local fixture pages for offline tests. See
[Testing and coverage](development-and-operations.md#testing-and-coverage).
