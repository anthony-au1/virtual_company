# Shared Workflow Execution

## Components and dispatch

TaskIQ transports identifier-only work through Redis Streams. The shared
`execute_workflow` task delivers the workflow type, business Run ID and
TaskIQ task ID to the dispatcher. The registered adapter claims the durable
PostgreSQL execution, builds its LangGraph and invokes it. The business
Run stores domain status and timestamps. The shared `workflow_execution`
row stores execution status, queue time, ownership and liveness. The unique
`(workflow_type, run_id)` pair refers to a business Run through the
repository's type mapping. See [Database schema](database-schema.md#shared-workflow-execution-infrastructure).

| Workflow type                  | Business record       | Scheduling owner                                                                                                           |
|--------------------------------|-----------------------|----------------------------------------------------------------------------------------------------------------------------|
| `research`                     | Research Run          | The Campaign route asks the service to seal the definition and commit the Run and queued execution, then publishes         |
| `exploration`                  | Exploration Run       | A separate execute route asks the service to switch the saved READY Run to QUEUED and commit the execution, then publishes |
| `engagement_strategy`          | Engagement Run        | The Engagement service validates, registers and saves the Run and Target, then publishes                                   |
| `engagement_contact_discovery` | Contact Discovery Run | The Contact service locks and validates the existing Run, registers the execution and commits, then publishes              |

An unscheduled Discovery Run is QUEUED at the business level and has no
shared execution until a separate execute action. Read the nullable
execution ID when determining whether a queued Discovery Run has been
scheduled.

Publication follows the durable registration transaction. A definitive
TaskIQ broker rejection triggers a guarded compensation transaction while
the execution is still QUEUED. If compensation succeeds, it records
FAILED on the shared execution and eligible business records. Ambiguous
publication leaves the record eligible for delivery or stale
reconciliation. The API reports a scheduling error, so a response error
alone cannot establish whether work can still run. Compensation errors
are logged without replacing the dispatch error.

### Request-scoped provider operations

Exploration obligation generation runs within the definition create or
update request. Creation closes the eligibility read transaction before
the provider call, then saves the definition and obligations. An update
that regenerates obligations calls the provider while holding the
definition row lock within the update transaction.

Outreach generation runs within the batch HTTP request. It prepares
context in a read transaction, calls the provider outside transactions,
and commits each successful draft separately. It uses neither TaskIQ nor a
shared execution record. See [Exploration definitions](workflows/exploration.md#purpose-and-definition)
and [Outreach Generation](workflows/engagement-specification.md#outreach-generation).

## Shared workflow lifecycle

### Claim, ownership, and duplicate delivery

The worker calls `WorkflowExecutionRepository.claim` in a transaction.
Only a QUEUED execution with a matching queued business Run can be
claimed. Claim moves both to RUNNING and returns the execution UUID as
the ownership token. A second delivery with no claimable record skips
provider work. For Strategy Generation the same transaction also
updates the Target.

`ExecutionHeartbeat` writes liveness independently of graph progress.
Repeated heartbeat persistence failures or ownership loss can interrupt
the supervised operation. Heartbeats and terminal updates check the
execution UUID and RUNNING status. Guarded graph writes lock that
execution before writing results. If it is already stale or terminal,
the former worker cannot write or finalize through its ownership token.

### Statuses and failure handling

The shared database constraint accepts QUEUED, RUNNING, COMPLETED,
PARTIAL, FAILED and CANCELLED. Each adapter emits the outcomes relevant
to its workflow.

| Workflow            | Normal graph outcome                                                      | Execution error or cancellation while owned      |
|---------------------|---------------------------------------------------------------------------|--------------------------------------------------|
| Research            | COMPLETED, including qualification shortfalls                             | FAILED on exception or cancellation              |
| Exploration         | COMPLETED or PARTIAL according to processing failures and pair completion | FAILED on fatal error, CANCELLED on cancellation |
| Strategy Generation | COMPLETED for a valid single-Target batch, including zero Strategies      | FAILED or CANCELLED                              |
| Contact Discovery   | COMPLETED, including zero Contacts                                        | FAILED or CANCELLED                              |

Exploration's READY selection and Contact Discovery's unregistered QUEUED
record precede shared execution. The Strategy business vocabulary includes
PARTIALLY_COMPLETED and the repository can map technical PARTIAL to it.
The current single-Target adapter emits no partial outcome. Contact
Discovery has no PARTIAL business status. Cancellation describes a running
worker path. There is no public cancel endpoint or queued cancellation
transition. Queue compensation and stale reconciliation can fail work
before claim.

### Execution timestamps

`created_at` describes record creation, `queued_at` describes shared
registration, and shared `started_at` marks a successful worker claim.
Research initializes business `started_at` at Run creation. Exploration
initializes it on the saved READY row through a database default. Claim
sets the business and technical start timestamps in the same transaction.
Strategy Run, Target and Discovery Run start times remain null before claim,
including terminal failures before claim. A shared execution that never
started has no worker-start timestamp.

Terminal `completed_at` records the final transition, including failure
before claim. Claim and terminal writes update the shared and applicable
business timestamps in one transaction. Use shared claim-to-completion
timestamps for elapsed execution duration. Business creation-to-completion
includes time before claim, and a pre-claim business start value cannot
establish worker elapsed time. Ordinary record updates use `updated_at`.

## Transaction and persistence boundaries

Creation or scheduling writes the business record and shared registration
atomically where applicable. Publication is a subsequent broker
operation. Result writes and terminal transitions are separate commits.

- **Research.** The worker guards and commits company/membership writes,
  Evidence, qualification snapshots and the final Run count before the
  adapter finalizes status. The direct graph path without shared ownership
  stages results and commits them with direct business Run completion.
- **Exploration.** Separate graph stages lock the execution and commit
  Evidence, Facts and Hypotheses in write transactions. The adapter
  persists final outcome afterward.
- **Strategy Generation.** The provider call happens outside the write
  transaction. The save locks the running execution and then the Target
  before writing a validated batch and Hypothesis associations.
- **Contact Discovery.** The engine performs search, fetch, extraction and
  ranking outside the write transaction. It locks the running execution
  and then the Discovery Run before saving the selected Contact batch.

A failure between result commit and adapter finalization can leave durable
results with a failed execution. Terminal updates fence on the ownership
token and update shared and business status in the same transaction.

## Retry, redelivery, and stale work

Redis Streams can redeliver pending messages after their idle threshold.
Only a still-QUEUED execution can be claimed. An already RUNNING or
terminal execution cannot restart from a duplicate message.

Reconciliation periodically fails queued work older than its registration
threshold and running work with stale heartbeats. It updates the matching
business Run in the same transaction when that business record is still
nonterminal. The repository has no durable graph checkpoints or automatic
workflow resume or requeue. An unregistered saved business Run is outside
shared reconciliation. Provider SDK retries and workflow-specific source
retries are separate from worker recovery. See
[AI and integrations](ai-and-integrations.md).

## Engagement Strategy integration

`EngagementService.create_and_schedule_run` saves the Run, Target,
selected Hypothesis links and queued execution before dispatch. The two
graph nodes resolve the Target then generate Strategies. Worker claim and
terminal updates coordinate the Run, Target and shared execution. See
[Strategy generation and persistence](workflows/engagement-specification.md#strategy-generation-and-persistence).

## Engagement Contact Discovery integration

The Contact service's scheduling operation validates the nested Campaign,
Run, Strategy and Discovery Run relationships, current approval and usable
roles, and that the queued Run has no prior execution, under a Discovery Run lock.
The graph resolves the Strategy through that Run, then invokes discovery
once. Expected unavailable sources, including individual fetch timeouts,
are handled within discovery. Unhandled search, fetch or extraction
failures can fail the Run. See [Contact Discovery](workflows/engagement-specification.md#contact-discovery)
for the source and ranking failure rules.

## Operational diagnostics and tests

Use structured app and worker logs with shared execution and business
Run identifiers for diagnosis. Contact Discovery emits a terminal funnel
with query, source, fetch, extraction, grounding, deduplication, ranking
and persistence counts. Research reports read retained JSON from both
processes. Emitted events and optional traces depend on process settings,
export and retention. See [AI and integrations](ai-and-integrations.md#observability-and-usage).
The [TaskIQ infrastructure probe](../README.md#taskiq-infrastructure-probe)
and [Research diagnostics](../README.md#observability) cover the currently
documented commands. See [Development and operations](development-and-operations.md)
for configuration and runbooks.

The dispatcher, worker startup, lifecycle and reconciliation are in
`src/virtual_company/task_queue/`. Ownership lives in
`src/virtual_company/repositories/workflow_execution.py`. Supporting
assertions are in `tests/task_queue/`, `tests/repositories/`,
`tests/api/` and `tests/workflows/`.
