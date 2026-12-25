---
name: engineering-audit
description: Independently review Virtual Company implementation or documentation against source and approved contracts. Use for evidence-backed findings, regression risks, or verification of prior finding closure.
---

# Engineering audit

Read [root instructions](../../../AGENTS.md), the requested baseline and
the relevant [canonical guides](../../../docs/README.md). Establish the
review target, source revision or working-tree state, permitted evidence
and completion criteria. Review the work in scope without changing it.
A request for independent review should have a separate review context
from the implementation. Disclose prior involvement when applicable.

1. For code, follow relevant entry points through contracts, normal and
   failure outcomes, and test assertions. Check state and ownership across
   retries, concurrency and partial commits when material. For persistence,
   compare [schema](../../../docs/database-schema.md), ORM, migration and
   [write boundaries](../../../docs/workflow-execution.md#transaction-and-persistence-boundaries).
2. For docs, map each material claim to current source/configuration or
   approved policy. Check ownership, contradictions, links and heading
   anchors, and compare the authorized diff with historical artifacts or
   accepted baselines. Verify each prior finding independently if in scope.
3. For each finding, cite the source location, observed and expected
   behavior, impact, affected scenario and smallest actionable correction.
   Reserve high severity for material contract, data, execution or
   operational impact. Use medium for consequential narrower issues and
   low for minor clarity or maintenance issues. Label confirmed defects,
   potential risks, environmental gaps and unavailable evidence distinctly.
   If a prior finding is already corrected, cite closure evidence.
4. Run only requested or in-scope checks under root authorization. Stop
   when the agreed review coverage and disposition have evidence. A
   proposed fix is a recommendation for a separately authorized edit.

Report scope, evidence and verification, ordered findings with severity,
remaining risks, and a bounded verdict. State explicitly when no material
issues are found in scope. For closure reviews list all requested IDs and
their verification status. Use diagnostics only when actual execution
evidence is part of the authorized audit.
