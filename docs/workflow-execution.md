# Shared Workflow Execution

## Components and dispatch

Research, Exploration, and Engagement Strategy are the registered workflow adapters
(`src/virtual_company/task_queue/dispatcher.py`). The API calls the service to
commit the business Run and its shared `workflow_execution` row, then
publishes via `execute_workflow.kiq(workflow_type, run_id)`.
`task_queue/broker.py` configures the Redis Streams broker. The shared task in
`tasks.py` passes the workflow type, Run ID, and TaskIQ task ID to the
dispatcher, which routes to the registered adapter. Each adapter builds and
invokes its configured LangGraph workflow.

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
status are coordinated through the repository/service paths. Where supported,
failure details are stored on the business Run. Safe lifecycle events are
emitted through observability.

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

## Engagement Strategy integration

`EngagementService.create_and_schedule_run` validates and commits the Run,
Target, selected Hypothesis links, and queued `engagement_strategy` execution
before publishing. The HTTP route only maps typed application errors and the
created result. The shared task routes the Run to
`EngagementStrategyWorkflowAdapter`. Its heartbeat supervises
a LangGraph with `resolve_target` and `generate_strategies` nodes. State
carries the Run ID, execution UUID, resolved Target ID, and Strategy count.
The generation node calls the existing Strategy Generation service.

Claim and terminal updates commit shared execution, Run, and Target status
and timestamps together. Any valid single-Target result completes all three,
including zero Strategies. Worker cancellation and failures are recorded
through guarded terminal updates. Definitive publish rejection and queued
staleness leave start times null. Ambiguous publication leaves the execution
eligible for delivery or stale reconciliation. Failure details on the Run
and Target use fixed messages. A definitive TaskIQ/Redis publication rejection
is compensated by `EngagementService` after the queued persistence transaction
has completed; ambiguous publication is returned as an unknown outcome and is
not retried automatically. Compensation failure is logged without replacing
the original dispatch error.

Strategy persistence locks the running execution row before locking the
Target and inserting Strategies and their Hypothesis links. Stale
reconciliation takes the same execution lock, so a response that returns
after ownership is lost cannot write. The LLM call holds no database
transaction. A fully committed batch remains if a worker loses ownership
between the commit and the terminal update. Duplicate delivery is skipped
after the first claim, and terminal failures are not automatically retried.

## Engagement Contact Discovery integration

`WorkflowExecutionRepository` is the technical authority for execution status,
worker claim time, terminal completion time, ownership fencing, and stale
failure. A business run may expose mirrored status and lifecycle timestamps,
but the corresponding shared and business updates must commit in one
transaction. Contact Discovery will use `engagement_contact_discovery_run.id`
as its business run identifier in the shared table; its `started_at` and
`completed_at` are snapshots of the shared record's corresponding timestamps.

The `engagement_contact_discovery` workflow type has its own business model
mapping and registered dispatch adapter. The existing `(workflow_type, run_id)`
uniqueness supports Discovery Runs independently of Strategy Runs.

`EngagementContactService.schedule_discovery_run(run_id, strategy_id)` validates
the persisted Run-to-Strategy relationship, approval, and usable roles under a
Discovery Run lock. It records a queued execution in the same transaction,
commits, then publishes the existing identifier-only `execute_workflow` task.
A definitive broker rejection fails the queued business and execution rows.
Ambiguous publication remains queued for delivery or stale reconciliation.

The adapter uses shared claim, heartbeat, and UUID-fenced terminal updates. Its
LangGraph resolves the Strategy ID from the persisted Discovery Run and invokes
the Phase 6A engine once. Graph state contains identifiers and a contact count.
The engine performs provider calls, including Contact Ranking, outside
transactions and writes the selected grounded batch atomically. Its final
transaction locks the live execution UUID before the Discovery Run, so
reconciliation cannot revoke ownership during commit.
Each Contact Discovery attempt emits a correlated terminal funnel summary with
execution-local query, source, fetch, extraction, grounding, deduplication,
ranking, and committed-persistence counts. Provider-level LLM and web
instrumentation remains the source for request timing and usage details.
The Contact Discovery service handles `WebFetchTimeoutError` at the individual
source boundary: it records the failed/unavailable source and continues with
the remaining selected sources. Other unexpected fetch errors still fail the
run, and cancellation still propagates.

The existing repository has no automatic retry/attempt history. Duplicate
delivery after claim is skipped, failures are terminal, and repeating
discovery creates another business run. The shared `PARTIAL` status is used
for Exploration, but Contact Discovery's approved business status vocabulary
does not include `PARTIAL`; its adapter must not report that business status.
The shared repository only transitions a running execution to terminal status,
so queued cancellation is not currently supported. The business vocabulary has
no `PARTIAL` state, so it is not mapped. If contacts commit and a worker crashes
before terminal finalization, the contacts remain and reconciliation marks the
execution and business Run FAILED. Providers are not rerun. A deliberate repeat
uses a new Discovery Run and preserves prior history.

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
