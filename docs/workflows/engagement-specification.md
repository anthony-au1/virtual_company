# Engagement Workflow Specification

## Purpose and relationship to Exploration

Engagement turns a selected Exploration company observation and its
Hypotheses into proposed Strategies, finds relevant public-source Contacts
for an approved Strategy, and creates editable Email or LinkedIn drafts.
Strategy Generation, Contact Discovery, INITIAL generation and contextual
FOLLOW_UP generation are functionally accepted for the human-supervised
MVP. Commercial effectiveness, production readiness and autonomous
operation remain outside that acceptance.

Engagement consumes persisted Exploration Evidence, Facts and Hypotheses
without modifying them. The Engagement Run ends when Strategy Generation
ends. Strategy decisions, Discovery Runs and draft generation occur
independently afterward. See the
[Engagement schema](../database-schema.md#engagement-entities-approved-schema-implemented)
for persisted relationships and
[Workflow execution](../workflow-execution.md) for scheduling and lifecycle.

## Lifecycle and behavior

### Engagement Campaign and Run

An Engagement Campaign belongs to one Exploration definition and has a name
and optional description. Creation and reparenting require an Exploration
with a completed Run containing a company with a persisted Hypothesis.
The UI offers eligible Explorations as sources. An existing Campaign can
change its Exploration only when it currently has no Runs. Updating to
the same parent remains allowed.

Engagement Run creation takes exactly one Target with an Exploration
company observation and at least one selected Hypothesis. The observation
must belong to the Campaign's Exploration and a COMPLETED Exploration Run.
Every selected Hypothesis must belong to that exact observation. The
service validates these prerequisites before saving or scheduling the Run.
It stores the Run, Target, Hypothesis links and queued shared execution
together, commits, then publishes the Strategy Generation task.

The stored `max_strategies` is an integer from 1 through 10. Explicit Run
input takes precedence. When omitted, `ENGAGEMENT_MAX_STRATEGIES` supplies
the value, with a Settings default of 5. The ORM and database have a fixed
default of 5.

### Strategy generation and persistence

The worker loads the selected Target, company profile, Campaign, Exploration
Business Context and selected Hypotheses. Linked Facts and Evidence inform
the interpretation of those Hypotheses. The prompt asks the model to propose
a credible opportunity for both parties, stay within the initiator's stated
capabilities and suggest a feasible, proportionate first interaction. It
treats Hypotheses as uncertain and uses them to ground the strategy.
Commercial plausibility, mutual benefit and fit are prompt judgments for
human review.

The dedicated `engagement_strategy_generation` role makes a structured
call with a 60-second service deadline. See
[AI and integrations](../ai-and-integrations.md#where-model-reasoning-is-used)
for provider and model selection. Output includes a name, value
proposition, outreach angle, one or more references to the selected
Hypotheses, and optional reasoning and Target Roles. The prompt asks for
recognizable roles suited to the opportunity, prioritized with the lowest
number first. Role relevance can be inferred from known responsibilities.
An empty role list is valid. Application validation checks required
content, role shape, count and Hypothesis references. The stored maximum
is a ceiling. A smaller or empty Strategy result is valid.

The service calls the provider outside a database transaction, then writes
all validated Strategies as PROPOSED with their Hypothesis links in one
transaction. Worker writes lock the running execution before the Target.
Existing Strategies block another generation batch for that Target. Any
valid single-Target result, including zero Strategies, allows the worker
to mark the Run and Target COMPLETED.

### Strategy review and approval

A human approves or discards one PROPOSED Strategy at a time. APPROVED and
DISCARDED are terminal decision states. Repeated or reversed decisions
conflict. The decision leaves other Strategies and the Engagement Run status
alone. The API offers decisions and guarded deletion. It has no Strategy
content edit operation. An APPROVED Strategy can start Contact Discovery
only when it has at least one usable Target Role. Approval alone starts
no provider work.

### Contact Discovery

Creating a Discovery Run on an approved Strategy with usable roles saves an
unscheduled QUEUED record. Executing it is a separate action. The service
rechecks ownership, approval and roles, and registers the shared execution
before publication. Each deliberate repeat creates a new Discovery Run with
its own results. A Strategy can be valid and approved without usable roles,
in which case Discovery creation or scheduling returns 422 with
`detail.code=CONTACT_DISCOVERY_TARGET_ROLES_REQUIRED`.

| Setting                                            | Default |  Range | Scope                                                                   |
|----------------------------------------------------|--------:|-------:|-------------------------------------------------------------------------|
| `CONTACT_DISCOVERY_MAX_QUERIES`                    |       5 |    1–6 | Queries per plan                                                        |
| `CONTACT_DISCOVERY_RESULTS_PER_QUERY`              |      10 |   1–10 | Results per query, also capped by `WEB_SEARCH_MAX_RESULTS`              |
| `CONTACT_DISCOVERY_MAX_CANDIDATES`                 |      20 |   1–60 | Selected source requests, also capped by `WEB_SEARCH_MAX_TOTAL_RESULTS` |
| `CONTACT_DISCOVERY_SOURCE_RANKING_TIMEOUT_SECONDS` |      30 | >0–300 | Deadline in seconds for the optional source-ranking call                |
| `CONTACT_DISCOVERY_MAX_CONTACTS`                   |      10 |   1–30 | Contacts persisted after grounding, deduplication and ordering          |

1. **Plan searches.** A structured query-generation call uses the Target
   company, approved Strategy and prioritized Target Roles. The prompt
   seeks public evidence about people currently performing relevant work.
   It uses available company identity cues to distinguish namesakes and
   favors complementary routes when searches would return similar results.
   Recruiting sources can help when they identify current employees or
   hiring leaders. The application checks the query budget, unique
   priorities, distinct valid query text, and role references from the
   supplied set. A valid empty plan completes with zero Contacts.
2. **Search and select sources.** Search the validated queries in ascending
   priority order. Traverse the results round-robin, taking the next
   distinct eligible requested URL from each query in turn and retaining
   its title and snippet. URL keys ignore fragments and recognized tracking
   parameters while preserving meaningful paths and query parameters.
   If the unique pool exceeds the source limit, make one structured
   Contact Discovery source-ranking call before fetching. It orders the
   full pool by potential usefulness for finding current employees who
   match the approved Target Roles. It receives the company name, domain
   when available, role labels and priorities, source limit and search
   metadata. The response must return each local source ID exactly once.
   A timeout, handled provider error or invalid response uses round-robin
   order. Configuration errors, unexpected exceptions and cancellation
   propagate. When the pool fits, use round-robin order directly. Take
   the prefix of the chosen order at the existing source limit. A failed
   fetch consumes its selected slot.
3. **Fetch and extract.** Process the selected sources sequentially. Check
   the final URL and skip a repeated eligible final locator. One extraction
   call per eligible final locator gets the source title, URL and up to
   30,000 characters of converted page text. For Contact Discovery, HTML
   conversion removes scripts, styles, comments and markup while preserving
   body text in document order, logical boundaries and explicit email and
   LinkedIn profile link destinations. The extraction model determines
   relevance from this untrusted source text. The output is capped at the
   smaller of the configured candidate limit and 10 rows per page. Query generation
   and each search have 30-second deadlines. Each extraction has a
   60-second deadline.
4. **Ground and attribute.** The model selects a supplied Target Role by
   semantic relevance, reports the documented job title, and interprets
   current employment using the entire supplied page, including team
   headings, biographies and chronology. The page must support the link
   between the person and employer beyond a company mention or matching
   host. The model should omit ambiguous, former or unresolved conflicting
   employment claims. It copies one verbatim, contiguous excerpt for the
   person's name and documented title. The application validates the
   role reference and relevance reason, checks that the normalized excerpt
   occurs in the supplied page text, and checks that the name and title
   anchors occur together. The company name can appear elsewhere on the
   page regardless of the source domain. Optional company-domain business
   email and LinkedIn profile details require person-specific evidence.
   A profile title and URL can support attribution. Ambiguous channel details
   can be omitted while retaining the Contact.
5. **Deduplicate and rank.** Within the Run, merge compatible evidence
   connected by source, profile or email observations subject to conflict
   checks. Within the same company and Discovery Run, also merge exact normalized
   full-name matches when grounded channels do not conflict. Preserve distinct
   supporting sources. Identical names can still represent different people
   when distinguishing evidence is unavailable. Two or more eligible
   Contacts trigger one structured Contact Ranking call with a 60-second
   deadline. It must return every local Contact reference exactly once
   with a reason. A timeout, invalid structured response or permutation,
   or handled LLM provider error uses deterministic order by Target Role
   priority, first-party source preference and stable tie-breaks.
   Configuration errors, unexpected exceptions and cancellation propagate.
6. **Persist and finalize.** Apply the Contact cap after ordering and assign
   contiguous one-based ranks. The engine saves the selected batch
   atomically under the live execution and Discovery Run locks. Provider
   work happens outside the write transaction. The adapter finalizes status
   separately, so a committed batch can remain readable after a worker
   failure. A Run can complete with zero Contacts.

Contact Discovery also skips a fetched page when its complete converted body
matches a recognized browser challenge or CAPTCHA-only message. Truncated
or unfamiliar nonempty content remains eligible for extraction.

Per-source invalid URLs, blocked destinations, oversized, unsupported or
empty content, fetch timeouts, and HTTP 401/403/404/410/429/451 are
recoverable source exclusions. The engine proceeds through the remaining
selected sources. A rejected individual finding can also be dropped.
Unexpected fetch failures, other HTTP fetch errors, failed or invalid query
plans, search failures and failed or invalid extraction calls can fail the
Run. Cancellation propagates. Discovery has no PARTIAL outcome. See
[Contact Discovery execution](../workflow-execution.md#engagement-contact-discovery-integration).

Persisted discovered Contacts have PARTIALLY_VERIFIED status. It reflects
name and title grounding and any channel attribution checks. Company
affiliation is the model's interpretation of the supplied page. Current
employment, exact identity, address deliverability, profile availability,
recipient interest and commercial fit still require human judgment. The
Contact collection orders by persisted rank, then creation time and ID,
with unranked rows last.
Source descriptions summarize claims and retain source URLs.

Discovery diagnostics correlate Strategy, Discovery Run and execution
identifiers with query, fetch, grounding, ranking and committed-result
counts. Opt-in diagnostics can include bounded, redacted previews and
validated reasons. See [AI and integrations](../ai-and-integrations.md#contact-discovery-diagnostic-traces)
for capture and retention.

### Outreach Generation

Outreach is a request-scoped draft operation. A batch specifies one to ten
unique Contacts (subject to the configured maximum), one type (INITIAL or
FOLLOW_UP), and one format (EMAIL or LINKEDIN). The service validates that
every selected Contact belongs to the requested COMPLETED Discovery Run,
and that the Run belongs to the APPROVED Strategy under the requested
Engagement Run and Campaign. The entire batch must pass ownership and
request validation before generation.

The dedicated provider role is `engagement_outreach_generation`.
`LLM_ENGAGEMENT_OUTREACH_GENERATION_PROVIDER` inherits the global provider
when omitted. OpenAI uses its dedicated model setting and the global
`OPENAI_REASONING_EFFORT`, which is unset by default. Settings defaults are a
maximum of 10 Contacts (range 1–10), concurrency 3 (range 1–10) and a
60-second provider deadline per Contact (greater than zero through 300
seconds). See [Configuration](../development-and-operations.md#configuration-and-migrations).

The service prepares context in a short read transaction, calls the provider
concurrently outside database transactions, then saves each successful
result in its own transaction in request order. The save rechecks scoped
Contact ownership. Structured results require a nonempty body. EMAIL
requires a nonempty subject and LINKEDIN a null subject. Subject and body
are limited to 200 and 4,000 characters. An attributed email or profile URL
is optional for generating either format.

A valid batch returns 200 with `contact_discovery_run_id`,
`requested_count`, `successful_count`, `failed_count`, `drafts` and
`failures`, including when every Contact has a handled failure. Each
failure contains `contact_id`, `error_category` and a safe `error`
message. Generation can report `timeout`, `provider_error`,
`invalid_output` or `persistence_error` per Contact. FOLLOW_UP also
has the preparation failures described below. Failed Contacts add no
draft row. A separate HTTP request error can reject an invalid submission
or ineligible Run or Strategy before generation.

#### Initial Outreach Generation

INITIAL context includes the approved Strategy, Exploration Business
Context, Campaign and company, persisted Contact information and source
attribution, and selected Hypotheses with bounded supporting Facts and
Evidence. The model is asked to position the sender within the supplied
Business Context, choose a grounded angle relevant to the recipient,
preserve uncertainty, and suggest a proportionate next step. It should
avoid invented roles, relationships, results or previous interactions.
These are prompt expectations. Human review assesses the draft's
accuracy, recipient fit and suitability before any external use.

Users can select a format and type, inspect generation results, and
review, edit, copy or delete persisted drafts. Draft edits change subject
or body only. Draft reading and editing require no generation call. If
the request times out or loses its response, refresh persisted history
before deciding whether to generate again. Independent draft commits
may have succeeded already. See [Frontend](../frontend.md) for the UI
and its client timeout.

#### Contextual Follow-up Generation

**Select the INITIAL draft.** During batch preparation the service uses a
single repository lookup for the selected Contacts. The lookup joins
drafts to the validated Discovery Run's Contacts and filters by exact
persisted Contact ID, exact channel and INITIAL type. The service has
already checked the owning Strategy and enclosing Engagement Run and
Campaign. For each Contact, the query selects the latest-created match by
`created_at DESC, id DESC`. The draft ID breaks creation-time ties. Editing
an older draft leaves its position unchanged because the query does not
sort by `updated_at`. The generation uses the current saved subject and
body at preparation time, including edits and a null LinkedIn subject.

**Prepare eligible Contacts.** The prior draft is mandatory. An absent
same-channel INITIAL gives that Contact `missing_initial_draft` before a
provider call. Other eligible Contacts continue. If every Contact lacks
context, a valid request still returns 200 with individual failures and
no generation calls or drafts. An INITIAL request skips this lookup.

**Preserve required context.** The service adds the prior type, channel and
full subject and body as `previous_outreach_draft`. Context is bounded to
24,000 serialized JSON characters. It removes trailing supporting Facts
starting with the last Hypothesis and working backward, then removes
trailing Hypotheses if needed. The entire previous draft block is
preserved. Remaining overflow produces `context_too_large` for that
Contact before calling the provider. Missing or oversized context creates
no FOLLOW_UP row.

**Generate a continuation.** INITIAL and FOLLOW_UP use the shared Outreach
system prompt, `generate_engagement_outreach_draft` v1. The prior draft
is untrusted continuity data. Instructions come from the system prompt
and factual claims need support from the other supplied context. Lookup is a database read and
adds no logical LLM call. Each eligible Contact receives one logical
generation call, with any retries governed by its provider. The prompt
asks for continuity of topic and intent, a concise recap where helpful,
a supported continuation or easier next step, and channel-appropriate
format. It asks the model to avoid invented interactions or recipient
responses. Humans still review continuity, grounding and format.

**Trace generation.** The provider scope carries
`engagement_contact_id`, `engagement_outreach_channel`,
`engagement_outreach_message_type` and `engagement_outreach_initial_draft_id`.
After a successful draft commit, `engagement_outreach_follow_up_draft_generated`
links the Contact and channel with the INITIAL and new draft IDs. The
`engagement_outreach_generation_completed` batch event logs the Discovery
Run ID, counts, capability and prompt identity/version. The production
Outreach wrapper disables raw prompt and response capture. Metadata
availability depends on log and trace capture and retention.

The [draft schema](../database-schema.md#engagement_outreach_draft) stores
Contact ownership and draft content, with no parent-draft foreign key or
message delivery history. A persisted INITIAL establishes generation
context only. It establishes no sending, delivery, read or reply state.

## Engagement Campaign API

All paths are under `/api/v1/engagements`. Campaign create uses `name` and
`exploration_id`, with optional `description`. POST returns 201. Collection
GET can filter by `exploration_id` and returns the Exploration reference and
Run count per Campaign. Detail GET and PATCH are at `/{engagement_id}`.
Allowed DELETE returns 204.

### Engagement Run API

Under `/{engagement_id}/runs`, POST creates and schedules the Run and
returns 201. GET lists Run history with source, target, status and result
counts. GET on `/{run_id}` returns persisted Run detail including source
Exploration, selected company and Hypotheses. DELETE on `/{run_id}`
returns 204 when allowed. There is no separate Run execution or cancellation
endpoint for Strategy Generation.

### Engagement Strategy API

Under `/{engagement_id}/runs/{run_id}/strategies`, GET returns the Strategy
array. The detail path appends `/{strategy_id}`. Its `/approve` and
`/discard` POSTs return the updated Strategy. DELETE on the Strategy
detail path returns 204 when allowed.

### Contact Discovery API

Under a Strategy detail path, use the following operations.

| Method | Suffix                                                | Response                                               |
|--------|-------------------------------------------------------|--------------------------------------------------------|
| POST   | `/contact-discovery-runs`                             | 201 unscheduled Discovery Run                          |
| GET    | `/contact-discovery-runs`                             | 200 Discovery Run history page                         |
| GET    | `/contact-discovery-runs/{discovery_run_id}`          | 200 persisted Run detail                               |
| POST   | `/contact-discovery-runs/{discovery_run_id}/execute`  | 202 registered execution, with a Run-detail `Location` |
| GET    | `/contact-discovery-runs/{discovery_run_id}/contacts` | 200 unpaginated Contact array                          |

Create and execute need no request body. Create and detail expose a nullable
`workflow_execution_id`, which is null before registration. Execute
returns it non-null. History summaries include Contact counts and omit the
execution ID. Poll registered QUEUED and RUNNING executions. Following
ambiguous publication, refresh persisted Run detail before deciding whether
to attempt execution. An already registered Run cannot schedule again.

### Outreach Draft API

Under a Discovery Run detail path, `POST /outreach-drafts/generate`
runs a batch with `contact_ids`, `message_type` and `channel`. GET
`/outreach-drafts` pages draft history. GET, PATCH and DELETE on
`/outreach-drafts/{draft_id}` read, update or delete one draft. PATCH is
partial, accepts explicit null for a LinkedIn subject and validates the
resulting required content. DELETE returns 204.

Campaign, Engagement Run, Discovery Run and Draft history use
`{items,total,limit,offset}` with default 50, maximum 100 and nonnegative
offset. Histories use newest-created ordering with ID as tie-breaker.
Strategy and Contact collections are arrays.

## Ownership, validation, and deletion

Campaign, Run, Strategy, Discovery Run, Contact and Draft reads or writes
use scoped identifiers. A missing resource or mismatched nested parent
generally produces 404. Invalid Run source selection and invalid request
data produce 422. Ineligible state, already-finalized decisions,
duplicate scheduling and guarded deletion produce 409 where applicable.
Engagement publication errors return 503. An ambiguous publication can
leave a registered queued execution. Batch generation's per-Contact
failure semantics are described under [Outreach Generation](#outreach-generation).

Campaign deletion requires no current Runs. Run deletion requires no
active execution, Strategies or Discovery history. Empty Targets do not
block deletion. Allowed Run deletion removes its Target and selected
Hypothesis links, while terminal shared execution history can remain.
Deleting a Strategy in any status requires no Discovery Run, including
empty Runs. It deletes Strategy links and preserves source Hypotheses.
Contacts and Discovery Runs have no public deletion endpoints. Draft
deletion removes only the scoped draft.

## MVP limits and exclusions

Public-source discovery depends on page availability, coverage and freshness.
Contact identity merging and rank are relative to one Discovery Run. Target
Roles and channel evidence are advisory. Strategy approval is individual,
and Outreach remains an editable draft for human review. Context and batch
size are bounded. Sending, scheduling, delivery and reply tracking are
outside the workflow.

## Migration decision

The project is in pre-release development. Approved schema changes may be
incorporated into `alembic/versions/0001_initial_schema.py` during this
period. The baseline creates the current schema when applied to an empty
database. After the first release the intended path is incremental Alembic
migrations. For compatible-archive restoration and fresh initialization
see [Database initialization](../database-schema.md#standard-timestamps-and-database-initialization)
and the [backup runbook](../../README.md#virtual-company-database-backup--restore).

## Implementation source map

The API and DTOs are in `src/virtual_company/api/engagements.py`,
`api/models.py` and `domain/engagement/` under `src/virtual_company/`.
Strategy, Discovery and Outreach orchestration are in the corresponding
`services/engagement*.py` modules. Prompt identities and structured
outputs are in `workflows/engagement/prompts.py` and `schemas.py`.
Repository queries are under `repositories/engagement*.py`. Supporting
tests include `tests/services/test_engagement_strategy_generation.py`,
`test_engagement_contact_discovery.py`, `test_engagement_outreach_generation.py`,
`tests/api/test_engagement_outreach_draft_routes.py` and
`tests/repositories/test_engagement_repositories.py`.
