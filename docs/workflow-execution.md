# Shared Workflow Execution

## Components and dispatch

Research and Exploration are the registered workflow adapters
(`src/virtual_company/task_queue/dispatcher.py`). The shared workflow type
declaration and database constraint also recognize `engagement` in preparation
for the approved Engagement background work, but no Engagement adapter, worker
dispatch path, or workflow execution is implemented yet.
API/service code prepares
the business run and a shared `workflow_execution` record, then
`task_queue/dispatcher.py` publishes a TaskIQ task. `task_queue/broker.py`
configures the Redis Streams-backed broker; `tasks.py` receives the task and
dispatches through the workflow-type adapter in `task_queue/adapters/`. Each
adapter builds/invokes its configured LangGraph workflow.

The business run stores feature-specific status, timestamps, and outputs. The
shared `workflow_execution` stores queue/worker lifecycle and ownership. Its
`(workflow_type, run_id)` is unique; `run_id` is polymorphic and has no ordinary
FK. See [Database schema](database-schema.md).

## Claim, ownership, and duplicate delivery

Worker `claim_workflow_run` calls `WorkflowExecutionRepository.claim` in a
transaction. A queued execution changes atomically to RUNNING and returns its
execution UUID as an ownership token. A second delivery that finds no
claimable QUEUED execution is skipped. Heartbeats and terminal transitions are
fenced by that execution UUID. This prevents duplicate TaskIQ delivery from
executing a business run twice under normal claim semantics and prevents an
old worker from finalizing after ownership changes.

`ExecutionHeartbeat` writes liveness independently of graph progress. Repeated
heartbeat persistence failures or ownership loss raise lifecycle errors and
supervise/cancel the graph operation. Exploration persistence also checks live
execution ownership around result writes; inspect repository/service
transaction code for the exact guarded operations.

## Statuses and failure handling

`WorkflowExecution` uses `QUEUED`, `RUNNING`, `COMPLETED`, `PARTIAL`, `FAILED`,
and `CANCELLED`. Business ResearchRun and ExplorationRun statuses are separate
vocabularies. Workflow status transition and matching business-run terminal
status are coordinated through the repository/service paths. Errors are
persisted with the terminal execution where available; safe lifecycle events
are emitted through observability.

Cancellation is handled by asyncio/task cancellation paths where received.
Exploration adapter cancellation transitions its business run to `CANCELLED`;
Research adapter cancellation currently transitions its business run to
`FAILED`. No user-facing cancellation endpoint was identified in the task API.
Exploration emits `PARTIAL` for recoverable processing failures or incomplete
company-obligation processing; Research's adapter records successful graph
completion as `COMPLETED` and exceptions/cancellation as `FAILED`.

## Retry, redelivery, and stale work

Redis Streams may redeliver pending messages after idle time. **Message
redelivery is not workflow resumption:** no durable LangGraph checkpoint or
graph-state restore is configured in the inspected code. A delivery can claim
only a QUEUED execution; a prior RUNNING or terminal record is not restarted by
the duplicate message.

`task_queue/reconciliation.py` periodically fails stale queued/running
executions based on configured age thresholds. The repository updates the
corresponding business run only if it is still nonterminal. Reconciliation
does not resume the graph or automatically republish the task. A queued record
without a delivered/claimable message can therefore become a terminal failure
after the configured stale interval. Exact intervals come from
`src/virtual_company/config.py`, not constants in this guide.

There is no general automatic retry/attempt history or durable graph resume in
the shared persistence model. Provider SDK retry behavior is distinct from
workflow retry; see [AI and integrations](ai-and-integrations.md).

## Engagement Contact Discovery integration contract

This is a future integration contract; no Engagement adapter, Contact
Discovery worker, or lifecycle synchronization service is implemented.
`WorkflowExecutionRepository` is the technical authority for execution status,
worker claim time, terminal completion time, ownership fencing, and stale
failure. A business run may expose mirrored status and lifecycle timestamps,
but the corresponding shared and business updates must commit in one
transaction. Contact Discovery will use `engagement_contact_discovery_run.id`
as its business run identifier in the shared table; its `started_at` and
`completed_at` are snapshots of the shared record's corresponding timestamps.

The current repository maps `research` and `exploration` workflow types to one
business-run model each. The database and `WorkflowType` also admit generic
`engagement`, but the repository has no Engagement model mapping and the
dispatcher has no Engagement adapter. Reusing generic `engagement` for both
`engagement_run` strategy work and Contact Discovery would leave that
one-model-per-type resolver unable to identify the business table. The
recommended Phase 6 integration is a distinct
`engagement_contact_discovery` workflow type with the discovery-run ID as
`run_id`, a corresponding model mapping, and a Contact Discovery adapter. This
uses the existing `(workflow_type, run_id)` uniqueness without adding an
execution FK or table. Phase 6 must update the workflow-type constraint and
dispatch/reconciliation registrations together; no runtime behavior is
changed by this documentation contract.

The existing repository has no automatic retry/attempt history. Duplicate
delivery after claim is skipped, failures are terminal, and repeating
discovery creates another business run. The shared `PARTIAL` status is used
for Exploration, but Contact Discovery's approved business status vocabulary
does not include `PARTIAL`; its adapter must not report that business status.
The shared repository only transitions a running execution to terminal status,
so queued cancellation is not currently supported. If queued cancellation or
partial discovery semantics become required, resolve them explicitly before
adding a shared transition or status.

## Operational diagnostics and tests

Use structured application/worker logs and `workflow_execution` plus business
run status for local diagnostics. README documents `make taskiq-probe` and
Research observability/cost/log commands; the probe does not exercise real
workflow providers. Do not run a probe or query production from documentation
work.

Implementation: `src/virtual_company/task_queue/{broker,dispatcher,tasks,lifecycle,reconciliation,workflow_types}.py`,
`task_queue/adapters/`, `repositories/workflow_execution.py`, and app lifespan
in `main.py`. Tests are in `tests/task_queue/`, `tests/repositories/`,
`tests/api/` (execution routes/background), and `tests/workflows/`. Tests that
require Redis/PostgreSQL have environment requirements; inspect fixtures before
running them.
