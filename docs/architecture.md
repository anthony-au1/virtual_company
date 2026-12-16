# Architecture

## Runtime components

The application has a browser frontend, FastAPI backend, PostgreSQL database,
Redis Streams broker, TaskIQ worker, and external model/search/fetch
integrations. The backend's service/repository split and asynchronous SQLAlchemy
access are described by root `AGENTS.md` and reflected in the main feature code.

```mermaid
flowchart LR
  Browser[Next.js browser UI] --> Proxy[Same-origin backend proxy]
  Proxy --> API[FastAPI app]
  API --> Services[Application services]
  Services --> Repos[SQLAlchemy repositories]
  Repos --> DB[(PostgreSQL)]
  API --> Dispatch[TaskIQ dispatcher]
  Dispatch --> Redis[(Redis Streams)]
  Redis --> Worker[TaskIQ worker]
  Worker --> Adapter[Workflow adapter]
  Adapter --> Graph[LangGraph workflow]
  Graph --> Services
  Graph --> LLM[LLM provider registry]
  Graph --> Search[Web search adapters]
  Graph --> Fetch[HTTP page fetching]
  Worker --> DB
```

Redis transports task messages; PostgreSQL stores business data and the
authoritative workflow execution ownership/status row. Do not treat queue
delivery as durable workflow state. See [Workflow execution](workflow-execution.md).

## Backend boundaries

- `src/virtual_company/main.py` creates the FastAPI application, registers
  routers, and controls lifespan startup/shutdown.
- `src/virtual_company/api/` defines HTTP routes, request/response schemas, and
  dependency wiring. `dependencies.py` supplies sessions and service/provider
  dependencies. `workflows.py` exposes compact cross-workflow availability
  through `WorkflowAvailabilityService`; its repository evaluates bounded
  `EXISTS` predicates rather than loading workflow history.
- `src/virtual_company/services/` coordinates business operations and
  validation; workflow-specific orchestration is in `workflows/`.
- `src/virtual_company/repositories/` contains SQLAlchemy persistence access.
- `src/virtual_company/db/` defines declarative models and session/base setup.
- `src/virtual_company/domain/` holds domain vocabulary/status concepts and
  should not depend on FastAPI per root instructions.
- `src/virtual_company/workflows/` contains LangGraph state, nodes, and graph
  construction. Nodes call services/integration abstractions and persist
  through repositories/services.

The intended request path is API → service → repository → database. The worker
path is TaskIQ task → workflow adapter → configured LangGraph workflow → nodes
and services → repositories/database.

Engagement Phase 4A adds a callable Strategy generation service at
`src/virtual_company/services/engagement_strategy_generation.py`. It reads
persisted Target and Exploration context, calls the configured structured LLM
provider, validates output, and delegates atomic persistence to the existing
Engagement service. The Engagement service owns Run validation and persistence,
registers the execution in that transaction, commits, then publishes the
identifier-only task. It classifies definitive and ambiguous publication
failures and compensates a definitively rejected queued execution. The
Engagement adapter invokes the generation service through a two-node LangGraph
under the shared worker lifecycle.
See [Engagement Strategy integration](workflow-execution.md#engagement-strategy-integration).
Contact Discovery uses the same worker lifecycle to invoke the existing Phase
6A engine through a small LangGraph, with no duplicate provider or persistence
path. See [Contact Discovery execution](workflow-execution.md#engagement-contact-discovery-integration).

Engagement HTTP handlers convert request DTOs, invoke application services,
map application errors to HTTP responses, and convert typed service results
to public response models. The handlers do not commit request sessions,
publish tasks, validate the nested Campaign → Run → Strategy → Contact
Discovery Run hierarchy, or assemble Run history/detail projections.
`EngagementService` returns typed Campaign, Run history, and Run detail
projections; its repositories own page queries, aggregate SQL, and eager
loading scoped to those projection needs. Missing persisted source or target
relationships raise an application integrity error rather than generating
placeholder provenance. The small Strategy response mapper serializes an
already loaded Strategy and its eagerly loaded, deterministically ordered
Hypothesis associations.

`EngagementContactService` performs scoped nested ownership checks, owns
Outreach Draft update/delete transactions, and coordinates Contact Discovery
execution registration, post-commit publication, compensation and its typed
execution result. The HTTP route only sets the polling `Location` header and
converts that result to the response model.
`EngagementOutreachGenerationService`
validates the complete batch and prepares prompt context in a short transaction,
calls providers outside transactions, persists each successful Draft in its
own transaction, and returns ordered typed Draft and failure results. The
router maps that result into the HTTP response; it does not reload Drafts or
assemble counts and partial-failure collections.

## Application and API entry points

`src/virtual_company/main.py` includes route modules from `src/virtual_company/api/`:
`campaigns.py`, `engagements.py`, `explorations.py`, `research_companies.py`, and
`research_runs.py`, plus health handling. API paths are versioned under
`/api/v1`; inspect route decorators and API schemas for exact request/response
contracts. No authentication/authorization dependency was identified in these
route modules or app wiring; this observation does not cover infrastructure
controls outside the repository.

## Background execution

`src/virtual_company/task_queue/` implements broker setup, dispatch, task entry,
workflow adapters, heartbeats, terminal transitions, and stale-run
reconciliation. `src/virtual_company/repositories/workflow_execution.py`
coordinates the shared `workflow_execution` row with the corresponding
Research, Exploration, or Engagement Run. The worker invokes the registered LangGraph
graph. Exact claim, duplicate-delivery, and recovery behavior is documented in
[Workflow execution](workflow-execution.md).

## Research to Exploration data flow

```mermaid
flowchart TD
  Campaign --> ResearchRun
  ResearchRun --> Company[ResearchCompany records]
  ResearchRun --> Qualification[Qualification snapshot per company]
  Qualification -. eligibility checked by application .-> Selected[ExplorationCompany snapshot]
  Exploration --> Obligation[ExplorationObligation]
  Selected --> Evidence[ExplorationEvidence]
  Obligation -. application-validated association .-> Evidence
  Evidence --> Fact[ExplorationFact]
  Fact -. association table .-> Evidence
  Fact --> Hypothesis[ExplorationHypothesis]
```

Solid arrows describe persisted ownership/association or derivation, while
dotted arrows include application-level validation/eligibility. In particular,
ResearchRun-to-qualification membership is represented by rows with foreign
keys; selection eligibility is checked in application code. Exploration
Evidence points to an ExplorationCompany and an ExplorationObligation, but the
database does not encode the shared-Exploration check as a composite foreign
key. Fact↔Evidence and Hypothesis↔Fact are many-to-many association tables.
See [Database schema](database-schema.md).

## Frontend/backend communication

The frontend is under `frontend/`, with App Router pages in
`frontend/src/app/`, feature-owned APIs/components under
`frontend/src/features/`, and shared transport in `frontend/src/lib/api/`.
Browser calls use a same-origin `/api/backend` proxy; server-only
`BACKEND_API_URL` points to the backend. TanStack Query handles fetch/cache,
status polling, and invalidation. Details are in [Frontend](frontend.md).

## External boundaries and deployment

Provider interfaces and implementations are under `src/virtual_company/llm/`
and `tools/`. Search providers include Exa and Tavily; page retrieval uses an
HTTPX-backed fetcher with configured limits and URL/network validation. The
Compose stack is defined in `docker-compose.yml`; see
[AI and integrations](ai-and-integrations.md) and
[Development and operations](development-and-operations.md).
