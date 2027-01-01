# Research Workflow

## Purpose and contract

Research uses a Campaign's Research Definition to discover companies, collect
source-backed Evidence, and persist per-company qualification snapshots. A
Research Run records one execution. Campaign membership can span Runs.
Exploration selects from one completed Run's snapshots.

## Campaign configuration and lifecycle

The Campaign holds the Research Definition, including name, description,
target market, industry, keywords, employee bounds, `target_count` and
`max_companies_to_research`. The target counts qualified companies. The
research maximum caps companies selected for investigation and must be at
least the target. Both the application and database enforce that relationship.

Starting Research seals the definition, including both counts, and creates a
QUEUED Research Run and shared execution in one transaction. The HTTP route
then publishes the task and returns 202 on acceptance. Later Runs can reuse
the sealed definition. See [Workflow execution](../workflow-execution.md) for
publication, claim, and failure behavior.

## Graph execution

### Company discovery and ranking

1. Generate campaign-level search queries and run web search. The Extraction
   role extracts company mentions from returned result metadata. Each mention
   retains its source URL, title and snippet.
2. Group mentions by normalized domain, using the website to derive a domain
   where possible. Group mentions without a domain by normalized company name.
   Duplicate source URLs within a group contribute one supporting result.
   Single mentions remain eligible.
3. One structured Research-role call ranks and selects from the grouped
   candidates. It gets Campaign criteria and at most three supporting search
   results per candidate. The output cap is the smaller of the candidate
   count and the Campaign's research maximum. The application resolves returned
   identities to the original groups, keeps the group's name and
   website/domain, drops unresolved or duplicate identities, and retains only
   supporting URLs from the matched group. The LLM ranks candidates and the
   application validates identity and provenance. Provider failure here can
   fail the Run. Original-order fallback applies to source ranking below.
4. Activate the next ranked candidates, at most the remaining qualified
   target and remaining investigation capacity. Resolve or create persisted
   company identities and Campaign Target membership, then investigate the
   activated companies. Refill from the same ranked supply when more
   qualified companies are needed. End when the qualified target is reached,
   investigation capacity is spent, or ranked supply is exhausted.

Discovered mentions, grouped candidates, and validated ranked candidates are
successive discovery populations. Selected companies are activated for
investigation. Investigated companies appear in the qualification snapshot
set, including companies with insufficient Evidence. Qualified companies
are the subset with a QUALIFIED outcome. The stored Run counter
`companies_found` counts newly created Campaign Target memberships. Use the
results summary for investigated and qualified counts.

## Search, sources, and qualification

### Research source ranking

The graph first tries candidate discovery sources for selected companies.
While criteria remain unresolved, it generates company-specific queries and
then adaptive follow-up queries. Follow-up uses unresolved criteria, prior
query history and available Evidence to seek additional coverage. The graph
can try an alternative search strategy when a criterion remains unresolved.

Each company fetch stage normalizes requested URLs, drops ineligible and
duplicate candidates, and excludes URLs already exhausted by the
investigation. With at least two eligible candidates the dedicated
`research_source_ranking` role receives the full pool, company identity,
Campaign criteria, unresolved criteria and retrieval target. The model uses
the available titles and snippets to order every candidate. The application
requires the exact candidate permutation and uses original eligible order if
the response is invalid or the ranking call fails. Discovery reuse, initial
investigation and follow-up use the same ranking prompt.

| Settings variable                                               | Default | Range | Successful fetches targeted per company and stage |
|-----------------------------------------------------------------|--------:|------:|---------------------------------------------------|
| `COMPANY_RESEARCH_SUCCESSFUL_FETCH_TARGET_PER_COMPANY`          |       5 |  1–20 | Discovery reuse and initial company search        |
| `COMPANY_RESEARCH_FOLLOWUP_SUCCESSFUL_FETCH_TARGET_PER_COMPANY` |       3 |  1–20 | Follow-up search                                  |

The target determines the preferred prefix. Fetches run in bounded waves and
draw from the remaining eligible pool to replace failures. Attempts can
exceed the target and are bounded by that stage's pool. Each candidate is
attempted once per stage. A URL with a timeout, network error, or HTTP 408,
429 or 5xx can be eligible once more if rediscovered in a later stage.
Successful fetches, permanent failures and exhausted retries are excluded
from subsequent selection.

Investigation stops for a company when no criterion remains unresolved,
when an alternative strategy makes no progress on the same unresolved
criteria, or at the configured round limit. Discovery reuse precedes
company-search rounds. `COMPANY_RESEARCH_MAX_INVESTIGATION_ROUNDS` defaults
to 2 and accepts 0–10. The public `.env.example` uses both success-target
names above. Local environment files copied from an older template may
still need the obsolete fetch settings renamed.

### Research qualification

1. **Page attribution.** Before extraction an LLM assesses whether the page
   identifies and substantively covers the target company. External pages
   need a concrete connection to the target, such as an identifying link to
   its official site or an explicit product or corporate relationship. A
   topical result or a similarly named company alone is insufficient. The
   application gates extraction on the model's decision.
2. **Evidence extraction.** The model proposes criterion-relevant claims and
   literal excerpts from the attributed page. The application validates the
   criterion and subject, checks the normalized excerpt against fetched page
   text, and deduplicates Evidence. Source URLs and Evidence IDs make accepted
   records traceable.
3. **Coverage and fact extraction.** Coverage records whether Evidence is
   present for each criterion. That Evidence can still be incomplete,
   conflicting or too weak to decide the criterion. The qualification model
   extracts semantic facts and cites the exact local references (`E1`, `E2`, …)
   assigned to Evidence in that request. Both categorical and employee-count
   assessments return `evidence_refs`. An invalid reference rejects the entire
   response. The extractor resolves valid references to Evidence UUIDs before
   caching facts and recording qualification provenance. Investigation can reuse
   those facts and preserve already resolved criteria.
4. **Deterministic evaluation.** Evaluate validated facts and aggregate
   criterion outcomes. Each configured target market, industry and keyword
   contributes one criterion. A configured minimum and maximum employee
   count contribute separate criteria. All generated criteria must match for
   qualification. The Campaign has no preferred-criterion weights or score
   threshold.

Industry membership can be supported by a company's products, services or
activities. The Campaign description can clarify industry intent. A slash
in a compound industry label does not define an automatic AND or OR. Each
keyword needs support for the requested concept in the company's own activity.
For example, Evidence of Spring Boot alone is insufficient for a separate
Spring keyword.

Categorical facts marked supported yield MATCH. Missing, unknown or
conflicting categorical facts yield UNKNOWN. Size evaluation uses conservative
employee-count bounds. A validated company-wide exact count of 450 matches
a minimum of 100 and a maximum of 500. An approximate count of 450 alone
cannot establish either bound. A regional count can supply a lower bound
without establishing a company-wide upper bound. If decisive size facts
disagree, the evaluator prefers a proven minimum MATCH or maximum MISMATCH
where available. An unresolved size criterion yields UNKNOWN.

| Criterion outcomes                   | Aggregate status        |
|--------------------------------------|-------------------------|
| All MATCH                            | `QUALIFIED`             |
| At least one MISMATCH                | `NOT_QUALIFIED`         |
| No MISMATCH and at least one UNKNOWN | `INSUFFICIENT_EVIDENCE` |

For example, eight matches and two unknowns yield INSUFFICIENT_EVIDENCE.
UNKNOWN leaves the criterion undecided. MISMATCH records a decisive
violation. Both prevent qualification and have different implications for
further investigation.

## Persistence and API

The Campaign owns Runs and reusable Campaign Target memberships. Company
profiles can be shared across Campaigns and Runs. The qualification snapshot
upsert stores one row per Run/company and replaces status and criterion JSON
while retaining row identity and creation time. JSON stores criterion IDs,
criterion and subject, status, Evidence UUIDs, and reason, with optional
top-level provenance.

The worker locks the running execution before result writes. Activated
companies and memberships, Evidence and qualification snapshots have
guarded commit points while the Run is RUNNING. The graph can commit
snapshots at a refill boundary. It commits its final count before the
adapter records terminal execution and business
status. Committed results can survive a later terminal failure. Without an
execution UUID, the direct graph path commits creation of a RUNNING business
Run, stages results, and commits them with direct Run completion.
See [Transaction and persistence boundaries](../workflow-execution.md#transaction-and-persistence-boundaries)
and [Final qualification snapshots](../database-schema.md#final-qualification-snapshots).

Paths below are relative to `/api/v1`.

| Operation                            | Path                                                                  | Response                                                                                         |
|--------------------------------------|-----------------------------------------------------------------------|--------------------------------------------------------------------------------------------------|
| Create, list, read or edit Campaigns | `/campaigns`, `/campaigns/{campaign_id}`                              | 201 on create, 200 on read or edit, with an unpaginated list. Sealed definition edits return 409 |
| Delete an unused Campaign            | `DELETE /campaigns/{campaign_id}`                                     | 204 when allowed. Research execution history conflicts                                           |
| Schedule Research                    | `POST /campaigns/{campaign_id}/research`                              | 202 with Run ID and status                                                                       |
| Read Campaign membership             | `GET /campaigns/{campaign_id}/companies`                              | Unpaginated company array                                                                        |
| Read history                         | `GET /research-runs`                                                  | Unpaginated Run summary array                                                                    |
| Read Run results                     | `GET /research-runs/{run_id}/results`                                 | Run and Campaign summaries and an unpaginated companies array                                    |
| Read company profile or Evidence     | `GET /companies/{company_id}`, `GET /companies/{company_id}/evidence` | Company profile or unpaginated Evidence array                                                    |
| Delete a Run                         | `DELETE /research-runs/{run_id}`                                      | 204 when allowed. Active or referenced Runs conflict                                             |

Results include qualification counts and company status, each criterion's
subject, result and reason, and response Evidence resolved from the stored
IDs. Model assessment and validation override details appear where provenance
is available. Consult the route declarations and
`src/virtual_company/api/models.py` for exact response fields.

## Research-to-Exploration handoff

Exploration Run creation requires one completed Research Run and company
membership in that Run's qualification snapshots. Individual qualification
status does not gate selection. Exploration definition creation has a
separate global qualified-company gate. See
[Research Run selection and company snapshot](exploration.md#research-run-selection-and-company-snapshot).

## Failures and status

The Research Run uses QUEUED, RUNNING, COMPLETED and FAILED. Successful
completion means that the graph terminated normally and can include a target
shortfall or insufficient Evidence. Worker errors and cancellation lead to
FAILED while ownership remains live. Stale reconciliation fails eligible
abandoned execution records. See [Shared workflow lifecycle](../workflow-execution.md#shared-workflow-lifecycle).

## Configuration and diagnostics

Research uses workload roles for Research, Extraction, source ranking and
qualification fact extraction. OpenAI qualification fact extraction selects
`OPENAI_QUALIFICATION_FACT_EXTRACTION_MODEL` directly. Omission uses the
Settings default `gpt-6.1-terra`. The public example explicitly selects
`gpt-6-luna`, and a blank model is invalid for the OpenAI provider. The role
inherits provider selection through Extraction.
See [AI and integrations](../ai-and-integrations.md) and
[Development and operations](../development-and-operations.md#configuration-and-migrations).

Research emits candidate, ranking/fallback, retrieval, Evidence and
qualification activity with Run correlation. Research reports read retained
JSON from both app and worker logs, distinguish reported and estimated
search credits, and include available model usage. Missing retained events
limit historical reconstruction.
See [Operational diagnostics](../workflow-execution.md#operational-diagnostics-and-tests).

## Source map and tests

- Graph, ranking and prompts live under `src/virtual_company/workflows/research/`.
  See `tests/workflows/test_research_workflow.py`.
- Qualification and persistence are in `src/virtual_company/services/research.py`,
  `qualification.py`, `qualification_evidence_extractor.py` and
  `research_results.py`. See `tests/services/test_qualification*.py`.
- API routes are in `src/virtual_company/api/campaigns.py`,
  `research_runs.py` and `research_companies.py`. See
  [Frontend](../frontend.md) for the UI journey.
