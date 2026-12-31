# Virtual Company Documentation

The [root README](../README.md) is the product entry point and quick start.
Use this index to find the maintained reference for each part of the MVP.

## Canonical document index

| Owner                                                                      | Scope                                                                                                                                                                                                                                                                            |
|----------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| [Overview](overview.md)                                                    | Product purpose, workflow handoffs and human review                                                                                                                                                                                                                              |
| [Project status](project-status.md)                                        | Functional acceptance, limitations and remaining validation                                                                                                                                                                                                                      |
| [Architecture](architecture.md)                                            | Runtime topology, execution boundaries and data flow                                                                                                                                                                                                                             |
| [Architecture decisions](architecture-decisions.md)                        | Implemented choices, approved policies and historical context                                                                                                                                                                                                                    |
| [Research Workflow](workflows/research.md)                                 | Campaigns, discovery, investigation and [qualification](workflows/research.md#research-qualification)                                                                                                                                                                            |
| [Exploration Workflow](workflows/exploration.md)                           | Business Context, obligations, company selection, Evidence, Facts and Hypotheses                                                                                                                                                                                                 |
| [Engagement Workflow Specification](workflows/engagement-specification.md) | Strategy, [Contact Discovery](workflows/engagement-specification.md#contact-discovery), [INITIAL](workflows/engagement-specification.md#initial-outreach-generation) and [contextual FOLLOW_UP](workflows/engagement-specification.md#contextual-follow-up-generation) contracts |
| [Workflow execution](workflow-execution.md)                                | Dispatch, [shared lifecycle](workflow-execution.md#shared-workflow-lifecycle), ownership, [transaction boundaries](workflow-execution.md#transaction-and-persistence-boundaries) and recovery                                                                                    |
| [Database schema](database-schema.md)                                      | Persisted relationships, constraints, indexes and application-level invariants                                                                                                                                                                                                   |
| [AI and integrations](ai-and-integrations.md)                              | [Role configuration](ai-and-integrations.md#llm-configuration-matrix), providers, [prompt management](ai-and-integrations.md#prompt-inventory-and-versioning), search, retrieval and usage                                                                                       |
| [Development and operations](development-and-operations.md)                | [Local setup](development-and-operations.md#development-setup), configuration, testing, migrations, worker diagnosis, telemetry and recovery                                                                                                                                     |
| [Frontend](frontend.md)                                                    | Browser routes, clients, state and user journeys                                                                                                                                                                                                                                 |
| [AGENTS.md](../AGENTS.md)                                                  | Repository-wide coding agent instructions, with [frontend instructions](../frontend/AGENTS.md) and their [frontend alias](../frontend/CLAUDE.md)                                                                                                                                 |

## Recommended reading order

### Full Context Recovery

1. Read root [AGENTS.md](../AGENTS.md) and this index.
2. Read each canonical guide above, including all three workflow guides
   and the [frontend agent instructions](../frontend/AGENTS.md).
3. Verify implementation details against the source maps and relevant
   tests. Establish the current product scope, status, architecture,
   workflow handoffs, data relationships, integrations and decisions.
   Label unknown or unverified details explicitly.

### Task-Specific Context

For a coding task, read [AGENTS.md](../AGENTS.md), this index,
[Overview](overview.md) and [Architecture](architecture.md). Then follow the
relevant path.

| Task                           | Further reading                                                                                                                                                                                                                                                                                                                                                                                                |
|--------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Developer setup and checks     | [Development setup](development-and-operations.md#development-setup) and [Testing and coverage](development-and-operations.md#testing-and-coverage)                                                                                                                                                                                                                                                            |
| Architecture investigation     | [Architecture decisions](architecture-decisions.md), [Workflow execution](workflow-execution.md) and [Database schema](database-schema.md)                                                                                                                                                                                                                                                                     |
| Research development           | [Research](workflows/research.md), [Research source ranking](workflows/research.md#research-source-ranking), shared execution and schema                                                                                                                                                                                                                                                                       |
| Exploration development        | [Exploration](workflows/exploration.md), [Exploration source ranking](workflows/exploration.md#exploration-source-ranking), shared execution and schema                                                                                                                                                                                                                                                        |
| Engagement development         | [Engagement specification](workflows/engagement-specification.md), [Engagement schema](database-schema.md#engagement-entities-approved-schema-implemented), shared execution, Frontend and AI prompt references                                                                                                                                                                                                |
| Configuration and integrations | [Operational configuration](development-and-operations.md#operational-configuration), [configuration precedence](ai-and-integrations.md#configuration-precedence), [LLM roles](ai-and-integrations.md#llm-configuration-matrix) and [provider reliability](ai-and-integrations.md#provider-reliability)                                                                                                        |
| Persistence and migrations     | [Database schema](database-schema.md), the relevant workflow guide and [database initialization and migrations](development-and-operations.md#database-initialization-and-migrations)                                                                                                                                                                                                                          |
| Frontend development           | [Frontend](frontend.md), [frontend agent instructions](../frontend/AGENTS.md) and the matching workflow API and client                                                                                                                                                                                                                                                                                         |
| Operational troubleshooting    | [Workers and diagnostics](development-and-operations.md#workers-and-diagnostics), [workflow diagnostics](development-and-operations.md#workflow-diagnostics), [telemetry collection](development-and-operations.md#observability-and-telemetry-collection), [usage accounting](ai-and-integrations.md#ai-usage-and-cost-accounting) and [backup and restore](development-and-operations.md#backup-and-restore) |

## Canonical docs and historical reports

The guides above are maintained alongside the implementation. Root-level
audit, quality and implementation reports are point-in-time artifacts.
Use them for context and evidence about the period they cover. Full Context
Recovery uses the maintained guides. The Phase 1 audit and the Phase 2A,
2B and 2C implementation reports record the documentation synchronization.
The independent Phase 3 review is pending.

## Source-of-truth hierarchy

1. Current source establishes implemented behavior. Configuration, ORM and
   Alembic definitions establish source defaults and schema intent.
2. Tests establish covered contracts and expected outcomes.
3. Approved decisions establish product and development conventions.
4. Canonical guides describe those contracts and link to source.
5. Historical reports and prior conversations provide time-specific context.

Use the Engagement specification for approved business behavior and the
schema guide for its persisted contract. Verify claims about a deployed
database or private configuration independently if an authorized task
requires them.

## Maintenance expectations

Update the owner of any changed behavior, persistence, API contract or
operational semantics. Keep descriptions explicit about the current
implementation and evidence for decisions. Distinguish database constraints
from application checks. Keep credentials and private configuration out of
documentation. Verify repository-relative links and heading fragments.
