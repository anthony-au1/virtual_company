# Development and Operations

This guide maps safe development and operations. The root `README.md` remains
the command-level quickstart and full backup/restore runbook; link there rather
than keeping two competing copies of long command sequences.

## Prerequisites and local startup

The repository targets Python 3.12 with `uv`, Node.js 20.9 or newer with
Corepack/pnpm, and Docker Compose for the complete stack. Use root README for
environment setup and startup commands. Native frontend development can use
the Docker backend while Next runs locally; `BACKEND_API_URL` is server-only.
Do not print or commit backend `.env` or local frontend environment-file values.

## Compose services and persistence

`docker-compose.yml` defines frontend, FastAPI app, worker, Redis, and
PostgreSQL services. PostgreSQL uses a Compose volume; Redis carries worker
messages. A database restore does not restore Redis pending messages. Inspect
the resolved local Compose config and environment examples before operational
changes; this guide does not authorize modifying a running environment.

## Configuration and migrations

- Backend settings: `src/virtual_company/config.py`, `.env.example`.
- The developer manages the actual `.env` file manually. Docker Compose
  passes its values to the app and worker environment. For native runs, load
  the same values with `uv run --env-file .env` before the application command.
- Frontend environment validation: `frontend/src/lib/schemas/environment.ts`,
  `frontend/.env.example`.
- Compose: `docker-compose.yml`.
- Schema source: `src/virtual_company/db/models.py` and `alembic/versions/`.
- Alembic setup: `alembic.ini`, `alembic/env.py`.

Important backend environment-variable families (names only; defaults and
constraints are defined in `config.py` and `.env.example`):

- Database and queue: `DATABASE_URL`, `TASKIQ_REDIS_URL`, `TASKIQ_STREAM_NAME`,
  `TASKIQ_CONSUMER_GROUP`, `TASKIQ_WORKER_CONCURRENCY`,
  `TASKIQ_HEARTBEAT_INTERVAL_SECONDS`, `TASKIQ_RUNNING_STALE_AFTER_SECONDS`,
  `TASKIQ_QUEUED_STALE_AFTER_SECONDS`, `TASKIQ_RECONCILIATION_ENABLED`.
  The default heartbeat and reconciliation intervals are 30 seconds; the
  default running stale threshold is 300 seconds. Environment overrides remain
  supported.
- Provider selection and credentials: `LLM_PROVIDER`, role-specific
  `LLM_*_PROVIDER`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `WEB_SEARCH_PROVIDER`,
  `TAVILY_API_KEY`, `EXA_API_KEY`.
- Models and call limits: `OPENAI_*_MODEL`, `ANTHROPIC_*_MODEL`, token/retry
  settings, `WEB_SEARCH_*`, `WEB_FETCH_*`, and Exploration extraction limits.
  Set `EXPLORATION_MAX_SELECTED_SOURCES_PER_OBLIGATION` to tune the successful
  source target for each company and obligation. It defaults to 15.
- Observability: `LOG_LEVEL`, `LOG_FORMAT`, `OTEL_ENABLED`, `OTEL_SERVICE_NAME`,
  and `LANGFUSE_*`.
- Engagement: `ENGAGEMENT_MAX_STRATEGIES` accepts integers from 1 to 10 and
  defaults to 5. It supplies omitted counts on new Runs. PostgreSQL uses a
  fixed fallback of 5. Strategy generation uses the dedicated
  `LLM_ENGAGEMENT_STRATEGY_GENERATION_PROVIDER`,
  `OPENAI_ENGAGEMENT_STRATEGY_GENERATION_MODEL` (default `gpt-6.1-terra`),
  and `OPENAI_ENGAGEMENT_STRATEGY_GENERATION_REASONING_EFFORT` (default
  `medium` for OpenAI), plus
  `ANTHROPIC_ENGAGEMENT_STRATEGY_GENERATION_MODEL`; provider selection
  falls back to `LLM_PROVIDER`.
- Contact Discovery reuses `WEB_SEARCH_PROVIDER` (Exa or Tavily) and existing
  fetch settings. The `engagement_contact_query_generation` role uses
  `LLM_CONTACT_DISCOVERY_QUERY_GENERATION_PROVIDER` or inherits `LLM_PROVIDER`.
  `OPENAI_CONTACT_DISCOVERY_QUERY_GENERATION_MODEL` defaults to `gpt-6-luna`,
  `OPENAI_CONTACT_DISCOVERY_QUERY_GENERATION_REASONING_EFFORT` to `low`, and
  `ANTHROPIC_CONTACT_DISCOVERY_QUERY_GENERATION_MODEL` to `claude-sonnet-5`.
  This operation has a 30-second timeout and uses the existing provider
  retry policy. The app and worker receive these settings through Compose's
  shared `.env` file. LLM extraction uses the dedicated
  `ENGAGEMENT_CONTACT_DISCOVERY` role. Provider selection uses
  `LLM_ENGAGEMENT_CONTACT_DISCOVERY_PROVIDER`, then falls back to
  `LLM_EXTRACTION_PROVIDER`, then `LLM_PROVIDER`. The dedicated model settings
  are `OPENAI_ENGAGEMENT_CONTACT_DISCOVERY_MODEL` (default `gpt-6-luna`) and
  `ANTHROPIC_ENGAGEMENT_CONTACT_DISCOVERY_MODEL` (default `claude-sonnet-5`).
  OpenAI Contact Extraction reasoning effort is independently
  configurable with `OPENAI_ENGAGEMENT_CONTACT_DISCOVERY_REASONING_EFFORT` and
  defaults to `medium`. Contact Extraction semantically selects a supplied Target
  Role; deterministic checks continue to verify actual titles, source excerpts,
  current company affiliation, and optional contact details. Per Run,
  `CONTACT_DISCOVERY_MAX_QUERIES` defaults to 5 (range 1–6),
  `CONTACT_DISCOVERY_RESULTS_PER_QUERY` to 10 (1–10),
  `CONTACT_DISCOVERY_MAX_CANDIDATES` to 20 (1–60), and
  `CONTACT_DISCOVERY_MAX_CONTACTS` to 10 (1–30). The existing global per-query
  and total search caps also apply. Within the page cap, Discovery takes the
  next distinct eligible result from each prioritized query before widening
  to its next result. The candidate limit caps fetch attempts per run, subject
  to the global total search cap. Each distinct eligible final source can
  trigger one extraction call, with at most the lower of the candidate limit
  and 10 rows requested per page. Rejected and duplicate rows do not use
  another page's allowance. The contact limit applies after grounding,
  deduplication, and Contact Ranking or deterministic fallback. Each extraction
  receives at most 15,000 source characters.
  The engine uses a 30-second search timeout and a 60-second extraction
  timeout per call.
- Contact Ranking uses `LLM_CONTACT_DISCOVERY_RANKING_PROVIDER` or inherits
  `LLM_PROVIDER`. `OPENAI_CONTACT_DISCOVERY_RANKING_MODEL` defaults to
  `gpt-6-luna`, `OPENAI_CONTACT_DISCOVERY_RANKING_REASONING_EFFORT` to `low`,
  and `ANTHROPIC_CONTACT_DISCOVERY_RANKING_MODEL` to `claude-sonnet-5`.
  The operation has a 60-second deadline that includes provider retries.
- Outreach Generation uses the dedicated `ENGAGEMENT_OUTREACH_GENERATION` LLM
  role. Provider selection uses `LLM_ENGAGEMENT_OUTREACH_GENERATION_PROVIDER`
  and falls back to `LLM_PROVIDER`. OpenAI model selection uses
  `OPENAI_ENGAGEMENT_OUTREACH_GENERATION_MODEL` (default `gpt-6.1-terra`);
  Anthropic uses `ANTHROPIC_ENGAGEMENT_OUTREACH_GENERATION_MODEL` (default
  `claude-sonnet-5`). OpenAI calls use low reasoning effort; Anthropic calls do
  not receive OpenAI reasoning settings. Batch maximum defaults to 10
  (`ENGAGEMENT_OUTREACH_GENERATION_MAX_CONTACTS`, range 1–10), concurrency to 3
  (`ENGAGEMENT_OUTREACH_GENERATION_CONCURRENCY`, range 1–10), and per-contact
  timeout to 60 seconds (`ENGAGEMENT_OUTREACH_GENERATION_TIMEOUT_SECONDS`, up
  to 300). Calls are instrumented with input/output capture disabled.
- Contact Discovery execution uses the shared TaskIQ worker, heartbeat, and
  stale-execution reconciliation settings. It has no automatic workflow retry
  or graph resume. A batch committed before worker loss remains persisted;
  reconciliation marks that run failed, and a deliberate repeat uses a new
  Discovery Run.
- Contact Discovery API creation and execution are separate operations. Run
  status is read from the persisted Discovery Run; clients poll its nested
  detail endpoint after receiving HTTP `202` from execution scheduling. API
  reads do not call search, fetch, or LLM providers.
- Frontend backend origin: `BACKEND_API_URL` (server-side only).

Do not copy values from environment files into docs. The frontend package name
still contains the historical `virtual-consultancy-frontend` identifier; the
canonical product-facing name is Virtual Company.

Use the Makefile migration target or the root instructions. For schema changes,
the repository convention requires an Alembic migration; do not treat editing
models alone as a complete schema change. The database guide describes source
schema and does not certify a deployed database's revision.

The current source migration history contains only the initial schema revision,
which creates the complete current schema including both standard timestamps
on every application table. `make migrate` initializes a fresh configured local
Compose database by applying `alembic upgrade head`. Backup restoration is a
separate operation: PostgreSQL restores the archive as-is without running
migrations or adapting schemas. Only backups made from a schema compatible with
the current application are supported; historical incompatible backups are
intentionally unsupported. See the [backup and restore runbook](../README.md#virtual-company-database-backup--restore)
for prerequisites, safeguards and commands.

## Tests, coverage, lint, and builds

Root Makefile commands include `make test`, `make lint`, `make check`, and
`make build`; frontend targets include `make frontend-test`,
`make frontend-lint`, `make frontend-build`, and Playwright E2E targets. The
direct backend test command in root `AGENTS.md` is `uv run pytest`; `make
backend-test` runs it. `make test-coverage` runs the complete backend suite with
statement and branch coverage, requires at least 85% combined coverage, and uses
a fresh PostgreSQL 16 container for database integration tests. The disposable
container has no persistent volume and is removed after the command; the
development Compose database is not used. A missing or unavailable test database
fails the command rather than silently omitting the PostgreSQL tests.

`make up` continues to start the application without running tests. Use
`make up-checked` when startup must be gated on the backend test and coverage
check; it invokes the existing `make up` target only after `make test-coverage`
passes. `make down` keeps its existing behavior of stopping the Compose stack.
See the root [README](../README.md#checks-and-builds) for command examples and
the full command summary.

Inspect `Makefile`, `pyproject.toml`, `frontend/package.json`, and fixtures to
determine what a target invokes and whether it needs services. Test trees are
`tests/` and `frontend/src/**/*.test.*`; E2E tests are in `frontend/tests/e2e/`.

Do not run suites that can mutate a developer/production database or invoke
live providers without inspecting fixtures/environment and obtaining the
necessary explicit authorization. Documentation-only work normally needs link
and reference checks, not application tests.

## Workers and diagnostics

The app lifespan and worker are separate processes. README documents
`make taskiq-probe` and worker lifecycle operations. The probe checks queue
infrastructure without invoking Research/Exploration provider workflows.
Research log/telemetry/cost commands parse local retained application logs;
provider cost is unavailable if usage data was not recorded. See
[Workflow execution](workflow-execution.md) for stale-run semantics.

## Backup, restore, and recovery

Root README contains the authoritative backup, disposable restore, verification,
and disaster-recovery procedures, including their fail-closed safety behavior
and data limitations. The scripts are in `scripts/`. These operations may
create databases or alter local services; do not execute them during routine
documentation validation. Backups contain application data and should not be
committed.

