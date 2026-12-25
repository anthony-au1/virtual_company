# Virtual Company

Virtual Company is an AI-assisted business development application. It helps
people discover and qualify companies from public evidence, explore commercial
opportunities in a specific Business Context, and prepare outreach for human
review.

- **Research** discovers and investigates companies against a Campaign's
  Research Definition and records evidence-backed qualification results.
- **Exploration** investigates selected companies from a completed Research Run
  against questions generated from a Business Context. Its Evidence and Facts
  support Hypotheses about potential opportunities.
- **Engagement** proposes Strategies from a selected company observation and its
  Hypotheses. A person can approve a Strategy, start Contact Discovery if
  it has usable Target Roles, review the partially verified results, and
  select Contacts for Email or LinkedIn drafts. The application generates INITIAL drafts and
  contextual FOLLOW_UP drafts based on the latest matching saved INITIAL.
  People review and can edit drafts before communicating outside the application.

See the [product overview](docs/overview.md), [MVP status](docs/project-status.md)
and [documentation index](docs/README.md).

## Prerequisites

The backend uses Python 3.12, FastAPI, async SQLAlchemy 2.x, PostgreSQL 16 and
Alembic. TaskIQ uses Redis Streams to run LangGraph workflows in a separate
worker. The frontend uses Next.js App Router, React, TypeScript, Tailwind CSS
and TanStack Query. OpenAI and Anthropic provide structured LLM output. Tavily
and Exa provide search, and HTTPX retrieves pages.

Use Docker with Compose and Make for the local stack. Native backend
development uses Python 3.12 and `uv`. Native frontend development uses
Node.js 20.9 or later and Corepack with the pnpm pin in
[frontend/package.json](frontend/package.json).

## Run the application

Create the local environment from the public template if it does not exist.
Configure credentials for the selected LLM and search providers in the local
file before running provider-backed workflows.

```sh
test -e .env || cp .env.example .env
make start
```

`make start` initializes or upgrades the configured development database and
starts the API, worker, Redis and frontend. Open `http://localhost:3000` for
the frontend or `http://localhost:8000/docs` for FastAPI's API reference.
`make backend-up` starts the backend stack with the worker. For native
backend dependencies use `uv sync --frozen`.

See [development setup](docs/development-and-operations.md#development-setup),
[operational configuration](docs/development-and-operations.md#operational-configuration),
[database initialization and migrations](docs/development-and-operations.md#database-initialization-and-migrations),
and the [LLM configuration matrix](docs/ai-and-integrations.md#llm-configuration-matrix)
with [configuration precedence](docs/ai-and-integrations.md#configuration-precedence)
and [provider reliability](docs/ai-and-integrations.md#provider-reliability).

## Frontend development

For native hot reload with the backend and worker in Compose:

```sh
test -e frontend/.env.local || cp frontend/.env.example frontend/.env.local
make backend-up
make frontend-install
make frontend-dev
```

See [frontend architecture and journeys](docs/frontend.md) for routes,
commands and server-side proxy configuration.

## Checks and builds

`uv run pytest` runs the backend suite, with PostgreSQL cases skipped unless
a dedicated test database is configured. `make test` also runs frontend
Vitest. `make lint`, `make check` and `make build` cover linting, repository
checks and image builds. The [testing and coverage guide](docs/development-and-operations.md#testing-and-coverage)
describes isolated PostgreSQL coverage, checked startup and browser tests.

## Repository layout

- [Backend package](src/virtual_company) contains API, domain, services,
  repositories, database models, workflows and worker infrastructure.
- [Frontend](frontend) contains the Next.js app and feature modules.
- [Alembic](alembic) contains the source schema baseline.
- [Tests](tests) cover backend contracts. Frontend tests live alongside the
  feature code and under [frontend/tests](frontend/tests).
- [Coding agent instructions](AGENTS.md) and the [documentation index](docs/README.md)
  give the development conventions and reading paths.

## Taskiq infrastructure probe

See [workers and diagnostics](docs/development-and-operations.md#workers-and-diagnostics)
and the [TaskIQ infrastructure probe](docs/development-and-operations.md#taskiq-infrastructure-probe)
for delivery checks, worker logs and stale execution diagnosis. When tuning
Redis reclaim, keep the idle timeout above expected task duration to avoid
routine redelivery during active work. PostgreSQL ownership still governs
which delivery can run.

## Observability

See [observability and telemetry collection](docs/development-and-operations.md#observability-and-telemetry-collection)
for app and worker log collection and optional trace export. The
[Research reports](docs/development-and-operations.md#research-reports) guide
covers retained events, usage, Run and Campaign filters, and qualification
snapshot inspection.

## Web search

See [search and page retrieval](docs/ai-and-integrations.md#search-and-page-retrieval)
and [Research source ranking](docs/workflows/research.md#research-source-ranking)
for provider behavior, investigation and backfill.

For a manual provider comparison, an example Campaign is Australian fintech
companies using Java, Spring and Spring Boot, with 100–5,000 employees and a
target of 10. Keep the Campaign inputs comparable, then inspect candidate
quality, latency and available provider usage using the
[Research diagnostics](docs/development-and-operations.md#research-reports).
For a smaller end-to-end inspection, target two or three companies and
follow the company query, search, source selection and fetch stages in
the available diagnostics.

## Qualification

See [Research qualification](docs/workflows/research.md#research-qualification)
for criterion rules and examples, and
[Research persistence and API](docs/workflows/research.md#persistence-and-api)
for snapshot contents, timing and result fields. For example, the
qualification prompt treats an Apache Kafka mention alone as insufficient
for a separate Kafka keyword.

## Virtual Company Database Backup & Restore

The [backup and restore guide](docs/development-and-operations.md#backup-and-restore)
covers [backup creation and verification](docs/development-and-operations.md#create-and-verify-a-backup),
[disposable restoration](docs/development-and-operations.md#restore-into-a-disposable-database),
[primary recovery](docs/development-and-operations.md#recover-the-primary-database)
and [temporary database overrides for both app and worker](docs/development-and-operations.md#connect-the-application-to-a-restored-database).
Host backups survive Compose volume removal. The backup tool creates a
private directory and files on the host. With the default Make destination,
locate saved manifest files with:

```sh
find "$HOME/Downloads/virtual-company-backups" -mindepth 2 -maxdepth 2 -name manifest.json -print
```
