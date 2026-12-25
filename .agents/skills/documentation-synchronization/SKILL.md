---
name: documentation-synchronization
description: Update or consolidate Virtual Company documentation after an approved change. Use for source-backed canonical edits, navigation, and link or anchor preservation.
---

# Documentation synchronization

Read [root instructions](../../../AGENTS.md), the approved change or
findings, the starting diff and the
[canonical document index](../../../docs/README.md#canonical-document-index).
Identify the owners and the exact authorized Markdown paths.

1. Verify the changed behavior against implementation, configuration
   and existing test assertions. Separate current contracts, accepted
   scope, inferred rationale and historical results.
2. Update the authoritative guide for each changed fact. Cross-link from
   other authorized documents. Before removing detail from a summary,
   verify an equivalent destination. Retain useful material and note
   the owner gap if its proper destination is outside scope.
3. Check links and anchors in changed documents and their inbound
   references. Keep compatibility anchors where linked sections are
   consolidated. Check diagrams and API/operation descriptions statically
   when affected. Preserve prior reports and unrelated guides.
4. Review the full changed-path set and final diff. For documentation-only
   work use static verification. Record any residual with the actual
   evidence and scope constraint.

Report affected docs and canonical ownership, static checks, and
remaining findings and limitations. Keep small updates brief. A
read-only independent review uses engineering audit. A small companion
edit can be handled in scoped implementation. New active docs, historical
edits, and operational verification require task authorization.
