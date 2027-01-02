# Development and Operations

This guide covers the repository's local development stack and operating
procedures for the human-supervised MVP. The container build and operational
tools support development and evaluation. Production readiness and
commercial or autonomous operation remain separate from functional acceptance.

## Development setup

### Prerequisites and local startup

Use Docker with Compose for the full stack. The backend image uses Python
3.12 and the manifest supports Python 3.12 or later. Use `uv` for native
backend dependencies. The frontend requires Node.js 20.9 or later and
Corepack with the `pnpm@10.34.6` pin in `frontend/package.json`. The
frontend image uses Node 24 and standalone Next.js output. Compose supplies
PostgreSQL 16 and Redis 8.10.2 with Redis Streams. The Make wrappers expect
Make, and the host backup wrappers use Bash and Python 3.

From the repository root, on first setup:

```sh
test -e .env || cp .env.example .env
make start
```

Before starting provider-backed workflows, configure the selected LLM
and search provider credentials in the local `.env`. OpenAI and Tavily
are selected by default. To use an alternative, set the provider selector
and supply its corresponding key. See the
[LLM configuration matrix](ai-and-integrations.md#llm-configuration-matrix)
and [Search and fetch settings](#search-and-fetch-settings).
If your local environment was seeded from an older template, move any
intended Research fetch values to the two active successful-fetch variable
names listed below. Preserve existing local settings when updating the file.

`make start` aliases `make up`. It starts PostgreSQL, waits for readiness,
applies Alembic and builds and starts app, worker, Redis and frontend.
`make backend-up` starts the backend stack through the same migration
prerequisite, without the frontend. On the host the frontend is available
at `http://localhost:3000` and FastAPI at `http://localhost:8000`.

To develop the frontend with native hot reload and the backend in Compose:

```sh
test -e frontend/.env.local || cp frontend/.env.example frontend/.env.local
make backend-up
make frontend-install
make frontend-dev
```

These frontend targets run Corepack/pnpm from `frontend/`. `BACKEND_API_URL`
is server-only. The native example uses the host API address. Compose
sets it to the internal `http://app:8000` origin. Browser calls use the
same-origin backend proxy. Consult [Frontend](frontend.md) for its routes
and clients.

For native backend development, `uv sync --frozen` installs from the lock
file including the development dependency group. To launch Uvicorn natively
against already configured and initialized PostgreSQL and a reachable Redis
broker, use `uv run --env-file .env uvicorn virtual_company.main:app`.
Start a worker connected to that same database and broker for queued
work. The default Compose Redis service is internal, so the native app
needs a reachable Redis endpoint rather than the Compose-only hostname.

### Compose services and persistence

The backend API and worker are separate processes. PostgreSQL and Redis
have separate named volumes. Redis persists its data with AOF and handles
queue delivery. PostgreSQL stores business results and durable execution
ownership. The frontend depends on the API. App and worker have database
and Redis health dependencies. `make down` removes the service containers
and preserves both named volumes. **`make down-reset` deletes both local
data volumes**, including application data and Redis queue state. Reserve
it for an intentional reset. Host-side database backups live elsewhere.

`make build` builds the app, worker and frontend images. `make logs`
follows app and frontend output. Use `docker compose logs -f app worker`
to follow API and worker telemetry together. See
[Workers and diagnostics](#workers-and-diagnostics) for health and queue
inspection.

## Configuration and migrations

Backend defaults and validators come from `src/virtual_company/config.py`.
The public example defines settings for a local environment. Pydantic
Settings reads the process environment and ignores unrelated fields.
Native execution can explicitly load `.env` via `uv run --env-file .env`.
Compose injects the project's `.env` as the app and worker `env_file`
and overrides `DATABASE_URL` and `TASKIQ_REDIS_URL` for container-to-container
access. The worker's task concurrency and shutdown grace CLI values also
use Compose interpolation. Exported shell overrides used during Compose
interpolation can therefore matter even when the env file differs. Recreate
affected containers when changing their configured environment.

Use [Operational configuration](#operational-configuration) for limits and
[Database initialization and migrations](#database-initialization-and-migrations)
for database procedures. The
[LLM matrix and transport reference](ai-and-integrations.md#llm-configuration-matrix)
owns provider keys, selectors, models, reasoning and token settings.
Never copy private configuration values into documentation, logs or reports.

## Operational configuration

Unless stated otherwise, values below are optional overrides and the
defaults are from code. Deployment-specific addresses and credentials
are supplied by the operator. Numeric ranges are inclusive unless a strict
inequality is shown. Service constants are identified separately from
environment settings.

### Application and queue settings

| Variable                                 | Default                                                    | Allowed values or effect                                                                                                         |
|------------------------------------------|------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------|
| `ENVIRONMENT`                            | `local`                                                    | Deployment label used by telemetry                                                                                               |
| `DATABASE_URL`                           | Local asyncpg connection to `virtual_company` on port 5432 | Supply a reachable PostgreSQL asyncpg URL for native alternatives. Compose supplies its own URL                                  |
| `TASKIQ_REDIS_URL`                       | `redis://localhost:6379/0`                                 | Redis broker URL. Compose app and worker use `redis://redis:6379/0`                                                              |
| `TASKIQ_STREAM_NAME`                     | `virtual-company-tasks`                                    | Redis Streams key                                                                                                                |
| `TASKIQ_CONSUMER_GROUP`                  | `virtual-company-workers`                                  | Redis consumer group                                                                                                             |
| `TASKIQ_IDLE_TIMEOUT_MS`                 | 86,400,000                                                 | ≥1 ms before a pending message is eligible for reclaim                                                                           |
| `TASKIQ_RECLAIM_LOCK_TIMEOUT_SECONDS`    | 30                                                         | >0 seconds for the Redis reclaim lock                                                                                            |
| `TASKIQ_WORKER_CONCURRENCY`              | 1                                                          | 1–100 asynchronous tasks in the one-process Compose worker                                                                       |
| `TASKIQ_WORKER_SHUTDOWN_GRACE_SECONDS`   | 3,600                                                      | ≥1 second, used in worker shutdown, task wait and Compose stop grace                                                             |
| `TASKIQ_HEARTBEAT_INTERVAL_SECONDS`      | 30                                                         | ≥1 second between worker ownership updates                                                                                       |
| `TASKIQ_RUNNING_STALE_AFTER_SECONDS`     | 300                                                        | ≥1 second and at least three heartbeat intervals                                                                                 |
| `TASKIQ_QUEUED_STALE_AFTER_SECONDS`      | 86,400                                                     | ≥1 second and greater than the reconciliation interval                                                                           |
| `TASKIQ_RECONCILIATION_INTERVAL_SECONDS` | 30                                                         | ≥1 second between app reconciliation scans                                                                                       |
| `TASKIQ_RECONCILIATION_ENABLED`          | true                                                       | Enable stale-run scanning in the application lifespan                                                                            |
| `BACKEND_API_URL`                        | No code default                                            | Required server-only URL for the frontend proxy. The native example uses `http://localhost:8000`. Compose uses `http://app:8000` |

### Search and fetch settings

| Variable                        | Default   | Allowed values or effect                                                                               |
|---------------------------------|-----------|--------------------------------------------------------------------------------------------------------|
| `WEB_SEARCH_PROVIDER`           | `tavily`  | `tavily` or `exa`                                                                                      |
| `TAVILY_API_KEY`, `EXA_API_KEY` | Unset     | Required for the corresponding selected provider                                                       |
| `TAVILY_SEARCH_DEPTH`           | `basic`   | `basic` or `advanced`                                                                                  |
| `WEB_SEARCH_MAX_RESULTS`        | 10        | 1–10, shared per-query cap where applied                                                               |
| `WEB_SEARCH_MAX_TOTAL_RESULTS`  | 30        | ≥1, initial Research pool cap and upper bound for Contact Discovery selected sources                   |
| `WEB_SEARCH_CONCURRENCY`        | 3         | 1–10, used by Research and Exploration search stages. Contact Discovery executes searches sequentially |
| `WEB_FETCH_TIMEOUT_SECONDS`     | 15        | >0 through 60 seconds, HTTPX transport timeout                                                         |
| `WEB_FETCH_MAX_RESPONSE_BYTES`  | 2,000,000 | 1–10,000,000 bytes                                                                                     |
| `WEB_FETCH_MAX_CONTENT_CHARS`   | 50,000    | 1–200,000 readable characters                                                                          |
| `WEB_FETCH_CONCURRENCY`         | 5         | 1–20, used for Research and Exploration fetch scheduling. Contact Discovery fetches sequentially       |

Search results are candidate metadata. The HTTPX fetcher is the separate
retrieval step. See [Search and page retrieval](ai-and-integrations.md#search-and-page-retrieval)
for provider retry and usage differences.

### Research and Exploration limits

| Variable                                                        | Default | Allowed range and effect                                                                |
|-----------------------------------------------------------------|---------|-----------------------------------------------------------------------------------------|
| `COMPANY_RESEARCH_QUERY_COUNT`                                  | 5       | 1–6 initial company-investigation queries                                               |
| `COMPANY_RESEARCH_MAX_RESULTS_PER_QUERY`                        | 5       | 1–10 results per company-investigation query                                            |
| `COMPANY_RESEARCH_MAX_RESULTS_PER_COMPANY`                      | 15      | ≥1 combined search candidates per company                                               |
| `COMPANY_RESEARCH_SUCCESSFUL_FETCH_TARGET_PER_COMPANY`          | 5       | 1–20 successful fetches per company in a discovery-reuse or initial investigation stage |
| `COMPANY_RESEARCH_FOLLOWUP_SEARCH_QUERIES_PER_COMPANY`          | 3       | 1–6 follow-up queries per company                                                       |
| `COMPANY_RESEARCH_FOLLOWUP_SUCCESSFUL_FETCH_TARGET_PER_COMPANY` | 3       | 1–20 successful fetches per company in a follow-up stage                                |
| `COMPANY_RESEARCH_MAX_INVESTIGATION_ROUNDS`                     | 2       | 0–10 company investigation rounds                                                       |
| `EVIDENCE_EXTRACTION_CONCURRENCY`                               | 3       | 1–10 concurrent Research Evidence operations                                            |
| `EVIDENCE_MAX_EXCERPT_CHARS`                                    | 1,000   | 1–10,000 characters per Research Evidence excerpt                                       |
| `EXPLORATION_MAX_SELECTED_SOURCES_PER_OBLIGATION`               | 15      | Positive integer, successful requested-source slots per company and obligation          |
| `EXPLORATION_SOURCE_RANKING_TIMEOUT_SECONDS`                    | 60      | >0 through 300 seconds, above-limit ranking deadline                                    |
| `EXPLORATION_EVIDENCE_EXTRACTION_CONCURRENCY`                   | 3       | 1–10 concurrent Evidence calls                                                          |
| `EXPLORATION_EVIDENCE_MAX_EXCERPT_CHARS`                        | 1,000   | 1–10,000 characters per Exploration Evidence excerpt                                    |
| `EXPLORATION_FACT_EXTRACTION_CONCURRENCY`                       | 3       | 1–10 parallel Fact extraction chunks                                                    |
| `EXPLORATION_FACT_EXTRACTION_TIMEOUT_SECONDS`                   | 60      | >0 through 300 seconds per Fact chunk                                                   |
| `EXPLORATION_FACT_EXTRACTION_MAX_EVIDENCE_PER_CHUNK`            | 20      | 1–100 Evidence records per chunk                                                        |
| `EXPLORATION_FACT_EXTRACTION_MAX_CHARS_PER_CHUNK`               | 30,000  | 1–200,000 combined claim and excerpt characters per Fact chunk                          |
| `EXPLORATION_HYPOTHESIS_GENERATION_TIMEOUT_SECONDS`             | 60      | >0 through 300 seconds per hypothesis operation                                         |
| `EXPLORATION_HYPOTHESIS_GENERATION_MAX_INPUT_CHARS`             | 100,000 | 1–1,000,000 characters of serialized input                                              |
| `EXPLORATION_HYPOTHESIS_MAX_HYPOTHESES`                         | 10      | 1–20 hypotheses per company generation result                                           |

Research fetch targets count successful requests. Backfill can increase
attempts within the eligible pool. The current public example uses the
two active target names. It leaves the optional Research Evidence
concurrency and excerpt fields at their code defaults. The
Exploration definition's obligation cap is an API field (default 10,
range 1–20), outside the environment configuration. See the
[Research source ranking](workflows/research.md#research-source-ranking)
and [Exploration source ranking](workflows/exploration.md#exploration-source-ranking)
contracts.

### Engagement limits

| Variable                                         | Default | Allowed range and effect                                                                                                                     |
|--------------------------------------------------|---------|----------------------------------------------------------------------------------------------------------------------------------------------|
| `ENGAGEMENT_MAX_STRATEGIES`                      | 5       | Integer 1–10, supplies omitted Run inputs. The resolved cap is stored per Run. The ORM/DDL default is separately 5                           |
| `CONTACT_DISCOVERY_MAX_QUERIES`                  | 5       | 1–6 planned queries per Discovery Run                                                                                                        |
| `CONTACT_DISCOVERY_RESULTS_PER_QUERY`            | 10      | 1–10, also bounded by `WEB_SEARCH_MAX_RESULTS`                                                                                               |
| `CONTACT_DISCOVERY_MAX_CANDIDATES`               | 20      | 1–60 selected fetch attempts, also bounded by `WEB_SEARCH_MAX_TOTAL_RESULTS`. Extraction rows per page use the lesser of this setting and 10 |
| `CONTACT_DISCOVERY_MAX_CONTACTS`                 | 10      | 1–30 Contacts selected after grounding, merging and ranking                                                                                  |
| `ENGAGEMENT_OUTREACH_GENERATION_MAX_CONTACTS`    | 10      | 1–10 unique Contacts per synchronous request                                                                                                 |
| `ENGAGEMENT_OUTREACH_GENERATION_CONCURRENCY`     | 3       | 1–10 concurrent per-Contact generation calls                                                                                                 |
| `ENGAGEMENT_OUTREACH_GENERATION_TIMEOUT_SECONDS` | 60      | >0 through 300 seconds per Contact                                                                                                           |

Strategy generation, Contact query generation, extraction and ranking use
the fixed service deadlines in the
[LLM configuration matrix](ai-and-integrations.md#llm-configuration-matrix).
Contact search also has a fixed 30-second deadline per query and extraction
sees at most 30,000 characters of converted text per source. The shared
fetch character limit applies first and defaults to 50,000. The Contact
Discovery guide
defines [unavailable sources, ranking fallback and fatal failures](workflows/engagement-specification.md#contact-discovery).
Grounding and persisted rank support human review. They do not certify
current employment or channel deliverability. Outreach is request-scoped;
the frontend uses a 3,600-second generation timeout. Proxies may impose
shorter limits. Check persisted Draft history after a lost response.

### Logging and telemetry settings

| Variable                                     | Default                      | Operational effect                                                                                     |
|----------------------------------------------|------------------------------|--------------------------------------------------------------------------------------------------------|
| `LOG_LEVEL`                                  | `INFO`                       | Standard Python logging level, uppercased. Routine structured events use INFO                          |
| `LOG_FORMAT`                                 | `json`                       | `json` selects the JSON formatter. Other values use console format. The public example uses `console`  |
| `OTEL_ENABLED`                               | true                         | Initialize app/worker OpenTelemetry providers                                                          |
| `OTEL_SERVICE_NAME`                          | `virtual-company`            | Service resource label                                                                                 |
| `LANGFUSE_ENABLED`                           | false                        | Opt in to Langfuse under the OTel-enabled initialization path                                          |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Unset                        | Supply valid credentials when enabling Langfuse                                                        |
| `LANGFUSE_BASE_URL`                          | `https://cloud.langfuse.com` | Langfuse endpoint                                                                                      |
| `LANGFUSE_CAPTURE_IO`                        | false                        | Enables eligible raw I/O capture or bounded stage diagnostics, subject to operation-level restrictions |

## Testing and coverage

Most Python tests use unit fixtures, mocks, SQL compilation or local
test services rather than a configured application stack. Provider and
workflow tests use mocked responses. The HTTPX transport suite includes
local server fixtures. Frontend Vitest runs unit and component tests.
Playwright runs Chromium against a test-managed Next.js development server (default loopback port 3001 via
`PLAYWRIGHT_PORT`), with mocked API routes
in the workflow UI tests. Install Chromium through the existing target.

| Command                                                | Behavior                                                                                                                              |
|--------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------|
| `uv run pytest`, `make backend-test`                   | Direct backend suite. PostgreSQL integration module skips if its dedicated URL is absent                                              |
| `make frontend-test`                                   | Frontend `vitest run`                                                                                                                 |
| `make test`                                            | Backend and frontend checks above                                                                                                     |
| `make test-coverage`                                   | Disposable PostgreSQL 16 container, backend tests with branch coverage, terminal missing-lines report and combined coverage gate ≥85% |
| `make up-checked`                                      | Run that coverage target and start the stack only on success                                                                          |
| `make backend-lint`, `make frontend-lint`, `make lint` | Ruff check, ESLint, or both                                                                                                           |
| `make frontend-format-check`, `make frontend-format`   | Prettier check or apply formatting                                                                                                    |
| `make frontend-build`                                  | Next build, including its TypeScript compile-time checks, plus standalone output assets                                               |
| `make check`                                           | Lint, frontend formatting check, tests and frontend build                                                                             |
| `make frontend-e2e-install`, `make frontend-e2e`       | Install Playwright Chromium, then run the browser suite as a separate command                                                         |

Repository integration module `tests/db/test_engagement_services_postgres.py`
requires `ENGAGEMENT_TEST_DATABASE_URL` with a `postgresql+asyncpg://` URL
pointing to a fresh, empty, disposable database. When absent, the module's
fixture skips tests that require it. A wrong protocol or nonempty database
fails the fixture. The fixture applies `alembic upgrade head` to that
database before testing. Use the isolated Make target for an
infrastructure-backed coverage run. It publishes a loopback-only ephemeral
port, supplies the test URL and removes the temporary container on exit.
Direct backend coverage can use the same pytest-cov arguments (`--cov --cov-report=term-missing --cov-fail-under=85`)
against an explicitly
configured test database. A direct run without that URL can still skip the
integration cases. Select verification proportional to the change.

The backend has no separate Make formatter or type-check target.
The frontend uses strict TypeScript and has no separate Make type-check
target beyond the build. See `Makefile`, `pyproject.toml`,
`frontend/package.json` and `frontend/playwright.config.ts` for exact
commands. Documentation-only changes use static inspection and link checks.

## Database initialization and migrations

`make migrate` starts the Compose PostgreSQL service, waits with the
`wait-for-db` target and runs `uv run --no-dev alembic upgrade head`
inside the app image. A native invocation, with a separately configured
development database, uses `uv run --env-file .env alembic upgrade head`.
Fresh initialization applies the current schema to an empty database.
Restoration reads the archive's existing schema and data and applies no
migrations by itself.

The project is pre-release. Approved schema changes may be incorporated
into `alembic/versions/0001_initial_schema.py`. Editing that file does not
rerun a revision already recorded as applied. Existing development
databases may require explicit schema synchronization or intentional
recreation after an approved baseline change. Preserve required data before
recreating a database or using `make down-reset`. After the first release,
the intended path is incremental Alembic migrations. See
[Standard timestamps and database initialization](database-schema.md#standard-timestamps-and-database-initialization).

## Workers and diagnostics

Use `docker compose ps` to check service state, the API's
`http://localhost:8000/health` endpoint to verify the HTTP process responds,
and the configured PostgreSQL and Redis health checks for dependencies.
`docker compose exec redis redis-cli ping` checks the Redis connection in
the local stack. The API health route is a liveness response and does not
test provider credentials or worker claims.

### TaskIQ infrastructure probe

With the backend stack started, enqueue a probe and read the worker logs:

```sh
make taskiq-probe
docker compose logs -f worker
```

For a bounded wait in the probe task:

```sh
docker compose exec worker uv run --no-dev python -m virtual_company.task_queue.enqueue_probe --sleep-seconds 20
```

Use the printed probe and task IDs to check execution. The probe task
does not execute provider workflows or write business results. Inspect
`docker compose logs redis worker` for connection errors. The Redis
service is internal to the Compose network. Pending-message reclaim is
handled by the pinned TaskIQ Redis broker on stream traffic and can be
delayed. A Redis probe verifies delivery separately from durable application
state.

### Status, stale runs and recovery

Use persisted business Run detail, task logs and the corresponding
`workflow_execution` record to distinguish registration, broker publication
and worker claim. Research and Exploration have their own Run endpoints;
Engagement Run and Contact Discovery detail are nested. An unregistered
QUEUED Discovery Run has no technical execution. After ambiguous
publication, refresh persisted state before deciding whether another
action can be taken. Correlate queued, started and heartbeat timestamps
with worker logs and reconciliation events.

The API has no user-triggered cancellation endpoint. Worker shutdown
has a configurable grace interval, then cancellation paths can record a
terminal state for work still owned by that worker. For a worker-only
stop/start with the existing environment, use `docker compose stop worker`
and `docker compose start worker`. For changed environment, recreate the
affected services through Compose. Stale reconciliation runs in the app
when enabled. It fails eligible queued/running records and neither
automatically requeues them nor resumes a checkpoint. Committed results can
remain readable after later failure. See
[Shared workflow lifecycle](workflow-execution.md#shared-workflow-lifecycle)
and [Transaction and persistence boundaries](workflow-execution.md#transaction-and-persistence-boundaries).

## Observability and telemetry collection

The API process emits request, broker publication/reconciliation, and
request-scoped operation events, including obligation generation and
Outreach. The worker emits claim, heartbeat/lifecycle, and background
workflow stage events. Provider adapters emit request and available usage
metadata in whichever process calls them. OpenTelemetry spans and
instruments are initialized per process. The app has no general span
exporter or metric reader configured for an external collector.
Langfuse is an optional observation path initialized inside the
`OTEL_ENABLED` branch with Langfuse enabled and credentials supplied.

For future machine-readable runs, use `LOG_FORMAT=json` and an INFO
log level in local configuration. To export eligible Langfuse events,
enable OTel and Langfuse and configure valid keys and base URL. Recreate
app and worker so both acquire the settings. For example, from an already
initialized local stack with its dependencies available:

```sh
docker compose up -d --force-recreate app worker
docker compose logs --no-color --timestamps --since 30m app worker
```

Recreation interrupts in-flight requests or worker tasks. Coordinate it
with the lifecycle state of existing Runs and preserve any retained logs
needed for an audit. Use Docker Compose time filtering for collection and
review, and correlate business Run, execution, prompt and provider IDs
within the selected window. Langfuse observations can be inspected in the
configured project if export succeeded and retention covers the run.
The repository has no dedicated Langfuse export script. The Research
report CLI has ID filters but no time-range flag.

Emitted events, successfully exported observations and retained records
are separate. Container replacement, log rotation, filtering, export
failure or retention policy can reduce the evidence available later.
Never treat a missing event as zero usage or as proof a stage never ran.
See [AI usage and cost accounting](ai-and-integrations.md#ai-usage-and-cost-accounting).

### Privacy and diagnostic capture

Structured context has common secret-key redaction. Logs can still
contain names, IDs, URLs, exception text and contextual metadata.
`LANGFUSE_CAPTURE_IO` is off by default. Contact Discovery provider
wrappers follow this global setting: when Langfuse is enabled and capture
is opted in, their observations may include prompts, public page text,
candidate names and structured outputs. Outreach provider wrappers still
suppress raw input/output. Contact Discovery can also emit separate
bounded, redacted query/source diagnostics when enabled. These previews
may contain names or public-source text. Outreach uses metadata-only
correlation between draft IDs. Limit access to logs, backups and traces,
and keep private configuration, contact records and generated content
out of shared diagnostics. See
[Contact Discovery diagnostic traces](ai-and-integrations.md#contact-discovery-diagnostic-traces)
and [Outreach diagnostic correlation](ai-and-integrations.md#outreach-diagnostic-correlation).

## Workflow diagnostics

### Research reports

Run from the repository root with `uv` and access to retained Compose
logs:

```sh
make research-observability
make research-cost
make research-log
make research-observability RUN_ID='<research-run-uuid>'
make research-cost CAMPAIGN_ID='<campaign-uuid>'
```

Replace the placeholders before use. The report helper reads JSON from
both app and worker logs through `docker compose logs --no-color
--timestamps app worker`. It selects the latest completed Research
Run unless a Run ID is given, and can filter by Campaign. The summary
includes candidate, retrieval, Evidence, qualification and available usage
counts. The cost view separates actual and estimated search credits when
available. It does not calculate a currency bill. The log view renders the
selected Run's retained events.

Trace discovery and activation with `company_candidates_aggregated`,
`company_candidates_ranked` and the candidate pool events. For initial
and follow-up investigation, compare eligible/selected sources, any
`company_source_ranking_fallback`, attempted and successful fetches and
persisted Evidence. A source fetch produces page text. Attribution and
extraction determine Evidence. Examine per-criterion outcomes and
available token/credit usage together with the Run result. When comparing
providers, use comparable Campaign inputs and record overrides and
available usage by provider. Missing credit counters remain unavailable.
For qualification traceability use the result API or, on an authorized
database, inspect the per-Run snapshot with a bound UUID:

```sql
SELECT c.name, q.status, q.criteria_results
FROM research_company_qualification AS q
JOIN research_company AS c ON c.id = q.company_id
WHERE q.research_run_id = :research_run_id
ORDER BY c.name;
```

The JSON stores Evidence references rather than copies of source content.
See [Research qualification](workflows/research.md#research-qualification).

### Exploration

Use the Exploration Run, company and obligation IDs to follow query
generation, search and `exploration_source_ranking_completed`. Check
whether ordering was skipped, ranked or fell back. Compare attempted
requested sources, successful slots and backfill at
`exploration_fetch_batch_completed`, then Evidence, Fact and Hypothesis
generation and persistence events. Compare recoverable processing
failures and completed pair count at `exploration_workflow_finalized`
with persisted terminal status. A fetch failure alone need not cause
PARTIAL. See [Exploration lifecycle](workflows/exploration.md#run-lifecycle-and-graph).

### Engagement Strategy Generation

Use Engagement Run, Target and execution IDs with
`engagement_strategy_generation_started`, `engagement_strategy_generation_completed`
and `engagement_strategy_generation_failed`. Compare the configured Run
cap and selected Hypotheses with validated Strategy counts and provider
outcomes. A valid zero-result batch can complete. Persisted terminal
state is separate from the model's response and later human approval.

### Contact Discovery

Read `engagement_contact_discovery_summary` for the Discovery Run,
Strategy and execution. Compare the generated, validated and executed query
counts. Follow returned and considered search rows to the distinct eligible
and selected sources, then fetch attempts, successes, unavailable sources,
failures and duplicate final URLs. Compare attempted/successful extraction,
grounded rows, duplicates removed, ranking validation/fallback, selected
Contacts and the persisted count. The summary includes stage outcomes,
durations, and available failure stage/category. Use the separate
`engagement_contact_source_ranking_completed` event to see whether the
pre-fetch ordering was skipped, ranked or fell back to round-robin.
Opt-in trace previews can
explain why a particular source was selected, skipped or rejected.
A completed Run may legitimately have zero Contacts. Use the
[Contact Discovery contract](workflows/engagement-specification.md#contact-discovery)
to distinguish recoverable source exclusions from Run-level errors.

### Outreach Generation

Start with the HTTP batch response: requested, successful and failed
counts, persisted Draft IDs and per-Contact failure categories. Missing
INITIAL and context overflow for FOLLOW_UP are preparation failures and
can have no provider events. Provider timeout or output errors can be
correlated with logical calls when available. A persistence error is
distinct from a provider failure. The batch completion event gives
counts, and the after-commit FOLLOW_UP event links the INITIAL and
FOLLOW_UP IDs. Check Draft history after a lost response because individual
commits may already exist. See
[Contextual Follow-up Generation](workflows/engagement-specification.md#contextual-follow-up-generation).

## Backup and restore

### Backup, restore, and recovery

The Make wrappers call `scripts/virtual_company_backup.py` through
`scripts/backup-virtual-company.sh`, `restore-virtual-company.sh`,
`verify-virtual-company.sh` and `recover-virtual-company.sh`. They use
PostgreSQL client tools inside the Compose service. Backup, disposable
restore and verification require a healthy, already-running `postgres`
container. Primary recovery has its own startup rules below. These
procedures do not execute provider work.

A backup directory contains `database.dump` (native PostgreSQL custom
format), `database.dump.sha256`, and `manifest.json`. The manifest
records database identity, timestamp, versions, Alembic revision, Git
commit and checksum. The archive contains one application's schema and
data with its PostgreSQL objects and Alembic table. It omits other
databases, cluster-global roles/tablespaces and Redis queue state.
Treat the files as sensitive host data and keep them out of Git and
outside Compose-managed storage.

### Create and verify a backup

The backup checks for QUEUED or RUNNING shared executions before dumping
and refuses while those are present. Wait for workflows to settle and
avoid scheduling new work during an intentional recovery backup.
`pg_dump` takes a transaction-consistent snapshot. Make defaults to
`SOURCE_DB=virtual_company` and `$HOME/Downloads/virtual-company-backups`
for `BACKUP_DIR`. Calling the script directly defaults to
`$HOME/virtual-company-backups`. The tool prints the completed directory.

```sh
make virtual-company-backup
make virtual-company-backup BACKUP_DIR="$HOME/Backups/Virtual Company"
make virtual-company-verify BACKUP="$HOME/Downloads/virtual-company-backups/<backup-directory>"
```

`BACKUP` accepts the directory or its `database.dump` path. Verification
checks the manifest, checksum and nonempty archive, then runs the native
archive listing to test readability. A disposable restore is the separate
end-to-end recovery check. Verification does not require a target database
name.

### Restore into a disposable database

```sh
make virtual-company-restore \
  BACKUP="$HOME/Downloads/virtual-company-backups/<backup-directory>" \
  TARGET_DB=virtual_company_restore_01
```

Supply a new target with the `virtual_company_restore_` prefix. Existing
targets are rejected. The tool checks PostgreSQL major version, manifest,
checksum and archive readability before creating a target from
`template0`. The supported procedure assumes compatibility with the
current application schema. It restores the archive in a single
transaction, including the existing Alembic table. An error leaves the
new target for inspection, with restore changes rolled back. A repeat
requires another unused target. The original database and later results
in it remain intact. Changes after the snapshot are absent from the
restored copy. This procedure does not merge records.

### Recover the primary database

```sh
make virtual-company-recover \
  BACKUP="$HOME/Downloads/virtual-company-backups/<backup-directory>"
```

Use this after primary data volume loss when Compose creates a fresh
`virtual_company` database. It accepts only a backup identified as that
primary database in the `postgres` service. It validates the local
Docker context and `virtual_company` Compose project with PostgreSQL 16
and its `postgres_data` volume, rejects a running app or worker, checks PostgreSQL major version and archive, and
requires an
uninitialized primary with no user objects or Alembic state. A schema
with empty tables is already initialized and is refused. Recovery into
the verified-empty target is single-transaction. Read-only catalog
checks follow. If recovery starts PostgreSQL it waits for readiness and
stops that service afterward and preserves its volume. If PostgreSQL was running it remains
running. Once successful, the ordinary `make up` flow uses the primary
with the normal configuration and migration step.

For a stopped PostgreSQL service, start it separately before backup,
verification or disposable restore. For a checksum or archive failure,
retain the source files and verify the copy. For a major-version mismatch
use compatible PostgreSQL. Recovery refuses ambiguous Compose identity
or existing primary schema.

### Connect the application to a restored database

Disposable restoration does not redirect the app or worker. To inspect
a disposable restoration through the application, use an explicit local
Compose override for **both** services. Ensure the selected target is
the intended isolated restore and contains no unintended pending
executions. Derive the URL without printing it or editing the base Compose
file. An existing shell sequence from the local runbook is:

```sh
TARGET_DB=virtual_company_restore_01
current_url="$(docker compose config --format json | python3 -c \
  'import json,sys; print(json.load(sys.stdin)["services"]["app"]["environment"]["DATABASE_URL"])')"
export RESTORE_DATABASE_URL="${current_url%/*}/$TARGET_DB"
override_file="$(mktemp)"
chmod 600 "$override_file"
cat >"$override_file" <<'YAML'
services:
  app:
    environment:
      DATABASE_URL: ${RESTORE_DATABASE_URL}
  worker:
    environment:
      DATABASE_URL: ${RESTORE_DATABASE_URL}
YAML
docker compose -f docker-compose.yml -f "$override_file" up -d app worker
rm -f "$override_file"
unset RESTORE_DATABASE_URL current_url
```

Use ordinary `docker compose up -d app worker` to return to the normal
development database. These commands may recreate the API and worker.
The environment contains the database URL during the override, so run
without shell tracing and keep credentials out of logs.
