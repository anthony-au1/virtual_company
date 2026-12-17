# Frontend Architecture and Journeys

## Stack and instructions

The frontend uses Next.js 16.3.8 App Router, React 19.3.0, TypeScript,
Tailwind CSS 4.3.3, and TanStack Query 5.104.x (as pinned/ranged in
`frontend/package.json`), plus the component libraries/configuration listed
there. Preserve [`frontend/AGENTS.md`](../frontend/AGENTS.md):
this installed Next version may differ from general training knowledge, so
consult the installed framework guide before frontend code changes.
`frontend/CLAUDE.md` aliases `@AGENTS.md`.

## Routes and feature structure

App Router files in `frontend/src/app/` are thin route entry points:

| Route                                                              | Purpose                                             |
|--------------------------------------------------------------------|-----------------------------------------------------|
| `/`                                                                | Application home.                                   |
| `/research`                                                        | Research navigation/section.                        |
| `/research/campaigns/new`                                          | Research Campaign creation.                         |
| `/research/campaigns/[campaignId]`                                 | Campaign details and Research Run history/start.    |
| `/research/campaigns/[campaignId]/edit`                            | Research Campaign editing.                          |
| `/research/runs`                                                   | Research Run listing.                               |
| `/research/[runId]`                                                | Research results.                                   |
| `/explorations`                                                    | Exploration definitions and run history.            |
| `/explorations/new`                                                | New Exploration definition.                         |
| `/explorations/[explorationId]`                                    | Exploration definition and run history.             |
| `/explorations/[explorationId]/edit`                               | Edit an Exploration definition.                     |
| `/explorations/[explorationId]/runs/new`                           | Select a ResearchRun and companies for a new run.   |
| `/explorations/[explorationId]/runs/[runId]`                       | Run status and results.                             |
| `/engagements`                                                     | Paginated Engagement Campaign history.              |
| `/engagements/new`                                                 | Create a Campaign from eligible Explorations.       |
| `/engagements/[engagementId]`                                      | Campaign details, edit/delete, and Run history.     |
| `/engagements/[engagementId]/runs/new`                             | Select source Run, one company, and Hypotheses.     |
| `/engagements/[engagementId]/runs/[runId]`                         | Persisted Run status, Strategies, and Run deletion. |
| `/engagements/[engagementId]/runs/[runId]/strategies/[strategyId]` | Strategy details and lifecycle management.          |

Feature-owned code is in `frontend/src/features/research/` and
`frontend/src/features/exploration/`, each with API clients, query keys, and
components. Shared shell/providers and UI primitives are under
`frontend/src/components/`; transport and environment parsing are under
`frontend/src/lib/`.

The Campaign list is the Research landing page at `/research`. Campaign create,
detail, and edit routes are nested below `/research/campaigns/`. The backend
Campaign API remains under `/api/v1/campaigns`.

Engagement uses a feature-owned typed API client, page-scoped React Query keys,
and the canonical route hierarchy under `frontend/src/app/engagements/`.
Campaign history, creation, detail/edit/delete, Run history/creation and
details, generated Strategy listing and details, and Strategy lifecycle and
deletion actions are implemented. Strategy details include paginated Contact
Discovery history. Approved Strategies can create a persisted Contact
Discovery Run, then explicitly execute it. The nested Run details page shows
persisted execution state and discovered contacts with source links. It also
supports contact selection and synchronous Outreach generation, paginated Draft
history, and persisted Draft editing and deletion.

The Exploration collection client uses the backend `items/total/limit/offset`
envelope. Its `eligible_for_engagement` option applies the backend's persisted
completed-Run/company/Hypothesis predicate. Engagement Campaign collection
responses include the Exploration reference and Run count, avoiding per-row
detail requests.

The typed Exploration client exposes paginated eligible Run and company
selection methods. Engagement Campaign and Run histories use the canonical
`items/total/limit/offset` contracts. The Run creation page selects one
eligible source Run, one eligible company and one or more persisted Hypotheses;
it displays their linked Facts and Evidence before submission. The
`Generate Strategies` action sends one target and selected hypothesis IDs to
the existing Run POST, which creates the Run and queues Strategy Generation.
The client omits `max_strategies` so the backend setting remains authoritative.
Run details load persisted source, target, Hypothesis, status and timestamp
data directly from the detail endpoint, including on refresh or direct URL
access; no browser storage or per-row follow-up request is used.
The Run Details page loads its Strategy collection with one nested collection
request and refreshes it when Run polling observes a terminal transition; it
does not poll the Strategy collection. Run detail polling continues while the
Run is nonterminal. A terminal transition invalidates only that Campaign's Run
history. Strategy details load from the nested persisted endpoint. PROPOSED
Strategies can be approved or discarded; discard and deletion require
confirmation. Strategy approval does not create or execute Contact Discovery.
Run and Strategy deletion confirmations preserve
backend dependency guards and display HTTP 409 conflicts; successful deletes
refresh affected Campaign, Run, and Strategy queries and navigate to the parent.

Contact Discovery history is paginated using the backend's newest-first
summaries and remains available for Strategies in every status. Creation is
shown only for APPROVED Strategies and execution is a separate explicit action.
The Run detail response includes the nullable persisted Workflow Execution ID;
the Execute action is available only for an approved Strategy's queued Run with
no registered execution. The details route loads the persisted Run, parents,
and contacts on direct navigation or refresh; it never starts discovery as a
side effect. It polls only registered queued or running executions and stops
for unscheduled queued Runs, detail errors, and terminal states. After an
ambiguous execute response, a successful manual refresh reconciles persisted
state before another attempt can be enabled. A terminal transition refreshes
the scoped contacts and Strategy's history queries. Discovery configuration
is displayed from persisted Strategy target roles because the create endpoint
has no additional configuration fields. Contact evidence uses the API's
discovery context and source URL descriptions.

## API communication and state

Browser requests go through the same-origin `/api/backend` proxy configured by
the frontend; server-only `BACKEND_API_URL` points to FastAPI. Shared
`apiFetch<T>` handles transport, while feature API modules map typed response
shapes. Backend Pydantic DTO/OpenAPI contracts are the source of truth; avoid
manually diverging large result types. TanStack Query stores result/status
queries, polls active runs, and invalidates relevant state after mutations.
The proxy rewrites backend-relative and backend-origin `Location` headers to
same-origin `/api/backend` paths and omits locations on unrelated origins.
Other response headers remain allowlisted.
Transient form inputs remain component state where appropriate.

### Workflow availability and Engagement

The Research, Exploration, and Engagement listing pages share a consistent
Campaign header and empty state. The sidebar links to all three workflows
without consulting creation eligibility, so historical records remain
navigable even when the availability API fails. The Exploration and Engagement
listing pages read `/api/v1/workflows/availability` through the shared TanStack
Query and disable their visible Create Campaign action while eligibility is
loading, unavailable, or unknown after an API error. Their informational
banners distinguish those states and allow retry after an error. The backend
evaluates completed, qualified Research results and completed Exploration
runs with at least one company containing a hypothesis using two `EXISTS`
predicates in one request behind the workflow availability service. Research
Campaign creation remains available normally. The backend remains authoritative
for all creation validation.

Engagement API types mirror `src/virtual_company/api/models.py`; API methods
preserve the nested `/api/v1/engagements/{engagement_id}/runs/...` hierarchy.
Engagement Run creation queues strategy generation as part of the existing
POST; Contact Discovery has separate create and execute calls. Outreach draft
generation is synchronous and uses a 3,600-second client abort bound. This
covers the supported maximum provider work of 10 contacts at concurrency 1
and 300 seconds per contact (50 minutes), plus a 10-minute allowance for
validation, persistence, and response transit. The shared API client does not
retry; draft generation is not invoked by data fetching.

Campaign and Run collections use server pagination and include the page size
and offset in their query keys. Eligible Exploration Runs and companies use
the same page-scoped keys as the Exploration feature. Changing a source Run
clears the selected company, Hypotheses, and dependent company page; changing
the company clears Hypothesis selection and support data. Supporting
Hypotheses, Facts, and Evidence are fetched only after selecting one company.
Campaign editing keeps the Exploration association read-only. Campaign
deletion is confirmed and remains guarded when Runs exist.

Phase 8B.3 implements Campaign and Run creation and persisted Run details.
Phase 8C adds Strategy review, details, approval/discard/deletion, and guarded
Run deletion. Phase 8D adds Contact Discovery history, explicit Run creation
and execution, and persisted Run/contact details. Phase 8E adds explicit
contact selection, synchronous Draft generation, paginated Draft history, and
Draft viewing, editing, copying, and deletion. Generation is enabled only for
contacts under a completed Discovery Run and approved Strategy. The existing
API request timeout is 3,600 seconds. Generation errors refresh persisted Draft
history because a timeout can occur after independent Drafts were committed.
Draft CRUD never sends messages or invokes a generation provider.

Shared timestamps use `formatDate` in the local timezone, preserve source
timestamps, and show missing or invalid values as an em dash. `formatDuration`
uses only execution start and completion timestamps and returns no duration
when either is missing or the interval is inconsistent. Historical lists
should order newest first with a deterministic ID tie-breaker.

## Research journey

Campaign pages create/edit configuration and start a run. Campaign/run lists
refresh while any run is nonterminal. Research result page retrieves a run's
result response, presents qualification and criterion details with evidence
references, and exposes status/error/empty states. See
`frontend/src/features/research/components/campaigns/`, `runs/`, `results/`,
`frontend/src/features/research/api/`, and backend
`src/virtual_company/api/campaigns.py` and `research_runs.py`.

## Exploration journey and result presentation

Exploration pages create/edit named definitions and show runs. New Run UI
selects a ResearchRun and its eligible companies, saves the run READY, and can
call execute for Save & Execute. Run details poll status at a 2.5-second
interval while nonterminal (see
`exploration-run-details-page.tsx`), present Evidence/Facts/Hypotheses tabs,
and preserve nested supporting Evidence/Facts under their parent rows.

The result component applies client-side pagination with a page size of 50
top-level Evidence, Facts, or Hypotheses. Each tab has independent page state;
company changes reset it. Nested support records remain nested and are not
counted as independent top-level page items. Check current component tests when
changing these behaviors. Result arrays are fetched as API responses and then
paginated in the browser; this is not server-side pagination.

Status/query loading, initial errors, execution handoff uncertainty, terminal
status, and manual refresh are handled in the detail component. Results can be
empty for a completed run because graph branches may skip unavailable search,
fetch, or extraction outputs. Consult the component rather than assuming an
empty result is necessarily a transport failure.

## Testing

- Vitest unit/component tests live alongside source as `*.test.ts`/`*.test.tsx`
  under `frontend/src/`.
- Playwright E2E tests are in `frontend/tests/e2e/` and configuration is in the
  frontend root.
- Route tests include `frontend/src/app/routes.test.ts`.
- `frontend/AGENTS.md` and [Development and operations](development-and-operations.md)
  describe project-specific verification commands.

