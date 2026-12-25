---
name: workflow-diagnostics
description: Investigate a Virtual Company run, failure, fallback, latency issue, or LLM/search/fetch usage using existing run records, retained telemetry, and source.
---

# Workflow diagnostics

Use [root instructions](../../../AGENTS.md) and the permitted existing
evidence. Read [shared lifecycle](../../../docs/workflow-execution.md#shared-workflow-lifecycle),
[workflow diagnostics](../../../docs/development-and-operations.md#workflow-diagnostics)
and the affected workflow guide. Select a failure/timeline or resource
mode based on the requested outcome.

1. Bound the exact business Run and time window. Correlate execution,
   worker task, stage and logical call where available. Request-scoped
   operations use their own entity/request correlation rather than a
   worker execution ID. Verify the event meaning in its source and
   distinguish app events from worker events.
2. For failure or latency, reconstruct the relevant stages from
   registration/publication and claim where applicable, through
   retrieval/generation, guarded writes and terminal state. Find the
   earliest supported divergence. Distinguish skipped, unavailable,
   failed, fallback, cancelled and completed-empty outcomes. Compare
   observed failure handling with source before recommending a fix.
3. For resource analysis, group comparable observations by workload,
   provider, model and stage. Distinguish logical calls, observed requests
   or attempts, configured retries, reported tokens (including cached
   and reasoning categories where present), actual or estimated search
   credits, fetch attempts and successful fetches. Respect provider
   accounting categories to avoid double counting. Report measured
   coverage and units. Label monetary estimates with pricing inputs,
   assumptions and exclusions and keep them separate from actual provider
   billing. Missing data stays unavailable.
4. Note the limits of [emission, export and retention](../../../docs/development-and-operations.md#observability-and-telemetry-collection).
   Treat observed runtime configuration as historical evidence for that
   execution alone. If the records stop before the cause or metric can
   be determined, report the last supported state and the missing evidence.

Report evidence provenance and scope, correlated stage or usage table,
finding classification and confidence, and prioritized next actions.
Keep read-only investigation separate from repairs, replay, container
operations and instrumentation changes. Use authorized existing artifacts
or read-only access under the root rules. Do not create new runs merely
to investigate past ones. Coordinate evaluation only when quality is a
separate requested outcome.
