# Project Status

## Functional acceptance

Core functional development and workflow quality optimization are complete
for the current human-supervised MVP. The project has accepted Research,
Exploration, Engagement Strategy Generation, Contact Discovery, Initial
Outreach Generation and Contextual Follow-up Outreach Generation.

People choose workflow inputs, approve individual Strategies, select
Contacts and review drafts. The first release is still ahead. Functional
acceptance establishes the current supervised scope. Deployment readiness,
production readiness, autonomous operation, verified communication delivery
and commercial effectiveness remain unvalidated.

## Current limitations

| Area                     | Current boundary                                                                                                                                                                                                                                                         |
|--------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Public-source research   | Coverage, accessibility and freshness vary. A completed Run can have a qualification shortfall or empty results. Exploration may also record PARTIAL under its pair-completion and error rules.                                                                          |
| Contact verification     | PARTIALLY_VERIFIED indicates limited source grounding. It leaves current employment, unique identity and deliverability unconfirmed. Identity matching is scoped to a Discovery Run. Separate Runs and ambiguous within-Run evidence can leave duplicate person records. |
| Communication channels   | Email and LinkedIn attribution are optional and evidence-dependent. Both draft formats remain available without an attributed address or profile.                                                                                                                        |
| Ranking                  | Research and Exploration source ranking can fall back to eligible input order. Contact ranking has a deterministic fallback for handled ranking errors. Research company ranking has no equivalent fallback.                                                             |
| Retrieval and generation | Search pools, fetch slots, page text and generation context are bounded. Workflow-specific limits can exclude material. Valid empty Strategies or Contacts can leave no next action.                                                                                     |
| Draft-only outreach      | People review and use drafts externally. The application has no verified communication history, sending, delivery state or replies. A stored INITIAL supplies FOLLOW_UP context only.                                                                                    |
| Worker recovery          | Reconciliation can fail stale registered work. Recovery has no durable graph resume or automatic requeue. Earlier committed results can survive terminal failure.                                                                                                        |
| Telemetry                | API and worker processes emit events. Diagnostic capture, available provider usage, Langfuse export and historical retention depend on configuration and event path.                                                                                                     |

See [workflow execution](workflow-execution.md),
[ranking and fallback](ai-and-integrations.md#ranking-and-fallback),
[workflow diagnostics](development-and-operations.md#workflow-diagnostics) and
[telemetry collection](development-and-operations.md#observability-and-telemetry-collection).

## Coverage and historical validation

The repository includes backend unit, service, route, lifecycle,
repository and PostgreSQL integration tests, plus frontend unit, component
and browser tests. Direct backend tests can skip cases that require an
explicit disposable PostgreSQL database. See
[Testing and coverage](development-and-operations.md#testing-and-coverage).

Historical Engagement reports record scoped workflow quality comparisons,
validation runs and telemetry gaps. Settings, counts, channel yield and
observed duplicates describe the samples in those reports. They do not
establish current runtime results or general outcomes. Phase 2C used static
source and test inspection.

## Documentation and next stage

Phase 1 completed the documentation audit. Phase 2A synchronized workflow,
execution and persistence contracts. Phase 2B synchronized AI,
configuration and operations guidance and corrected the public Research
fetch setting names. Phase 2C completed the overview, status, architecture,
frontend and navigation synchronization and corrected the remaining Research
template note. The independent Phase 3 documentation review remains pending.

The next stage covers final documentation review, operational preparation,
deployment readiness assessment, product positioning, and commercial and
market validation. See the [canonical documentation index](README.md).
