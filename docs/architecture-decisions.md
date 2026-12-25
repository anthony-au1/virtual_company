# Architecture Decisions and Evidence

This record distinguishes implemented choices, approved conventions and
historical context. Where a rationale is inferred from implementation, the
record labels it as such. Source module paths are relative to
`src/virtual_company/` unless otherwise specified.

## Separate Research and Exploration workflows

**Current.** Research discovers and qualifies companies against a Campaign.
Exploration applies separate Business Context and obligations to selected
companies. Membership in a completed Research Run's qualification snapshots
controls company selection regardless of individual outcome. Defining an
Exploration has a separate global qualified-company prerequisite. Separate
graphs and persisted Runs suggest an intent to keep the lifecycles and
inputs independent. The original motivation for the eligibility rules is
unverified. See `services/exploration.py` and
[Research Run selection](workflows/exploration.md#research-run-selection-and-company-snapshot).

## Evidence, provenance and deterministic validation

**Current.** Models make semantic judgments about source attribution and
supported facts. The application validates structured output, excerpts,
references and ownership, then evaluates Research qualification criteria
deterministically. Evidence can exist without resolving a criterion.
Exploration stores Evidence, Facts and Hypotheses separately with explicit
supporting-record associations. Ordinary foreign keys are supplemented by
application checks for same-company and same-definition provenance. The
separation makes results inspectable while interpretation still depends on
the underlying source and model judgment. The implementation shows the
boundary. Its original rationale is unverified. See `services/qualification.py`,
the Exploration persistence services,
[Research qualification](workflows/research.md#research-qualification)
and [Exploration provenance](workflows/exploration.md#evidence-facts-hypotheses-and-traceability).

## LLM provider abstraction, role configuration and ranking

**Current.** Workloads use schema-constrained generation through
`LLMProvider` and `LLMRegistry`. Provider-specific transport, structured
response handling and error translation stay in the adapters. Provider and
model selection use the existing Settings and role mapping. Sharing
configuration and instrumentation across features is an inferred rationale.

Model ranking is explicit. Research company ranking returns a validated
shortlist with known provenance and has no deterministic ranking fallback.
Research and Exploration source ranking use a validated full order when
invoked and original eligible order on their documented fallback paths.
Contact ranking uses a validated full order or deterministic role priority,
first-party preference and stable tie-breaks for handled failures.
Qualification remains a separate deterministic decision. See
`llm/`, `workflows/research/nodes.py`,
`services/exploration_source_ranking.py`, `services/engagement_contact_ranking.py`,
the [LLM configuration matrix](ai-and-integrations.md#llm-configuration-matrix)
and [ranking and fallback](ai-and-integrations.md#ranking-and-fallback).

## Shared execution and request-scoped operations

**Current.** Research, Exploration, Engagement Strategy and Contact
Discovery use the shared TaskIQ/Redis Streams delivery path and
workflow-specific LangGraph adapters. A Business Run owns domain state and
results. The technical `workflow_execution` row owns queue and liveness
state. The unique workflow-type/Run pair and repository validation scope
that polymorphic association. Reusing the lifecycle while keeping distinct
domain models is an inferred rationale.

Registration commits before publication. The worker claims the record and
uses its execution UUID for heartbeat, guarded writes and terminal updates.
Terminal updates synchronize technical and business state. Research and
Exploration can commit intermediate graph outputs. Strategy and Contact
Discovery write whole validated result batches in their own transactions
and finalize later. Kept results can therefore survive terminal failure.
Obligation generation runs during a definition request, with different
create and locked-update write boundaries. Outreach runs during a generation
request, and successful drafts commit per Contact.

**Historical scope.** The shared execution design initially covered
Research and Exploration. Descriptions of two worker types are superseded
by the current four registrations. See `task_queue/`,
`repositories/workflow_execution.py`, and
[transaction and persistence boundaries](workflow-execution.md#transaction-and-persistence-boundaries).

## Failure isolation and recovery

**Current limitation.** Reconciliation fails eligible stale registered
work. Pending messages can be redelivered, but claim prevents duplicate
provider work for already claimed or terminal executions. Stale work has
no automatic republish or durable graph resume. Worker cancellation paths
follow adapter-specific transitions. Exploration can complete with
individual fetch failures. Durable result commits and terminal state convey
different facts. See `task_queue/lifecycle.py`, `task_queue/reconciliation.py`
and [retry, redelivery, and stale work](workflow-execution.md#retry-redelivery-and-stale-work).

## Approved Engagement workflow contract

**Current and approved.** One Engagement Target selects an Exploration
company observation and its Hypotheses. Strategy Generation proposes
opportunities. Humans approve or discard individual Strategies. Contact
Discovery requires approval and usable Target Roles, and can be repeated
as separate Runs. People assess partially verified Contacts and choose
which ones to use. Outreach generates editable drafts. FOLLOW_UP uses the
latest-created saved INITIAL for the exact Contact and channel as context.
A saved draft establishes no communication event or parent-draft relation.
The current MVP relies on human review and external communication.

**Superseded description.** Early Engagement work used staged
implementation milestones, and earlier Follow-up analysis described a
missing persisted INITIAL lookup. Those reports record the preceding
implementation state. The approved current contract is in the
[Engagement specification](workflows/engagement-specification.md), with
[contextual Follow-up](workflows/engagement-specification.md#contextual-follow-up-generation)
and the [Engagement schema](database-schema.md#engagement-entities-approved-schema-implemented).

## Frontend result pagination

**Current.** Exploration Evidence, Fact and Hypothesis collections are
arrays. The frontend pages each tab locally in sets of 50 top-level
records, retaining the nested supporting records. This requires fetching
the full result array for a company. Preserving nested provenance is a
plausible rationale inferred from the structure. See
[Exploration journey and result presentation](frontend.md#exploration-journey-and-result-presentation).

## Migration policy

**Current approved pre-release convention.** Approved schema changes may
be incorporated into
[the initial Alembic revision](../alembic/versions/0001_initial_schema.py).
Keep SQLAlchemy models and the baseline consistent. A fresh database applies
the current baseline. Databases that already recorded the revision as
applied do not automatically receive edits to it. Compatible-archive restore
restores the archived schema and Alembic state.

**Historical application.** The Engagement schema was incorporated into
the baseline under this convention, which remains in effect for the
current pre-release period.

**Intended after first release.** Apply future schema changes through
incremental Alembic revisions. See
[schema initialization](database-schema.md#standard-timestamps-and-database-initialization)
and [migration procedures](development-and-operations.md#database-initialization-and-migrations).

## Prompt versioning policy

**Current approved pre-release convention.** All 20 active production
prompt identities remain v1 until the first release. Pre-release
corrections do not require a version increment. Preserve historical
telemetry and reports as recorded. A v1 label in an earlier run can refer
to different prompt text from today's v1.

**After first release.** Prompt evolution must preserve appropriate
version traceability. The [canonical prompt inventory and policy](ai-and-integrations.md#prompt-inventory-and-versioning)
owns the identities, version references and source map.
