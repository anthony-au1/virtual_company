---
name: llm-prompt-engineering
description: Design or revise a Virtual Company production prompt or model-facing context. Use to improve semantic behavior while preserving structured output, grounding, provider roles, and call budgets.
---

# LLM prompt engineering

Read [root instructions](../../../AGENTS.md), the affected workflow guide,
[prompt inventory and versioning](../../../docs/ai-and-integrations.md#prompt-inventory-and-versioning)
and relevant [role configuration](../../../docs/ai-and-integrations.md#llm-configuration-matrix).
Inspect effective prompt builders, role resolution, provided context,
schema, validators, fallbacks and representative accepted or failed
outputs where available.

1. Describe the observed failure or intended behavior. Locate the
   cause in context, prompt, retrieval, structured output, validation or
   configuration. A missing input or deterministic ownership failure
   needs the appropriate application change under separate scope if needed.
2. Define the semantic judgment, evidence standard and allowed output.
   Keep required validation in application code. Treat external text
   and saved drafts as data, preserve bounds, and favor a small targeted
   context or wording change. Avoid hardcoded semantic dictionaries and
   extra generation calls when existing inputs and deterministic checks suffice.
3. Preserve system/data separation, provider abstraction, applicable
   fallback, empty result rules and existing identities and version
   policy. For shared prompts check sibling message types or workflows.
   Keep unrelated settings and schemas intact unless the task explicitly
   changes those contracts.
4. Verify constructed input, representative output constraints and the
   relevant offline tests or mocks. Record call/context changes and
   behavioral hypotheses. Compare intended wording and format against
   findings without inferring measured quality gains from static checks.

Report the prompt identity/version, changed behavior, preserved contracts,
verification and what remains unmeasured. For a design-only request,
return the proposed wording and rationale without editing production
files. Use quality evaluation only when comparison of actual evidence is
requested. New model calls or workflow runs require separate explicit
authorization under the root instructions.
