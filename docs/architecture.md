# Architecture

## Runtime components

The Next.js frontend uses App Router pages and a same-origin server proxy.
FastAPI exposes the application API. App and worker processes share the
backend package, use async SQLAlchemy repositories, and connect to the
same PostgreSQL database. TaskIQ transports work over Redis Streams.
LangGraph orchestrates workflow-specific stages in the worker.

```mermaid
flowchart LR
    Browser["Next.js browser UI"] --> Proxy["Next.js server proxy"]
    Proxy --> API["FastAPI app"]
    API --> AppSvc["Request services"]
    AppSvc --> Repo["Async SQLAlchemy repositories"]
    Repo --> DB[("PostgreSQL")]
    API -->|" Research and Exploration publication "| Publisher["TaskIQ publisher"]
    AppSvc -->|" Strategy and Discovery publication "| Publisher
    Publisher -->|" IDs after registration commit "| Redis[("Redis Streams")]
    Redis --> Worker["TaskIQ worker"]
    Worker --> Adapter["Dispatcher, adapters and lifecycle"]
    Adapter -->|" Claim, heartbeat and finalize "| Repo
    Adapter --> Graph["LangGraph"]
    Graph --> WorkerSvc["Workflow nodes and services"]
    WorkerSvc -->|" Guarded result writes "| Repo
    AppSvc -->|" Obligations and Outreach "| LLM["LLM roles and provider adapters"]
    WorkerSvc --> LLM
    WorkerSvc --> Search["Tavily or Exa search"]
    WorkerSvc --> Fetch["HTTPX page retrieval"]
    API -->|" Requests, publication and reconciliation "| Telemetry["Process logs, traces and metrics"]
    Worker -->|" Execution and graph activity "| Telemetry
    LLM -->|" Logical calls and available provider usage "| Telemetry
    Search --> Telemetry
    Fetch --> Telemetry
    Telemetry -.->|" Eligible observations when configured "| Langfuse["Langfuse"]
```

Redis carries the task message. PostgreSQL stores business data and durable
technical execution state. The Next.js server reads `BACKEND_API_URL` and
proxies browser calls through `/api/backend`. TanStack Query handles result
caches, polling and mutation invalidation. See [Frontend](frontend.md).

## Backend boundaries and API entry points

[Application wiring](../src/virtual_company/main.py) registers six routers
under `/api/v1` for Campaigns, Research Runs, Research Companies,
Explorations, Engagements and workflow availability. The separate
`/health` route reports API liveness. API modules own HTTP contracts and
error mapping. Dependency wiring provides sessions and services.
The availability service uses bounded existence queries for creation gates.

Business validation and orchestration live in `services/` and graph nodes
under `workflows/`, within [the backend package](../src/virtual_company).
`domain/` holds domain contracts independent of FastAPI. `repositories/`
owns SQLAlchemy queries and writes, and `db/` defines declarative models,
the base and session setup. Engagement services enforce nested ownership
and assemble typed projections. Repositories handle scoped queries,
ordering and eager loading. HTTP handlers serialize those projections and
set endpoint-specific response metadata, such as Contact Discovery's
polling `Location`. The inspected API wiring contains no route-level
authentication dependency. Infrastructure controls are unverified here.

## Background execution

| Technical workflow type        | Business Run          | Registration and publication                                                                                                                                     |
|--------------------------------|-----------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `research`                     | Research Run          | The service seals the Campaign and commits the Run and execution. The Campaign route publishes.                                                                  |
| `exploration`                  | Exploration Run       | A saved READY Run can be executed separately. The service commits the QUEUED transition and registration. The execute route publishes.                           |
| `engagement_strategy`          | Engagement Run        | The Engagement service validates and commits the Run, its one Target, selected Hypothesis links and registration, then publishes.                                |
| `engagement_contact_discovery` | Contact Discovery Run | Creation saves an unscheduled QUEUED business record. On explicit execute, the Contact service locks and validates it, commits the registration, then publishes. |

The shared dispatcher selects an adapter. Claim atomically changes an
eligible execution and business Run to RUNNING. Strategy claim also updates
the Target. The execution UUID fences heartbeat, guarded result writes and
terminal updates. Workers that cannot claim skip provider work. Guarded
writes hold the live execution lock through their write transaction.

Publication follows the database commit. Definitive rejection can trigger
guarded failure compensation while still queued. Ambiguous publication can
leave a durable execution eligible for delivery or reconciliation. Terminal
finalization writes the technical and business status together in a separate
transaction from graph result writes. Research can commit company
memberships, Evidence, qualification snapshots and counts during the graph.
Exploration commits Evidence, Facts and Hypotheses in separate stages.
Strategy Generation and Contact Discovery each commit a validated result
batch under execution and domain locks. Earlier result commits can survive
terminal failure.

Technical `started_at` marks worker claim. Research initializes business
start time at Run creation and Exploration at READY row creation. Claim
replaces both pre-claim start values. Engagement Run, Target and Discovery Run
start times are null before claim. Use technical timestamps for worker
duration.

Running-worker cancellation is adapter-specific. Research reports FAILED
on cancellation while owned. The other three workers can record CANCELLED
while owned. The API has no public cancel action. App-side reconciliation,
when enabled, fails eligible stale queued or running executions and
updates applicable nonterminal business state. Redis redelivery can
deliver a message again. Only a still-QUEUED execution can be claimed.
Recovery has no durable graph resume or automatic republish.

See the [shared workflow lifecycle](workflow-execution.md#shared-workflow-lifecycle)
and [transaction and persistence boundaries](workflow-execution.md#transaction-and-persistence-boundaries).

## Request-scoped provider operations

**Exploration obligation generation** happens in definition create or update.
Create closes the eligibility read transaction before generation and then saves
the definition and obligations. An update that regenerates obligations calls
the provider while holding the definition lock in the update transaction.
See [Exploration definitions](workflows/exploration.md#purpose-and-definition).

**Outreach draft generation** handles one format and message type per HTTP
batch. It validates nested Campaign, Engagement Run, Strategy, Discovery
Run and Contact ownership up front. The approved Strategy and completed
Discovery Run gate generation. Context preparation reads the current
saved INITIAL for each exact Contact and channel when generating
FOLLOW_UP. The newest creation time wins, with descending draft ID for
ties. Both types use the shared Outreach prompt. Each eligible Contact
has one logical generation call under a concurrency limit, outside write
transactions. Successful drafts commit individually. A valid response can
contain both drafts and per-Contact failures, or only failures.

Outreach uses no TaskIQ task or technical execution row. The saved draft
belongs to the Contact. INITIAL lookup supplies context without a persisted
parent-draft relationship. People inspect, edit and copy drafts for external
use. Sending, delivery/read tracking, reply processing and conversation
synchronization are outside this architecture. See
[Initial Outreach](workflows/engagement-specification.md#initial-outreach-generation)
and [contextual Follow-up](workflows/engagement-specification.md#contextual-follow-up-generation).

## Research, Exploration and Engagement data flow

```mermaid
flowchart TD
  Campaign["Research Campaign"] -->|"Owns"| ResearchRun["Research Run"]
  Campaign -->|"Owns"| Membership["Campaign Target"]
  Membership -->|"References"| Company["Research Company"]
  ResearchRun -->|"Owns per-company result"| Qualification["Qualification snapshot"]
  Qualification -->|"References"| Company
  Company -->|"Owns"| ResearchEvidence["Research Evidence"]
  ResearchRun -->|"Optional Run attribution"| ResearchEvidence
  ResearchEvidence -.->|"Supports decision"| Qualification
  ResearchRun -->|"Source Run for"| ExplorationRun["Exploration Run"]
  Exploration["Exploration definition"] -->|"Owns"| ExplorationRun
  Exploration -->|"Owns"| Obligation["Research Obligation"]
  ExplorationRun -->|"Owns"| Selected["Exploration company observation"]
  Selected -->|"References"| Company
  Qualification -.->|"Selection membership checked by service"| Selected
  Selected -->|"Owns"| Evidence["Exploration Evidence"]
  Obligation -->|"Motivates"| Evidence
  Selected -->|"Owns"| Fact["Fact"]
  Selected -->|"Owns"| Hypothesis["Hypothesis"]
  Evidence -->|"Supports through association"| Fact
  Fact -->|"Supports through association"| Hypothesis
  Exploration -->|"Owns"| Engagement["Engagement Campaign"]
  Engagement -->|"Owns"| EngagementRun["Engagement Run"]
  EngagementRun -->|"Owns in MVP"| Target["One Engagement Target"]
  Selected -->|"Referenced by"| Target
  Hypothesis -->|"Selected through association"| Target
  Target -->|"Owns"| Strategy["Strategy"]
  Hypothesis -->|"Supports through association"| Strategy
  Strategy -->|"Owns"| Discovery["Contact Discovery Run"]
  Review["Individual human Strategy approval"] -.->|"Approval and usable roles gate creation and execute"| Discovery
  Discovery -->|"Owns"| Contact["Contact"]
  Contact -->|"Owns"| Draft["Outreach Draft"]
  Selection["Human contact selection"] -.->|"Completed Discovery and approved Strategy gate generation"| Draft
```

Solid lines show persisted ownership, references and supporting-record
associations. Dotted lines show application-level support or eligibility
checks. Exploration validates that the selected company and obligation
share the intended definition. Engagement checks that selected Hypotheses
belong to the exact company observation. A separate technical execution
record uses the workflow type and business Run ID, with no conventional
polymorphic foreign key. See the [database schema](database-schema.md)
for precise relationships, constraints and indexes.

## AI architecture

Services call the provider-independent structured generation interface and
resolve operation-specific roles through the registry and Settings. Prompt
identities identify operations for telemetry. Schema parsing and
deterministic checks constrain output shape, allowed references, local
excerpt grounding and record ownership. The model interprets subject
attribution, relevance, semantic facts and commercial fit. Research then
evaluates qualification criteria deterministically. Evidence presence
alone may leave a criterion unresolved.

Research company ranking selects a bounded shortlist. Research and
Exploration source ranking require the candidate permutation and fall back
to eligible input order on documented failures. Contact ranking requires
a full permutation and can use deterministic ordering before persistence.
Each operation builds bounded context from its inputs and relevant
supporting records. Retrieved text and saved drafts are treated as data.
See [LLM configuration](ai-and-integrations.md#llm-configuration-matrix),
[prompt identities](ai-and-integrations.md#prompt-inventory-and-versioning),
[ranking and fallback](ai-and-integrations.md#ranking-and-fallback), and
[search and page retrieval](ai-and-integrations.md#search-and-page-retrieval).

## Observability architecture

The API emits request, publication, reconciliation and request-scoped
operation events. The worker emits claim, lifecycle and graph events.
Provider activity is recorded where it runs. Business Run and technical
execution IDs correlate worker activity. Provider metadata can also
include logical call, prompt identity/version and available usage. A logical
LLM call can contain several provider request attempts. Diagnostics include
ranking fallback, retrieval funnels and metadata-only INITIAL-to-FOLLOW_UP
correlation. Both app and worker logs feed Research reports.

OpenTelemetry instruments both processes. The application configures no
general collector exporter or metric reader. Langfuse export depends on
OTel initialization, separate enablement and configuration, successful
export and retention. Local log retention is separate. See
[AI usage and cost accounting](ai-and-integrations.md#ai-usage-and-cost-accounting)
and [telemetry collection](development-and-operations.md#observability-and-telemetry-collection)
for capture boundaries and operating procedures.
