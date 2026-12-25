---
name: scoped-implementation
description: Implement an authorized Virtual Company backend or frontend change, targeted bug fix, audit finding correction, or approved schema change. Use for code edits and verification.
---

# Scoped implementation

Use [root instructions](../../../AGENTS.md), applicable nested instructions
and the task's scope. For a frontend change, read the installed framework
guidance required by [frontend instructions](../../../frontend/AGENTS.md).
Use the [documentation index](../../../docs/README.md#task-specific-context)
to load only the guides relevant to the affected entry point.

1. Record the requested behavior, authorized paths and starting diff.
   Trace the normal API/UI/worker path through the owning code and
   relevant tests. Explain the smallest coherent change.
2. For a reported finding, validate the cited behavior against current
   source and its accepted contract. Identify the owning layer and
   classify the cause. If corrected already, unsupported, or outside
   scope, record the evidence and stop that part of the change.
3. For persistence, inspect the repository, ORM, migration and callers
   together. Check existing data, ownership, ordering, transaction and
   failure/rollback semantics, and execution fencing when relevant.
   Verify parity statically under the approved
   [migration policy](../../../docs/architecture-decisions.md#migration-policy).
   See [schema](../../../docs/database-schema.md) and
   [transaction boundaries](../../../docs/workflow-execution.md#transaction-and-persistence-boundaries).
4. Patch the root cause using existing services and contracts. Update
   affected canonical owners when a contract changes and the task
   authorizes those edits. Keep unrelated behavior and user changes intact.
5. Select a targeted offline check that exercises the changed boundary
   and nearby regressions. Use existing tests where sufficient. Apply
   [test prerequisites](../../../docs/development-and-operations.md#testing-and-coverage)
   and root authorization before any infrastructure-backed verification.
   Inspect the final diff and account for every changed path.

Finish when the requested behavior or finding has evidence and all
changes fit the task scope. Report changes, exact verification and
limitations. For corrective work include each finding ID, root cause,
evidence and status (resolved, already resolved, unconfirmed or open).
Use one proportionate report if requested. Consult prompt engineering or
documentation synchronization only for a substantial, authorized component.
