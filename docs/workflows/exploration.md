# Exploration Workflow

## Purpose and definition

Exploration investigates selected Research companies against questions derived
from a Business Context. The context describes the business decision,
objective, capabilities or constraints. A definition stores that context,
a descriptive name and system-generated Research Obligations. The application
uses `max_obligations` to bound generation (default 10, range 1–20). A valid
generation can yield no obligations. Every selected company uses the same
obligations.

Creating a definition requires at least one QUALIFIED company snapshot in any
COMPLETED Research Run. The application checks availability before calling
the obligation provider, returns 422 when ineligible and closes the read
transaction before generation. A short write transaction saves the definition
and its obligations. Before a Run exists, Business Context and the limit can
be changed with regenerated obligations. Once a Run exists, the definition name and generation inputs are fixed.
The definition has no mandatory Research Campaign association. The creation gate does not restrict existing history.

## Research Run selection and company snapshot

Run creation selects one COMPLETED Research Run and one or more companies
present in its persisted qualification snapshots. A selected company can be
QUALIFIED, NOT_QUALIFIED or INSUFFICIENT_EVIDENCE. The qualified-company
requirement applies globally to definition creation. Selection for a
particular Run is validated by source Run status and company membership.

The service atomically saves a READY Exploration Run and its
`exploration_company` links to Research company records. The Run references
its definition and source Research Run. Obligations belong to the definition.
The UI's **Save for Later** leaves the Run READY. **Save & Execute** saves it
and submits the separate execution request. An ambiguous response calls for a
persisted status refresh. See [Workflow execution](../workflow-execution.md).

## Run lifecycle and graph

1. Load the Run, selected companies, definition and obligations, and verify
   the execution belongs to the Run.
2. For each company and obligation, generate up to five search queries,
   search, rank and fetch candidates, and extract and persist Evidence
   when available. Skip branches advance if a stage yields no usable result.
3. After the obligations for one company, load its persisted Evidence,
   extract and persist Facts, then load its Facts to generate and persist
   Hypotheses. Advance to the next company.
4. Finalize the graph outcome. The worker adapter records business and
   shared execution status.

READY is the saved selection. QUEUED and RUNNING reflect registration and
worker claim. Finalization returns PARTIAL if a recoverable non-fetch
processing failure was recorded or completed company-obligation pairs do not
equal the number of selected companies times the number of obligations.
Individual fetch failures are counted separately. They can coexist with
COMPLETED when pair processing finishes and no other processing failure
was recorded. Empty obligations and successful skip paths can also produce
a completed Run without Evidence or Hypotheses. Fatal provider, execution
or persistence errors lead to FAILED. Worker cancellation can record
CANCELLED while ownership is live. Loss of ownership prevents further
guarded writes and terminal updates by that worker.

Evidence, Facts and Hypotheses are persisted at separate graph stages in
write transactions. Those transactions check and lock live execution
ownership before persisting. Committed results can outlast later failure.
See [Transaction and persistence boundaries](../workflow-execution.md#transaction-and-persistence-boundaries).

### Source selection and backfill

Query generation and search are scoped to one company and obligation. The
search batch retains which query returned each result, including cross-query
duplicates and the provider's URL, title and snippet. The fetch stage builds
an ordered pool of distinct normalized **requested URLs**, keeping the first
result for ranking while preserving all query/result associations.

#### Exploration source ranking

When the requested-URL pool exceeds the successful-fetch limit, one
structured `exploration_source_ranking` call orders the full pool using the
selected company, Business Context, obligation and search metadata. The
application requires every candidate reference exactly once. A missing
ranking provider, timeout, provider failure or invalid response uses the
original deduplicated order. Ranking fallback is diagnostic and does not
count as a processing failure. Ranking is skipped when the pool fits the
limit.

`EXPLORATION_MAX_SELECTED_SOURCES_PER_OBLIGATION` defaults to 15 and
accepts positive integers. `EXPLORATION_SOURCE_RANKING_TIMEOUT_SECONDS`
defaults to 60 and accepts values greater than zero through 300 seconds.
Fetches fill successful slots per company and obligation, backfilling
unsuccessful requests from the remaining ordered pool. Each requested
candidate is attempted at most once in the stage. Waves are bounded by
fetch concurrency and the number of remaining successful slots.

The fetch result preserves its requested URL and any final URL reached by
redirect. Extraction groups successful associations by normalized page URL,
which the HTTPX fetcher supplies as the requested URL. Different requested
URLs can redirect to the same final page and still consume separate slots and
extraction calls. Saved Evidence uses the final source URL where available
and preserves a separate requested URL when different.

## Evidence, Facts, Hypotheses, and traceability

The selected company is the subject. The obligation defines the question
and Business Context explains the objective. A third-party page can supply
Evidence when its content directly concerns the selected company and
obligation. The prompt asks the model to omit topical mentions,
wrong-company claims and ambiguous attribution. The application checks
shape, length, duplication and that the normalized supporting excerpt
appears in the fetched page. Semantic attribution and whether the excerpt
supports the claim remain model judgments. Persistence checks that the
selected-company link and obligation belong to the same definition.

- **Evidence** records a claim, excerpt and source for one selected company
  and one obligation. Queries, result snippets and full fetched pages are
  transient.
- **Facts** normalize supported company statements. Extraction chunks the
  company's Evidence by row and character limits. A Fact references one
  or more supporting Evidence records through `exploration_fact_evidence`.
  Persistence checks those references belong to the same selected company.
- **Hypotheses** are interpretations framed by Business Context and
  grounded in company Facts. Generation bounds serialized context and
  hypothesis count. Each accepted Hypothesis references one or more
  same-company Facts through `exploration_hypothesis_fact`. Readers can
  follow those links through to Evidence and its source, then assess the
  interpretation in context.

The graph accepts empty Evidence, Fact or Hypothesis results. See
[Database schema](../database-schema.md#exploration-entities).

## API and frontend results

Paths below are relative to `/api/v1/explorations`.

| Operation                              | Path                                                                                                                 | Response                                                                                 |
|----------------------------------------|----------------------------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| Create or browse definitions           | Collection root POST or GET                                                                                          | 201 definition or paginated collection                                                   |
| Edit or delete a definition            | `PATCH /{exploration_id}`, `DELETE /{exploration_id}`                                                                | Updated definition or 204 when allowed. Run history protects against changes or deletion |
| Read one definition or its obligations | `GET /{exploration_id}`, `GET /{exploration_id}/obligations`                                                         | Definition or obligation array                                                           |
| Save or list Runs                      | `POST /{exploration_id}/runs`, `GET /{exploration_id}/runs`                                                          | 201 READY Run or paginated history                                                       |
| Schedule a READY Run                   | `POST /{exploration_id}/runs/{run_id}/execute`                                                                       | 202 queued status                                                                        |
| Read Run or selected companies         | `GET /{exploration_id}/runs/{run_id}`, `GET /{exploration_id}/runs/{run_id}/companies`                               | Run status or paginated company collection                                               |
| Read company results                   | `GET /{exploration_id}/companies/{company_link_id}/evidence`, `/facts`, or `/hypotheses` under the same company link | Unpaginated arrays with nested support where applicable                                  |

Definition, Run and Run-company pages return `{items,total,limit,offset}`
(default limit 50, maximum 100). Run history is ordered by
`created_at DESC, id DESC`. On these collections
`eligible_for_engagement=true` identifies definitions and completed Runs
with a company that has a persisted Hypothesis, and companies with a
Hypothesis within a completed Run. Eligibility is applied before paging.
Run summaries include Research Run and source Campaign information.
Eligible company results include `selectable_hypothesis_count`.

Missing resources yield 404. For Run creation, a non-completed Research Run
conflicts (409), and invalid company selection can yield 400. Scheduling
requires READY (409 otherwise). The frontend polls Run status and paginates
the top-level Evidence, Fact and Hypothesis arrays client-side, with nested
support attached to each row. See [Frontend](../frontend.md).

## Quality and known limits

Public-source coverage, page availability and company attribution can vary.
COMPLETED establishes the execution outcome. It does not certify every
source or claim. The event `exploration_source_ranking_completed`
distinguishes ranked, skipped and fallback paths. Fetch diagnostics count
attempted candidates, admitted successes and backfill. Extraction and
finalization emit processing counts. Availability depends on capture and
retention. See [AI and integrations](../ai-and-integrations.md#observability-and-usage)
and [Development and operations](../development-and-operations.md#configuration-and-migrations)
for roles, limits and diagnostics.

## Source map and tests

- Definition, execution and HTTP are in `src/virtual_company/services/exploration.py`
  and `src/virtual_company/api/explorations.py`. See
  `tests/api/test_exploration_run_routes.py`.
- Graph and prompts are in `src/virtual_company/workflows/exploration/`.
  See `tests/workflows/exploration/test_graph.py`.
- Retrieval and results are in the `exploration_*` service and repository
  modules. See `tests/services/test_exploration_fetch.py`,
  `test_exploration_evidence_extractor.py` and related persistence tests.
