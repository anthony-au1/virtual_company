# Project instructions

Virtual Company is an AI-assisted, human-supervised business development MVP.
The backend uses Python 3.12, FastAPI, SQLAlchemy 2.x, PostgreSQL, Alembic and
`uv`. The Next.js frontend is in `frontend/` and follows
[frontend/AGENTS.md](frontend/AGENTS.md).

## Repository boundaries

The backend package is [src/virtual_company](src/virtual_company).

- `api/` owns HTTP routes, schemas and dependency wiring. Keep business
  logic in `services/` and domain contracts in `domain/`, independent of
  FastAPI.
- `repositories/` owns async SQLAlchemy database access. `db/` defines
  declarative models and sessions.
- `workflows/` owns LangGraph graphs, nodes and prompts. `task_queue/`
  owns worker delivery, adapters and lifecycle. Follow the
  [dispatch and request boundaries](docs/workflow-execution.md#components-and-dispatch)
  and [transaction boundaries](docs/workflow-execution.md#transaction-and-persistence-boundaries).
- The frontend uses feature clients through a server-side proxy. See
  [Frontend](docs/frontend.md) for the route and state conventions.

Use Python type hints, prefer dataclasses or Pydantic models for DTOs,
and keep functions focused.

## Configuration, integrations and prompts

Use the provider-independent interfaces and existing operation-specific
roles and Settings. `src/virtual_company/config.py` defines defaults,
`src/virtual_company/llm/registry.py` resolves role configuration, and
[.env.example](.env.example) provides public setup values. See
[configuration precedence](docs/ai-and-integrations.md#configuration-precedence),
the [LLM configuration matrix](docs/ai-and-integrations.md#llm-configuration-matrix)
and [operational configuration](docs/development-and-operations.md#operational-configuration).

Use the model for semantic judgments where the operation calls for them.
Application code enforces deterministic shape, grounding checks,
provenance and ownership and computes Research qualification.
Preserve operation-specific ranking and fallback boundaries.
Prompt definitions are in `src/virtual_company/workflows/*/prompts.py`.
Keep active production prompts at v1 before the first release.
Pre-release corrections require no version increment. Preserve historical
reports and recorded telemetry. After release, preserve appropriate
version traceability. See [prompt inventory and versioning](docs/ai-and-integrations.md#prompt-inventory-and-versioning).

## Persistence and verification

Use SQLAlchemy declarative models and Alembic for schema changes. Use UUID
primary keys unless the specification says otherwise and PostgreSQL
TIMESTAMPTZ for timestamps. Use raw SQL only where necessary.

Approved pre-release schema changes may be incorporated into
`alembic/versions/0001_initial_schema.py`. Keep the ORM and baseline
consistent. Already initialized databases do not automatically apply
baseline edits. The intended post-release path uses incremental revisions.
See [Database schema](docs/database-schema.md) and
[Migration policy](docs/architecture-decisions.md#migration-policy).

Choose verification proportional to the change. Use relevant offline
tests for implementation and static source, link and diff checks for
documentation-only changes. `uv run pytest` is the backend suite entry
point. Exclude infrastructure-backed tests unless authorized, even
when the environment is already configured. PostgreSQL
integration cases require `ENGAGEMENT_TEST_DATABASE_URL` for a fresh,
empty, disposable asyncpg database. Verify migrations there only when
explicitly authorized and in scope. Distinguish executed, skipped and
inspected tests. See [testing and coverage](docs/development-and-operations.md#testing-and-coverage)
and [operations](docs/development-and-operations.md).

## Working rules and context recovery

Before implementing a feature, inspect the existing code, tests and relevant
documentation, explain the proposed changes, implement the smallest coherent
change, and verify it. Keep unrelated parts of the application out of the
change. Update canonical docs when behavior, data contracts or operational
semantics change.

[The documentation index](docs/README.md) owns canonical paths. For
**Full Context Recovery**, read this file, the index, every canonical guide
including Research, Exploration and Engagement, and the frontend agent
instructions. Verify implementation details against the source maps and
mark unknowns as unverified.

For **Task-Specific Context**, read this file, the index,
[Overview](docs/overview.md) and [Architecture](docs/architecture.md), then
follow the relevant task path and source references. Use historical reports
as point-in-time evidence.

## Scope and authorization

Preserve pre-existing user changes and work only within the task's
authorization. Approved policy and explicit task constraints govern
changes and permissions. Verify implementation claims against current
source and configuration, applicable agent instructions, canonical docs
and relevant test contracts. Use historical reports as point-in-time
evidence. Flag divergences for review.

Require explicit task authorization for database connections, disposable
database setup, container startup or restart, migrations or schema
changes applied to a database, live workflow runs, paid provider calls,
external searches and retrieval. Use the authorized evidence read-only
when investigating existing runs unless mutation is separately authorized.
Do not create a new Run to investigate an existing one. Unavailable
runtime infrastructure does not block static work that meets the task's
acceptance criteria. A Skill or a command in a guide grants no authority.

## Repository Skills and reports

Repository-local procedure files are under `.agents/skills/<name>/SKILL.md`.
Use a relevant Skill based on the requested deliverable when the client
offers Skill discovery. A task may also name a Skill explicitly. Open
only the canonical references needed for the task. Applicable nested
instructions still govern their subtree, including frontend framework
guidance. These rules apply regardless of Skill selection.

For implementation, audit, corrective, diagnostic, evaluation and
documentation tasks, produce a named Markdown report when requested by
the task. Use the specified filename at the repository root unless
another location is explicitly provided.

Keep the report proportional to the task, cite the evidence, and state
verification performed, remaining limitations and scope. Preserve
historical reports and recorded telemetry.
