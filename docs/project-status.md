# Project Status

**Last verified:** 2026-12-12 (repository inspection; no live deployment or
production database was queried). **MVP phase:** Core Research and Exploration
workflows are implemented in the repository. Engagement Phases 1–4B are
implemented for persistence, services, Campaign/Run APIs, Strategy generation,
and Strategy management; asynchronous execution remains unimplemented.
This is a code status statement, not evidence of customer adoption,
product-market validation, or commercial readiness.

## Verified implementation facts

- FastAPI backend, SQLAlchemy/PostgreSQL persistence, Alembic schema, Next.js
  frontend, Redis Streams/TaskIQ workers, and LangGraph workflow graphs exist.
- Research supports Campaign-based discovery, investigation, Evidence, and
  deterministic qualification snapshots.
- Exploration supports definitions and generated obligations, completed
  ResearchRun selection, queued company-by-obligation research, Evidence, Facts,
  Hypotheses, and result presentation.
- Engagement has nine SQLAlchemy models and initial Alembic schema tables.
  Phase 2 adds typed domain commands, async repositories, ownership/provenance
  validation, atomic Strategy persistence, and guarded physical deletion.
  Phase 3 implements Campaign and Run APIs; Phase 4A implements callable
  Strategy generation; Phase 4B implements Strategy list/detail, individual
  approval/discard, and explicit deletion guarded by Contact Discovery history.
  Asynchronous execution, Contact Discovery workers, Outreach Generation, and
  frontend remain unimplemented. The shared type/constraint recognizes
  `engagement`, but no adapter or worker is registered.
- Source migration inventory contains `alembic/versions/0001_initial_schema.py`.
  This does not establish the revision installed in any deployment.

## Functional status and limitations

“Implemented” means a code path and associated tests exist, not that every
provider interaction succeeds or every generated claim is correct. Research
may complete with incomplete evidence; Exploration can finalize as `PARTIAL`
when its processing-failure/pair-completion rules require it. Both depend on
external search, fetch, and model results. Exploration `COMPLETED`
does not mean every fetch produced evidence or every business claim received
independent verification. Background recovery fails stale work; it does not
resume a persisted LangGraph checkpoint or automatically republish abandoned
work. OpenTelemetry instrumentation exists but README documents that there is
no configured span exporter or metric reader in the current setup; Langfuse is
optional.

## Historical reports, decisions, and plans

- Root-level Exploration implementation/audit reports remain historical
  artifacts. They are not canonical current specifications.
- Engagement business behavior is approved in
  `docs/workflows/engagement-specification.md`; its database contract is in
  `docs/database-schema.md`. Phases 1 and 2 are complete; Phase 3 is next.
- Improvements such as durable workflow resume and richer OpenTelemetry export
  are not recorded as approved or scheduled features here.

## Immediate priorities

1. Maintain the canonical documentation when Research, Exploration, shared
   execution, or data contracts change.
2. Implement Engagement only against its approved specification; do not derive
   additional requirements from Exploration's conventions.
3. For operational/reliability work, decide explicitly whether stale runs
   should remain terminal failures or gain a separately designed recovery
   mechanism. Current implementation does not resume graphs.

These are maintenance and planning recommendations, not completed work or
approved product decisions. See [Architecture decisions](architecture-decisions.md)
for rationale confidence and [Development and operations](development-and-operations.md)
for safe validation.
