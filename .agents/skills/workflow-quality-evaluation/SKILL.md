---
name: workflow-quality-evaluation
description: Assess existing Virtual Company workflow outputs or compare baseline and candidate runs for quality, grounding, commercial usefulness, regressions, and resource trade-offs.
---

# Workflow quality evaluation

Use [root instructions](../../../AGENTS.md), the relevant workflow
contract and [product review boundaries](../../../docs/overview.md#progression-and-evidence-boundaries).
Start with authorized existing results and retained records. Read
[workflow diagnostics](../../../docs/development-and-operations.md#workflow-diagnostics)
and [usage accounting](../../../docs/ai-and-integrations.md#ai-usage-and-cost-accounting)
only as needed.

1. Define comparison units and denominators. Tie cohorts to persisted
   identifiers and inputs, such as Campaign, Business Context, Strategy,
   Contact and channel. Record available model, prompt variant, limits,
   timing and source availability. Label setting or prompt evidence
   separately from current defaults. Count failed, incomplete and
   completed-empty Runs separately.
2. Set a small rubric suited to the task. Inspect Evidence traceability,
   relevance and qualification, role fit and verification, strategy
   plausibility or draft usefulness as applicable. Check human approval
   and draft-only assumptions. Use ordinal scores only if they improve
   comparability and explain how they were applied.
3. Compare like with like where possible. Report raw counts and suitable
   derived metrics, qualitative evidence, regressions and sample limitations.
   Preserve missing values when telemetry is unavailable. Explain meaningful
   differences in cohort size, inputs, configuration, capture and source
   coverage. Separate observed differences from inferred causes.
4. Tie recommendations to effect size, evidence strength and the cost
   or quality trade-off. A small or confounded sample can warrant an
   inconclusive verdict. Draft or Strategy quality alone establishes no
   commercial effectiveness.

Report cohorts, rubric, results, counterexamples, resource use where
available, limitations and a scoped verdict. Use metadata and minimal
excerpts appropriate to the task. Keep actual-run access read-only; the
root authorization rules govern remote evidence, new runs, provider calls
and any proposed mutating follow-up. Diagnostics can supply one shared
timeline or usage table when useful.
