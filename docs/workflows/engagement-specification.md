# Engagement Workflow Specification

**Status:** Approved business contract; Phase 1 persistence, Phase 2
repositories/domain services, Phase 3 Campaign and Run APIs, Phase 4A Strategy
generation and persistence, Phase 4B Strategy management APIs, and Phase 5
asynchronous Strategy generation are implemented. Phase 6A implements the
Contact Discovery engine, Phase 6B its TaskIQ/LangGraph execution, and Phase 6C
its REST API. Phase 7A implements the Outreach Generation service. Phase 8B.1
and 8B.2 implement the canonical paginated APIs and corrections. Phase 8B.3
implements Engagement Campaign management, paginated Run history, eligible
source selection, Run creation, and persisted Run details in the frontend.
Phase 8C implements Run Strategy listing and persisted Strategy details,
Strategy approve/discard/delete actions, and guarded Engagement Run deletion.
Phase 8D implements Contact Discovery history, explicit Run creation and
execution, and persisted Run/contact details in the frontend. Outreach Draft
generation and Draft management are implemented in the Phase 8E frontend.
This document is authoritative for Engagement business behavior. The original
Phase 8B frontend implementation was discarded before Phase 8B.1; its
implementation report is historical and superseded by the current typed API
contracts and this specification.
The canonical source for database table definitions is
[`docs/database-schema.md`](../database-schema.md#engagement-entities-approved-schema-implemented).

## Purpose and relationship to Exploration

Engagement turns a selected company observation and its supporting Exploration
Hypotheses into proposed outreach strategies, then finds relevant people and
creates editable outreach drafts. It belongs to one Exploration Campaign and
consumes its persisted `exploration_company` observations and
`exploration_hypothesis` records. Engagement is downstream and read-only with
respect to Exploration: it must not alter the source Evidence, Facts, or
Hypotheses. A selected hypothesis must belong to the selected company
observation; enforce this provenance in the service layer.

Engagement Campaigns are reusable definitions. Engagement Runs are background
executions that end when strategy generation ends. Strategy approval,
Contact Discovery, and Outreach Generation are separate later operations and
must not change or reopen the Engagement Run.

## Engagement Campaign API

Campaign and Run APIs are registered at `/api/v1/engagements`. They follow the
existing FastAPI request/response, dependency-injection, validation, and error
handling conventions. Authentication is not currently provided by the
application's comparable API routes, and this API adds no separate mechanism.

| Method   | Path                                  | Success | Purpose                                |
|----------|---------------------------------------|--------:|----------------------------------------|
| `POST`   | `/api/v1/engagements`                 |   `201` | Create a Campaign                      |
| `GET`    | `/api/v1/engagements`                 |   `200` | Paginated Campaign collection          |
| `GET`    | `/api/v1/engagements/{engagement_id}` |   `200` | Retrieve one Campaign                  |
| `PATCH`  | `/api/v1/engagements/{engagement_id}` |   `200` | Update permitted Campaign fields       |
| `DELETE` | `/api/v1/engagements/{engagement_id}` |   `204` | Delete a Campaign with no current Runs |

Create requires `name` and `exploration_id`; `description` is optional and may
be null. PATCH accepts any subset of `name`, `description`, and
`exploration_id`; unsupported fields are rejected. Campaign responses contain
`id`, `name`, `description`, `exploration_id`, an `exploration` `{id,name}`
reference, `run_count`, `created_at`, and `updated_at`. The collection accepts
optional `exploration_id`, `limit` (1–100, default 50), and `offset` (default
0), and returns `items`, `total`, `limit`, and `offset`. Results are ordered
newest first by creation timestamp and ID. Exploration name and grouped Run
count are obtained with the collection query.

`GET /api/v1/explorations?eligible_for_engagement=true` returns definitions
with a completed Exploration Run containing a company with at least one
persisted Hypothesis. The bounded database `EXISTS` predicate is consistent
with Run creation validation, which also requires a completed source Run and
at least one selected Hypothesis owned by the selected company.

The same eligibility contract is available on
`GET /api/v1/explorations/{exploration_id}/runs?eligible_for_engagement=true`
and `GET /api/v1/explorations/{exploration_id}/runs/{run_id}/companies?eligible_for_engagement=true`.
Both return bounded page envelopes when filtered. Eligible Runs must be
COMPLETED and contain a company with a persisted Hypothesis; eligible companies
must belong to the specified Exploration and Run, whose status is COMPLETED,
and have at least one Hypothesis. SQL `EXISTS` predicates enforce the criteria.
Run items include source Research Run ID and source Campaign name; company
items include their selectable Hypothesis count. With or without the filter,
each collection returns the same `{items,total,limit,offset}` envelope. Both
are paginated in SQL; the Run collection is ordered newest first by timestamp
and ID. The default page size is 50 and the maximum is 100. Filtering is
applied before pagination.

The referenced Exploration must exist. A Campaign's `exploration_id` can
change only when it has no current Engagement Runs; deleting every Run makes
the change eligible again. Updating the parent to its existing value remains
permitted while Runs exist. Deletion is rejected while any current Run exists.
Invalid request data returns `422`, a missing Campaign or referenced
Exploration returns `404`, and run-protected update or deletion returns `409`.

The Campaign API does not add cascading deletes or alter the Phase 2 service
rules.

### Campaign and Run frontend behavior

The implemented frontend routes are `/engagements` for paginated Campaign
history, `/engagements/new` for creation, `/engagements/{engagement_id}` for
Campaign details/edit/delete and paginated Run history,
`/engagements/{engagement_id}/runs/new` for Run creation, and
`/engagements/{engagement_id}/runs/{run_id}` for persisted Run details.
Campaign creation selects from the server-paginated
`eligible_for_engagement=true` Exploration collection. It does not traverse
history or start a Run. Campaign editing changes only name and description;
the source Exploration remains read-only in the MVP frontend. Deletion requires
confirmation and remains subject to the Campaign's no-Runs restriction.

Run creation is a dependent selection flow: one eligible Exploration Run, one
eligible company in that Run, then one or more persisted Hypotheses for that
company. The user can inspect linked Facts and Evidence, including source URLs
and excerpts, before selecting Hypotheses. Changing the Run clears company and
Hypothesis selections; changing the company clears Hypothesis selections and
supporting content. Collection pagination does not clear the chosen source
record. Submission is explicit through **Generate Strategies** and posts
exactly one target with selected Hypothesis identifiers. The UI omits
`max_strategies`, preserving the configured backend default. The canonical
POST creates the Run and queues Strategy Generation; there is no create-only
or separate execute call in the frontend.

Run details load from the persisted nested detail endpoint and display the
Campaign, Exploration, source Run, target company, selected Hypotheses,
configuration, status, error and execution timestamps. Direct navigation,
refresh, and historical navigation do not depend on browser storage. Lists use
server-side pagination and persisted summary fields, with no per-Run fetch to
populate history.

Run details load a generated Strategy table and poll Run status while Strategy
Generation is active. A terminal Run transition refreshes the Strategy
collection and invalidates the owning Campaign's Run history. Strategy rows
show persisted status, value proposition preview, and
creation/update timestamps and link to
`/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}`. Strategy
details display persisted content, target roles, reasoning, Hypotheses, and
timestamps, with breadcrumbs to the Campaign and Run. Only `PROPOSED`
Strategies expose Approve and Discard; Discard and Delete require confirmation.
Approval does not create or execute Contact Discovery. Strategy and Run
deletion retain backend history and active-execution guards; HTTP 409 responses
are shown to the user. Successful deletion refreshes affected Campaign, Run,
and Strategy data and returns to the parent Run or Campaign.

### Engagement Run API

Run operations are nested under their Campaign:

| Method   | Path                                                | Success | Purpose                                  |
|----------|-----------------------------------------------------|--------:|------------------------------------------|
| `POST`   | `/api/v1/engagements/{engagement_id}/runs`          |   `201` | Create a Run and its target collection   |
| `GET`    | `/api/v1/engagements/{engagement_id}/runs`          |   `200` | Paginated Run history summaries          |
| `GET`    | `/api/v1/engagements/{engagement_id}/runs/{run_id}` |   `200` | Retrieve a Run owned by the Campaign     |
| `DELETE` | `/api/v1/engagements/{engagement_id}/runs/{run_id}` |   `204` | Delete a Run when lifecycle checks allow |

Create takes a required `targets` collection and optional `max_strategies`.
Each target contains an `exploration_company_id` and optional
`hypothesis_ids`; `exploration_id` is inherited through the Campaign and is
not client-supplied. The current MVP requires exactly one target in the
collection. The create response contains persisted Run fields and target
references. Get returns the Run configuration and lifecycle/error fields plus
the parent Campaign and Exploration references, selected source Exploration
Run summary, persisted Targets, company identifiers/names, and selected
Hypothesis identifiers/statements. List accepts `limit` (1–100, default 50)
and `offset` (default 0) and returns `{items,total,limit,offset}`. Each summary
includes Run identifier, status, source Exploration Run reference/status and
timestamps, persisted target company identifiers/names, selected Hypothesis
count, generated Strategy count, and Run timestamps/error information. Ordering
is newest first by `created_at DESC, id DESC`. Counts use independent grouped
aggregates to prevent inflation across one-to-many relationships; target and
Hypothesis records are loaded in bounded batches. An existing Campaign with no
Runs returns an empty page; a missing Campaign returns `404`.

Conceptually, one Engagement Run owns one or more Targets. Multi-target
execution is not implemented; the API and service currently accept exactly one
Target per Run. Run creation validates the Campaign, observation, and
hypothesis ownership in the application service, then transactionally persists
a `QUEUED` Run, its one Target, and its selected hypothesis associations. The
initial `started_at` and `completed_at` values are null. The same service
transaction registers the shared execution; the service commits before it
publishes through TaskIQ and returns the typed creation result. The HTTP route
maps definitive or ambiguous publish failures to the existing `503` contract.
Runs saved by the Phase 5A service operation still have no execution
registration or automatic dispatch.

If `max_strategies` is omitted, the service uses `ENGAGEMENT_MAX_STRATEGIES`
from Settings, which defaults to `5`. An explicitly supplied value takes
precedence. The resolved value is stored on the Run and must be an integer
from 1 through 10. API request/DTO validation errors return `422`; missing
Campaigns, Runs, or selected observations return `404`; hypotheses outside the
selected observation or Campaign Exploration return `422`; protected deletion
returns `409`.
Run lookup and deletion are scoped to the Campaign in the path, so a Run owned
by another Campaign is reported as not found.

Deletion is rejected with `409` when a background execution is active,
Contact Discovery history exists, or any Engagement Strategy exists under the
Run's Targets. Strategy status does not affect this restriction: `PROPOSED`,
`APPROVED`, and `DISCARDED` Strategies all prevent deletion. An empty Target
created with a Run does not prevent deletion. When allowed, the service
transactionally deletes the Run, its Targets, and Target-Hypothesis
associations. Strategies must be removed through their own lifecycle before
their parent Run is eligible for deletion. Terminal execution history remains
in the shared table after an allowed deletion. There is no separate execute,
retry, or cancellation endpoint.

### Engagement Strategy API

Strategy operations are nested under the owning Campaign and Run:

| Method   | Path                                                                                 | Success | Purpose                                                |
|----------|--------------------------------------------------------------------------------------|--------:|--------------------------------------------------------|
| `GET`    | `/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies`                       |   `200` | List Strategies across the Run's Targets               |
| `GET`    | `/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}`         |   `200` | Retrieve one Strategy                                  |
| `POST`   | `/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/approve` |   `200` | Approve a proposed Strategy                            |
| `POST`   | `/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/discard` |   `200` | Discard a proposed Strategy                            |
| `DELETE` | `/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}`         |   `204` | Explicitly delete a Strategy with no dependent history |

List returns an empty array when the Run has no Strategies. List and detail
responses contain Strategy ID, Target ID, status, name, value proposition,
outreach angle, target roles, optional reasoning, creation/update timestamps,
and associated Exploration Hypothesis IDs and statements. Strategies are
ordered by creation time and ID; associated Hypotheses are ordered by ID.
All operations validate Campaign → Run → Target → Strategy ownership. A
missing or incorrectly owned resource returns `404`.

Only `PROPOSED → APPROVED` and `PROPOSED → DISCARDED` are allowed. Repeating a
decision or attempting to change a finalized decision returns `409`. Each
operation changes only the requested Strategy. Approval does not automatically
start Contact Discovery or change Run status.

Strategies in any status may be explicitly deleted if no Contact Discovery Run
exists for the Strategy. Even a zero-contact Discovery Run is protected
business history and makes deletion return `409`. Contacts and Outreach Drafts
are descendants of a Discovery Run, so any such records are protected by the
same run-existence check and database foreign keys. When deletion is allowed,
the service transactionally removes Strategy-Hypothesis association rows and
the Strategy itself; it preserves Exploration Hypotheses and the parent Target
and Run. It never deletes dependent records or triggers Strategy generation.

## Engagement entities and relationship overview

The nine persisted entities are `engagement`, `engagement_run`,
`engagement_target`, `engagement_target_hypothesis`, `engagement_strategy`,
`engagement_strategy_hypothesis`, `engagement_contact_discovery_run`,
`engagement_contact`, and `engagement_outreach_draft`. Their column definitions,
types, defaults, keys, JSONB structures, database relationships, and index
status are documented in
the [Engagement schema section](../database-schema.md#engagement-entities-approved-schema-implemented).
That section is the canonical source for database table definitions; this
workflow specification does not duplicate them.

```text
exploration
    |
    | 1:N
    v
engagement 1:N engagement_run 1:N engagement_target ──> exploration_company
                                  | 1:N
                                  v
                           engagement_strategy
                             | 1:N      | N:M exploration_hypothesis
                             v
                  engagement_contact_discovery_run
                             | 1:N
                             v
                    engagement_contact 1:N engagement_outreach_draft

engagement_target N:M exploration_hypothesis
```

Database foreign keys establish persisted links to `exploration`,
`exploration_company`, and `exploration_hypothesis`. Application services
validate that selected hypotheses belong to the selected company observation
and that the observation belongs to the Engagement's parent Exploration. See
the schema section for composite association keys and database-level
relationship details. The application also validates `target_roles` against
the approved JSON structure and rules documented there.

## Lifecycle and behavior

### Engagement Campaign and Run

An Engagement Campaign belongs to exactly one Exploration Campaign and can
have multiple Engagement Runs. Its `name` and `description` remain editable.
Its `exploration_id` may change exactly when no Engagement Runs currently
exist. The service checks this under the campaign row lock. Deleting the
final Run permits reparenting again. An update to the current parent remains
permitted while Runs exist.

One Run conceptually owns one or more Targets, each tied to an Exploration
company observation. The current MVP accepts a `targets` collection but
enforces exactly one Target; multi-target execution is not implemented.
`max_strategies` must be an integer
from 1 through 10, inclusive. An explicit value takes precedence over the
`ENGAGEMENT_MAX_STRATEGIES` setting, which defaults to 5. The service
persists the effective value for each new Run. PostgreSQL's fallback stays
fixed at 5 when the application setting changes.
Strategy generation produces up to the Run's persisted `max_strategies` for
the selected Target. The run and target have independent execution statuses and timestamps.
Their execution statuses are `QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`, and
`CANCELLED`; the run also supports `PARTIALLY_COMPLETED`.

The shared worker claim moves the Run and Target from `QUEUED` to `RUNNING`.
A valid Strategy result, including zero Strategies, completes both. A
generation failure records `FAILED`, and worker cancellation records
`CANCELLED` while the worker still owns the execution. A definitive publish
rejection or abandonment before worker claim can fail both while leaving
their start times null. The single-Target workflow always reports full
completion on valid output. Terminal records do not reopen. See
[shared lifecycle](../workflow-execution.md#engagement-strategy-integration).

### Strategy generation and persistence

The generation service loads the selected Target, its persisted Run limit, the
Engagement Campaign and parent Exploration context, the associated company
profile, and only the Exploration Hypotheses selected for that Target. Linked
Facts and Evidence are included only to support those Hypotheses; they are not
independent Strategy-generation sources. It does not run Research or
Exploration again or perform web searches. At least one selected Hypothesis is
required for generation. A Run created without selected Hypotheses fails
when the worker attempts generation.

The configured `engagement_strategy_generation` LLM role receives this context
as structured input and returns Strategies using the persisted schema fields:
`name`, `value_proposition`, `outreach_angle`, optional `target_roles`, optional
`reasoning`, and one or more references to supporting selected Hypotheses for
each returned Strategy. The service
validates required content, target-role shape, output count, and every
Hypothesis reference before persisting any result. A smaller result, including
zero Strategies, is accepted without padding. The persisted `max_strategies`
value (1–10) is an upper bound for this one generation operation, not a quota.
Any existing Strategy blocks another generation or persistence attempt,
regardless of status. Strategies are never appended, replaced, or implicitly
deleted; there is no incremental top-up.

The Strategy prompt asks for recognizable roles suited to each outreach
objective. The lowest priority number identifies the strongest initial contact
for that Strategy. Complementary roles are included when they add distinct
value, and an empty list is valid when no role is defensible. Each reason
connects likely responsibilities to the proposed engagement. A suggested role
is a discovery target and may be an inference from the company evidence.

The existing transactional Strategy save operation persists every accepted
Strategy under the requested Target with initial status `PROPOSED` and creates
the referenced Strategy-Hypothesis association rows. The save operation checks
for existing Strategies under the Target while holding the existing Target row
lock, then validates Target ownership, selected-Hypothesis membership, and the
Run's maximum count in the same transaction. This prevents concurrent calls
from persisting more than one nonempty generation result. Worker calls also
lock and verify the live execution UUID in that transaction before locking
the Target. The LLM call runs outside the transaction. The shared terminal
transition records a zero-Strategy success through the completed execution.
Direct service calls remain available for development and do not update
execution lifecycle state.

### Strategy review and approval

Generated Strategies start as `PROPOSED`. The Strategy API approves or
discards one proposed Strategy at a time; all other Strategies retain their
current status. `APPROVED` and `DISCARDED` are terminal decision states for the
current MVP. Repeated or reverse transitions return `409`; there is no
reopening operation. Only `APPROVED` Strategies can start Contact Discovery.
Approval does not alter Engagement Run status and does not automatically start
Contact Discovery. Explicit Strategy deletion is a separate operation subject
to the downstream-history guard described above.

The frontend presents Contact Discovery history on Strategy Details for all
Strategy statuses. Only an APPROVED Strategy is offered Run creation, and a
created Run must be explicitly executed. Each search is a separate persisted
Run; reopening or refreshing its details never starts or retries discovery.
The details view polls persisted Run status while it is nonterminal, then
refreshes the final contact collection. It displays contacts and persisted
source URLs/descriptions without triggering additional searches. The API does
not currently provide source excerpts beyond those descriptions.

### Contact Discovery

Contact Discovery is a repeatable asynchronous operation for an approved
strategy. Use TaskIQ and established LangGraph patterns where appropriate.
Every invocation creates a new `engagement_contact_discovery_run` and its own
contacts; never overwrite earlier runs. A successful run may contain zero
contacts. The same person may appear in multiple runs, and contacts remain
owned by their individual discovery run. Each contact may carry multiple
evidence sources. `discovery_reason` explains relevance to the selected
strategy. Discovery does not modify Exploration facts or hypotheses.

#### Phase 6A discovery engine

`EngagementContactDiscoveryService.discover_contacts_for_strategy()` takes
an approved Strategy ID and an existing Discovery Run ID owned by that
Strategy. The engine uses the Target company and prioritized roles for
bounded public search. Associated Hypotheses, Facts, and supporting Evidence
provide relevance context for extraction. An empty role list produces an
eligibility error before searching. `target_roles` remains optional for
Strategy generation and approval, but Contact Discovery requires at least one
usable role with meaningful title text. Starting a Discovery Run for an approved Strategy with
no usable roles is rejected before a Discovery Run is persisted; no execution
or provider call is started, and the Strategy remains approved and unchanged.
The API error contract is HTTP 422 with code
`CONTACT_DISCOVERY_TARGET_ROLES_REQUIRED` and a user-facing explanation.
The structured response is:

```json
{
  "detail": {
    "code": "CONTACT_DISCOVERY_TARGET_ROLES_REQUIRED",
    "message": "Contact discovery is unavailable for this strategy because no target roles were specified. The strategy remains valid and can still be used for other purposes."
  }
}
```

One structured LLM call plans the search using the target company profile,
Strategy, prioritized Target Roles, and configured query budget. Each query
has a priority, references to the supplied roles, and a short reason.
Contact Discovery validates the entire plan before submitting any query and
searches in ascending priority order. An empty plan is a successful result.
Generation failures, timeouts, and invalid plans fail the execution.
Query reasons are available in opt-in diagnostic traces.

The configured web search provider supplies candidate URLs. The public fetch
tool retrieves those sources and the existing Contact Extraction operation
proposes contacts with a factual job title, a request-local reference to one
supplied Target Role, a concise discovery reason, and a short verbatim excerpt.
The model assesses semantic and commercial role relevance; exact equality
between the documented title and Target Role is not required. The application
resolves the reference and uses the supplied role priority. The model can
infer typical responsibilities from a documented title when the fit is clear
and must qualify that inference in the discovery reason. A missing or invalid
role reference or unusable reason rejects the individual finding. Extraction
interprets the complete supplied page text and fetched title for current
employment at the exact Target company. It considers former roles, later
departures, conflicting claims, and whether the page presents a person as staff
or as a third party. Unresolved current employment should yield no finding.
The application checks that the excerpt is verbatim after whitespace and
Unicode normalization and contains local anchors for the documented name
and title. It uses the fetched text's layout to prevent joining anchors from
separate records. For third-party sources it also requires the Target company
name in that local evidence. On the Target company's domain, the model can
use the page heading and surrounding staff context when a card omits the
company name. Domain provenance establishes the source's company context.
The model still interprets whether the person works there.
An optional business email on the company domain and an optional LinkedIn URL require
person-specific evidence. The fetched LinkedIn profile's own title can
identify its owner when the title and URL agree with the claimed profile.
Ambiguous optional details are omitted independently of the employment claim.
Saved Contacts are `PARTIALLY_VERIFIED` because the application checks the
source anchors and provenance. Employment attribution and freshness depend on
the supplied evidence and the model's interpretation. Employment and email
deliverability have no separate verification step.

The engine combines compatible profile, source, and email
observations. It checks each set of linked observations for conflicting names
and profiles before merging, and omits disputed contact details. A name
alone never joins separate records. Source URLs retain the eligible fetched
locator after redirects. A separate source key ignores recognized tracking
parameters and fragments while preserving paths, trailing slashes, and other
query details. Source descriptions identify the employment claim
without copying page excerpts into the database.

If at least two eligible contacts remain after deduplication, one structured
Contact Ranking operation orders the entire collection by commercial fit for
the Strategy. The response must contain each supplied contact reference exactly
once and give a concise reason for each position. On ranking failure, discovery
uses the existing deterministic order by Target Role priority, first-party
source preference, and stable tie breaks. Empty and single-contact collections
skip ranking. The contact limit applies to the resulting order. Ranking
reasons are available in opt-in diagnostics.

After applying the configured contact limit, discovery assigns contiguous
one-based ranks to the selected contacts and persists them with the batch. The
API exposes each persisted rank. Contact reads order by rank ascending, then
creation time and UUID, with unranked contacts last. Contact list retrieval is
not paginated; the run list and outreach draft list retain their own existing
pagination contracts.
See [configuration](../development-and-operations.md#configuration-and-migrations) for limits.

Query generation, search, fetching, extraction, and ranking run outside database
transactions. Validated results are written as one batch under a lock on the
Discovery Run. Worker
execution also locks the live shared execution UUID before the Discovery Run,
fencing a cancelled or stale worker. A Run with
existing Contacts rejects another batch, and a separate Discovery Run
preserves prior history. A valid empty result returns an empty list and
keeps the existing Run with no Contacts. Provider failures and malformed
extraction propagate as failures. Phase 6B schedules an existing Discovery Run
through the shared TaskIQ and LangGraph worker. Phase 6C exposes creation,
execution scheduling, run history/status, and persisted contacts through the
REST API described below. This successful zero-contact result applies only
to eligible Strategies with at least one usable role; it is distinct from the
validation error raised for Strategies without usable roles.

#### Phase 6C Contact Discovery API

Contact Discovery routes are nested under the owning Campaign, Engagement Run,
and Strategy. The five operations are:

| Method | Path suffix                                           | Success | Behavior                                  |
|--------|-------------------------------------------------------|--------:|-------------------------------------------|
| `POST` | `/contact-discovery-runs`                             |   `201` | Create a queued history record only       |
| `GET`  | `/contact-discovery-runs`                             |   `200` | Paginated newest-first history            |
| `GET`  | `/contact-discovery-runs/{discovery_run_id}`          |   `200` | Retrieve persisted lifecycle status       |
| `POST` | `/contact-discovery-runs/{discovery_run_id}/execute`  |   `202` | Schedule the existing run asynchronously  |
| `GET`  | `/contact-discovery-runs/{discovery_run_id}/contacts` |   `200` | List only persisted contacts for that run |

The full route prefix is
`/api/v1/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}`.
Run creation has no request body and never dispatches a task. Execution has no
request body; it returns the run lifecycle snapshot and `workflow_execution_id`
with a `Location` header pointing to the Run detail resource. The same-origin
frontend proxy forwards this header with backend-origin URLs rewritten to the
proxy path. The Run creation
and detail responses also expose nullable `workflow_execution_id`, read from
the persisted shared `workflow_execution` record. It is null before scheduling
and remains populated after scheduling, claim, and terminal completion. The
execute response keeps the same field required and non-null. An approved
Strategy's queued Run can be executed only while this persisted ID is null.
After ambiguous publication failure, the client refreshes detail before
enabling another attempt; backend duplicate execution validation remains
authoritative. Discovery history accepts `limit` (1–100, default 50)
and `offset` (default 0), returns `{items,total,limit,offset}`, and orders by
`created_at DESC, id DESC`. Each item includes its persisted contact count,
computed with a page-scoped grouped query. A new POST creates a distinct Run
and preserves prior history; the same Run cannot be scheduled twice.

Historical summary items intentionally omit `workflow_execution_id`; callers
use the detail response when they need persisted execution registration state.

Contact Discovery create and execute services own their database transactions.
Nested Campaign, Run, Strategy, and Discovery Run ownership checks occur within
the service transaction using the request-scoped session. Execute locks the
Discovery Run row to prevent duplicate scheduling, commits the queued shared
execution before TaskIQ publication, and records definitive queue rejection
through the existing failure transition.

All operations validate Campaign → Run → Strategy ownership, and run detail,
execution, and contact reads also validate the Discovery Run's Strategy. An
incorrect or missing nested resource returns `404`. A non-approved Strategy,
or a Run already scheduled or terminal, returns `409`. Missing or unusable
roles return `422` with the stable
`CONTACT_DISCOVERY_TARGET_ROLES_REQUIRED` detail code. Task publication errors
return `503`; ambiguous publication leaves the durable Run queued and is
reported as an unknown outcome. Run and contact response bodies expose only
persisted lifecycle, contact, and source attribution fields. They never infer
success from contact count or invoke providers while reading.

A completed Run with zero contacts is returned as `COMPLETED` with an empty
contact collection. If execution fails after its atomic contact batch commits,
the Run remains `FAILED` and the already persisted contacts remain retrievable.

#### Contact Discovery Run lifecycle timestamps

At creation and while queued, `started_at` and `completed_at` are NULL. Set
`started_at` only when the shared worker actually claims the execution; set
`completed_at` when that execution reaches a terminal state. A failure after
claim preserves `started_at` and records the terminal completion time. A
definitive failure before claim records `completed_at` while leaving
`started_at` NULL. A successful run with zero contacts is `COMPLETED`.

`workflow_execution` is authoritative for technical execution status and
timestamps. `engagement_contact_discovery_run.status`, `started_at`, and
`completed_at` are the business-facing snapshot of that lifecycle. Claim and
finalization update both records in the same transaction and use shared
execution timestamps as their source. They must
not substitute `created_at` or ordinary `updated_at`, independently create
execution times, or accept lifecycle updates through generic record editing.
The shared repository currently uses PostgreSQL transaction-time `now()` for
both rows in one transaction; Contact Discovery should preserve that atomic,
matching-timestamp behavior. Conditional ownership/status updates make a
repeated terminal notification a no-op rather than overwriting timestamps.

The Contact Discovery Run detail response joins the Run to its persisted
`engagement_contact_discovery` Workflow Execution and returns the registered
UUID when one exists. The read preserves Campaign → Run → Strategy → Discovery
Run ownership validation and does not infer registration from status or
timestamps. Clients poll only a RUNNING Run or a QUEUED Run with a registered
execution ID. An unscheduled QUEUED Run remains explicitly executable without
periodic reads. Terminal detail transitions refresh that Run's contacts and
Strategy-scoped Discovery history. An ambiguous execute response requires an
explicit persisted detail refresh before another user initiated attempt.

Strategy Generation execution uses workflow type `engagement_strategy`. The
Contact Discovery type `engagement_contact_discovery` has its own model mapping
and adapter. The application service
`EngagementContactService.schedule_discovery_run(run_id, strategy_id)` validates
ownership, approval and roles, commits the execution, then publishes the
identifier-only TaskIQ task. A definitive broker rejection marks both queued
records FAILED. An ambiguous publish outcome stays queued for delivery or stale
reconciliation.

The graph resolves the Strategy through the persisted Discovery Run and calls
the Phase 6A engine once. The engine owns search, extraction and the atomic
contact batch. Worker finalization alone records terminal status. If a batch
commits and the worker crashes before finalization, contacts remain and
reconciliation marks execution and Discovery Run FAILED. Providers are not
rerun. A deliberate repeat creates a new Discovery Run and preserves history.

The current worker path does not automatically retry executions or retain
attempt history. Redelivery can claim only a queued execution; a duplicate
delivery after claim or terminal completion is skipped. A deliberate later
Contact Discovery invocation creates a new business run and a new shared
execution. Queued cancellation is not supported by the existing shared
transition API; cancellation after worker claim may use the existing terminal
`CANCELLED` status. The Contact Discovery business vocabulary has no `PARTIAL`
state, so do not map shared `PARTIAL` to it or add a status. Any future need to
represent partial discovery outcomes must be resolved before implementation.

### Outreach Generation

Outreach Generation is a synchronous FastAPI request. It does not use TaskIQ,
LangGraph, a separate run table, or a `workflow_execution` record. A request
selects one or more contacts from a specific Contact Discovery Run, one message
type (`INITIAL` or `FOLLOW_UP`), and one channel (`EMAIL` or `LINKEDIN`). The
maximum batch size is 10 contacts and must be configurable through the existing
Python application configuration system.

Generate a separate personalized message for each contact. Independent LLM
calls may run concurrently under a bounded concurrency limit and reasonable
provider timeouts. Persist each successful draft automatically. One contact's
failure must not discard successful drafts for other contacts. The response
reports successful draft and contact identifiers, failed contact identifiers
with safe error information, and aggregate success/failure counts. Do not
create failed draft records.

The Phase 7A backend service is callable with a batch request containing a
Discovery Run ID, unique contact IDs, message type, and channel. It validates
the completed Run, approved Strategy, and contact ownership before any LLM
call. The default maximum is 10 contacts, default concurrency is 3, and each
provider call has a 60-second timeout; these limits are configurable. Context
comes only from persisted contact fields, the approved Strategy, and its
selected Exploration Hypotheses with linked Facts and Evidence. Contact source
descriptions are summaries, not verbatim excerpts. Hypotheses remain labeled
as uncertain, Facts as factual statements, and Evidence as supporting excerpts.
No searches or page fetches occur during generation.

Each contact gets an independent structured LLM result containing the message
subject and body, and each successful result is saved as a new draft row. Only
customer-facing message content is persisted; generation explanations are not
part of the Outreach Draft model. The Phase 7B API permits editing subject and
body while preserving message type, channel, and ownership. The generation role
uses dedicated provider/model settings, defaults to OpenAI `gpt-6.1-terra`, and
uses low reasoning effort for OpenAI only.
Anthropic uses the same role with its configured Anthropic model.

#### Phase 7B Outreach Draft API

The Phase 7B API is nested beneath the owning Campaign, Engagement Run,
Strategy, and Contact Discovery Run. It exposes:

| Method   | Path suffix                                                             | Success | Behavior                                                       |
|----------|-------------------------------------------------------------------------|--------:|----------------------------------------------------------------|
| `POST`   | `/contact-discovery-runs/{discovery_run_id}/outreach-drafts/generate`   |   `200` | Synchronously generate drafts for selected contacts            |
| `GET`    | `/contact-discovery-runs/{discovery_run_id}/outreach-drafts`            |   `200` | List persisted drafts, newest first, with `limit` and `offset` |
| `GET`    | `/contact-discovery-runs/{discovery_run_id}/outreach-drafts/{draft_id}` |   `200` | Retrieve one draft                                             |
| `PATCH`  | `/contact-discovery-runs/{discovery_run_id}/outreach-drafts/{draft_id}` |   `200` | Edit subject or body                                           |
| `DELETE` | `/contact-discovery-runs/{discovery_run_id}/outreach-drafts/{draft_id}` |   `204` | Delete only that draft                                         |

Generation reuses the synchronous Phase 7A service. The request supplies
`contact_ids`, `message_type` (`INITIAL` or `FOLLOW_UP`), and `channel`
(`EMAIL` or `LINKEDIN`). The response includes persisted draft records,
aggregate counts, and safe per-contact failures; a failed contact does not
discard successful drafts. Generation remains bounded by the existing batch
limit and provider controls. CRUD reads and edits never invoke an LLM.

FOLLOW_UP generation requires a persisted INITIAL draft for the same contact
record and exact channel. The latest-created matching INITIAL is selected
within the validated Contact Discovery Run; equal creation timestamps use the
draft UUID as a deterministic tie-break. Its current saved subject and body,
including edits, are supplied as untrusted continuity context. A missing
same-channel INITIAL produces a per-contact `missing_initial_draft` failure
without an LLM call, while other eligible contacts in the batch continue.
This draft context does not establish that a message was sent, delivered, read,
or answered. INITIAL generation does not perform this lookup. No conversation
history or parent-draft schema relationship is stored.

Draft listing returns `{items, total, limit, offset}` with stable newest-first
ordering. PATCH is partial: omitted fields remain unchanged, body cannot be
empty or null, and explicit null is accepted for a LinkedIn subject. Email
drafts require a nonempty subject; LinkedIn drafts must have no subject.
Subject and body are limited to 200 and 4,000 characters. Message type,
channel, contact, and run ownership are immutable.
These endpoints manage drafts only; they do not send email or LinkedIn
messages.

Example generation request:

```json
{
  "contact_ids": [
    "<contact-uuid>"
  ],
  "message_type": "INITIAL",
  "channel": "EMAIL"
}
```

The response includes `drafts` containing persisted draft fields and `failures`
containing the contact ID, safe error category, and safe message for each
failed contact, plus requested/successful/failed counts. Unknown nested
resources or drafts return `404`; ineligible generation returns `409`; invalid
requests or edits return `422`. Listing validates `limit` from 1 to 100 and
nonnegative `offset`. PATCH rejects immutable fields and follows ordinary
FastAPI request validation for malformed values.

On the Contact Discovery Run Details page, users can select individual
contacts, select all, or clear selection. Generation is available only when
the Contact Discovery Run is `COMPLETED` and its Strategy is `APPROVED`.
Channel and message type are explicit choices. Generation remains a synchronous
request and the frontend uses a 3,600-second API timeout. Supported settings
can require up to 50 minutes of provider work (10 contacts, concurrency 1,
300 seconds per contact), before sequential Draft persistence. The timeout
allows ten minutes for validation, persistence, and response transit; a
deployment proxy may impose a lower limit. The frontend does not duplicate the
configurable backend batch limit; backend
validation errors are shown while preserving selection. Successful and failed
contact counts and contact-specific failures are displayed. Failed contacts
can be explicitly selected for another request. A timeout or lost response
causes persisted Draft history to refresh and the user is asked to inspect
saved results before another generation. No automatic retries occur.

Draft history is paginated and newest first; multiple Drafts for a contact are
retained. Details use
`/engagements/{engagement_id}/runs/{run_id}/strategies/{strategy_id}/contact-discovery-runs/{discovery_run_id}/outreach-drafts/{draft_id}`.
The UI edits subject and body. Email subject and message body are required,
with the API's 200-character subject and 4,000-character body limits. LinkedIn
Drafts have no subject.
Subject (Email) and body can be copied without metadata. Deletion is confirmed
and removes only that Draft. These features do not provide a rich-text editor,
approval step, automatic sending, or delivery tracking.

## Ownership, validation, and deletion

Foreign keys protect persisted references. Service-level validation must also
check that the target observation belongs to the Engagement's parent
Exploration, selected hypotheses belong to that observation, strategy
hypotheses have provenance through that target, and selected outreach contacts
belong to the requested discovery run. Normal ownership and authorization
checks apply to reads, edits, generation, and deletion.

Deletion uses physical deletes and explicit service-level checks:

- An Engagement Campaign can be deleted only if it has no Engagement Runs.
- An Engagement Run can be deleted only if it has no active background
  execution, no Contact Discovery history, and no Strategies under any of its
  Targets, regardless of Strategy status. Strategies must be removed through
  the explicit Strategy deletion endpoint, and only when they have no
  dependent Contact Discovery history, before the Run becomes eligible for
  deletion. Empty Targets created with a Run do not prevent deletion; an
  allowed deletion removes the Run, its Targets, and Target-Hypothesis
  associations.
- Strategy deletion is explicit and allowed in any status only when no Contact
  Discovery Run exists. It removes Strategy-Hypothesis links and the Strategy,
  preserving Exploration Hypotheses, the Target, the Run, and unrelated
  Strategies.
- Campaign, Engagement Run, and Strategy deletion are supported user-facing
  operations with the guards described above. Contact Discovery Run and
  individual Contact deletion are not exposed by the current MVP API. Internal
  persistence cleanup and foreign-key cascade behavior do not create public
  deletion operations or erase history through ordinary workflow actions.
- An Outreach Draft may be deleted at any time, subject to ownership checks.

Reject protected deletion attempts with HTTP `409 Conflict`. Never silently
delete protected downstream results. Use database FKs and transactions to
protect integrity. Deleting a discovery run may make its parent Engagement Run
eligible for deletion; eligibility depends on records that currently exist,
not historical operations that have been deleted.

## Errors, partial success, and observability

Engagement Runs, targets, and Contact Discovery Runs retain execution status,
timestamps, and concise sanitized error information. A Contact Discovery Run
can complete successfully with no contacts. Outreach uses per-contact results:
successful drafts remain persisted when another contact fails, and failed
contacts receive safe response errors without draft rows. Do not log personal
contact details, generated message bodies, secrets, or complete prompts.

Every implementation phase must add relevant unit and integration tests,
deterministic LLM/search provider mocks, and structured lifecycle events with
workflow/run/contact identifiers where relevant. Reuse existing observability
infrastructure. Validate successful, empty, invalid, and failure scenarios;
do not claim exported telemetry unless the runtime configures it.

## MVP limits and exclusions

- One target company per Engagement Run, enforced by the application only.
- Strategy count is limited to 1–10 by application validation. The
  application default is configurable and starts at 5.
- JSONB target roles; no separate target-role entity.
- Repeatable, run-scoped discovery; no global contact registry or cross-run
  deduplication.
- Outreach is synchronous, limited to 10 contacts per configurable request,
  and creates editable drafts only.
- No message sending, delivery tracking, draft status, sequence ordering,
  outreach job/run table, or outreach workflow-execution record.
- No soft deletes or archive states; Strategy deletion is explicit and blocked
  by dependent Contact Discovery history.
- No modifications to Exploration facts/hypotheses and no fabricated or
  unsupported contacts/employment claims.

## Migration decision

The project has not had its first production release; existing databases and
backups contain development/test data only. Phase 1 added the nine Engagement
tables and required shared execution constraint updates by modifying
`alembic/versions/0001_initial_schema.py`. Phase 2 aligned the strategy defaults in the same baseline. These edits apply
when the initial revision runs on an empty database. Development/test
databases may be recreated. Backup restoration supports only current-schema
compatible archives and does not adapt historical database schemas; see the
backup and restore runbook in the root README.

## Implementation invariants and acceptance criteria

Future implementation is acceptable only when all of the following hold:

1. Exactly these nine Engagement tables implement the approved field contract;
   no unapproved entity, status, field, or workflow is added.
2. The DB does not enforce one target per run or the `max_strategies` range;
   the application enforces one target and `1 <= max_strategies <= 10`.
3. Exploration provenance is validated in services, and Engagement never
   mutates the source Exploration facts or hypotheses.
4. Run completion ends at strategy generation. Strategy finalization is one
   atomic selection operation, and only approved strategies can start
   repeatable background discovery.
5. Outreach is synchronous and per-contact, automatically persists successes,
   reports partial failures, and creates no failed draft record or job/run
   state.
6. Drafts have no status/order/send fields, can be edited/deleted, and cannot
   be sent or tracked for delivery.
7. Protected deletion is rejected with HTTP 409 and downstream records are
   retained; allowed physical deletion is controlled transactionally.
8. Tests and structured observability are added in every implementation phase,
   with sensitive contact/message/prompt data excluded from logs.
9. Documentation stays aligned with this specification and distinguishes
   database constraints from application-level checks.

## Open implementation questions

The approved contract does not define a detailed quality or novelty rubric for
generated Strategy content; Phase 4A enforces the persisted content shape and
Hypothesis provenance while grounding the prompt in stored Exploration
context. It also does not define exact criteria for assigning
`PARTIALLY_COMPLETED` versus `FAILED` to strategy generation, intra-discovery-run
duplicate handling, or whether strategy content can be edited after generation.
Resolve these before the corresponding implementation decisions are made; do
not infer them from Exploration.

## Implementation source map

Phase 2 domain contracts and operation DTOs are in
`src/virtual_company/domain/engagement/`. Persistence access is in
`src/virtual_company/repositories/engagement.py`,
`engagement_run.py`, `engagement_strategy.py`, and
`engagement_contact.py`. `src/virtual_company/services/engagement.py` and
`engagement_contact.py` coordinate transactions, ownership checks, approval,
and controlled deletion. `EngagementService.prepare_queued_run()` registers a
Strategy execution through the shared repository, and
`EngagementService.create_and_schedule_run()` publishes it after the transaction
commits. Campaign HTTP handling and public
request/response shapes are implemented in
`src/virtual_company/api/engagements.py` and `src/virtual_company/api/models.py`.
The Run API calls `EngagementService.create_and_schedule_run()`; the service
publishes through the shared TaskIQ task after commit. The graph lives in
`src/virtual_company/workflows/engagement/graph.py`.
