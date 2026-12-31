# Frontend Architecture and Journeys

## Stack and instructions

The frontend uses Next.js 16.3.8 App Router, React 19, strict TypeScript,
Tailwind CSS 4 and TanStack Query 5. The [package manifest](../frontend/package.json)
pins the toolchain and lists the component libraries. Follow
[frontend/AGENTS.md](../frontend/AGENTS.md) and consult the installed
Next.js guide before changing frontend code.
[frontend/CLAUDE.md](../frontend/CLAUDE.md) is the frontend instruction alias.

## Routes and feature structure

These are browser pages defined by `page.tsx` under [frontend/src/app](../frontend/src/app).

| Browser route                                                                                                                        | Page                                                                     |
|--------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------|
| `/`                                                                                                                                  | Application home                                                         |
| `/research`                                                                                                                          | Research Campaign list                                                   |
| `/research/campaigns/new`                                                                                                            | Create a Research Campaign                                               |
| `/research/campaigns/[campaignId]`                                                                                                   | Campaign detail, start Research and view its Runs                        |
| `/research/campaigns/[campaignId]/edit`                                                                                              | Edit a Research Campaign                                                 |
| `/research/runs`                                                                                                                     | Research Run history                                                     |
| `/research/[runId]`                                                                                                                  | Research Run status and results                                          |
| `/explorations`                                                                                                                      | Exploration definition list                                              |
| `/explorations/new`                                                                                                                  | Create an Exploration definition                                         |
| `/explorations/[explorationId]`                                                                                                      | Definition, obligations and Run history                                  |
| `/explorations/[explorationId]/edit`                                                                                                 | Edit an Exploration definition                                           |
| `/explorations/[explorationId]/runs/new`                                                                                             | Select a Research Run and companies                                      |
| `/explorations/[explorationId]/runs/[runId]`                                                                                         | Exploration Run status and results                                       |
| `/engagements`                                                                                                                       | Engagement Campaign list                                                 |
| `/engagements/new`                                                                                                                   | Create a Campaign from an eligible Exploration                           |
| `/engagements/[engagementId]`                                                                                                        | Campaign detail, edit/delete actions and Run history                     |
| `/engagements/[engagementId]/runs/new`                                                                                               | Select source Run, company and Hypotheses, then generate Strategies      |
| `/engagements/[engagementId]/runs/[runId]`                                                                                           | Persisted Run status, source context and Strategies                      |
| `/engagements/[engagementId]/runs/[runId]/strategies/[strategyId]`                                                                   | Strategy review, decisions and Contact Discovery history                 |
| `/engagements/[engagementId]/runs/[runId]/strategies/[strategyId]/contact-discovery-runs/[discoveryRunId]`                           | Discovery Run status, Contacts and Outreach Draft history and generation |
| `/engagements/[engagementId]/runs/[runId]/strategies/[strategyId]/contact-discovery-runs/[discoveryRunId]/outreach-drafts/[draftId]` | Read, edit, copy or delete one draft                                     |

Thin page entries delegate to
[feature components and clients](../frontend/src/features). Research,
Exploration and Engagement each own their API modules, query keys and
page components. Shared layout, providers and UI primitives are under
[frontend/src/components](../frontend/src/components). Transport and
server environment schemas are in [frontend/src/lib](../frontend/src/lib).
Shared timestamps use local-time formatting and an em dash for missing
or invalid values. Duration requires usable start and completion values.

## API communication and state

Browser reads and writes use typed feature clients and shared `apiFetch<T>`
through the Next.js `/api/backend/[...path]` route handler. The proxy uses
the server-only `BACKEND_API_URL` and rewrites backend-origin or relative
`Location` headers to the same-origin proxy path. It omits external
locations. FastAPI's generated OpenAPI and
[API response models](../src/virtual_company/api/models.py) own the HTTP
contracts. The direct local API reference is at `http://localhost:8000/docs`.

| Feature      | Backend endpoints under `/api/v1`                                                 | Collection handling                                                                                    |
|--------------|-----------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------|
| Research     | `/campaigns`, `/research-runs`, `/companies`                                      | Campaign and Run histories and the Run's company results use arrays.                                   |
| Exploration  | `/explorations`, with nested Runs and definition-scoped company result endpoints  | Definitions, Runs and Run companies are server pages. Evidence, Facts and Hypotheses are arrays.       |
| Engagement   | `/engagements`, with nested Runs, Strategies, Discovery Runs, Contacts and Drafts | Campaign, Run, Discovery Run and Draft histories are server pages. Strategies and Contacts are arrays. |
| Availability | `/workflows/availability`                                                         | The Exploration and Engagement entry points use shared eligibility state.                              |

See [Research API](workflows/research.md#persistence-and-api),
[Exploration API](workflows/exploration.md#api-and-frontend-results) and
[Engagement API](workflows/engagement-specification.md#engagement-campaign-api)
for exact paths and response boundaries. The proxy allowlists request and
response headers. The feature clients maintain their typed request and
response shapes against those backend contracts.

TanStack Query owns server data and scoped invalidation. Paginated
queries include page size and offset in the key. Form inputs, active tabs
and Contact selection have local state. The shell keeps all three
workflow links visible. Exploration and Engagement creation actions use
the backend availability query and can show loading, ineligible or
unavailable states, with retry for failed availability reads. History
remains accessible independently of creation eligibility.

## Research journey

Create the Campaign and Research Definition at `/research/campaigns/new`.
Supply criteria and the qualified target and investigation cap. On the
Campaign detail page, start Research. The backend seals the definition
and accepts a queued Run. The UI navigates to that Run's results and
polls active status. Campaign history and the Research Runs page link to
persisted results from earlier Runs, including after a reload.

The results page shows Run status and error or empty states, company
results, counts and qualification outcomes. Expand company details to
review criterion statuses, reasons, Evidence excerpts and source links.
Campaign and Run pages surface errors for guarded edits and deletion.
See [Research qualification](workflows/research.md#research-qualification).

## Exploration journey and result presentation

Create a named Exploration definition with Business Context and a
maximum obligation count. The create request generates the shared
obligations. Review them on the definition detail page, including a valid
empty set. Before the first Run, changing the context or obligation limit
regenerates obligations. The definition becomes read-only once it has a Run.

Open the new Run page and choose one completed Research Run, then one or
more companies with snapshots from it. All qualification outcomes can be
selected. **Save for Later** saves a READY Run. **Save & Execute** saves it
then submits a separate execute call. Run detail is accessible from the
definition's Run history and polls active status. If save succeeds and
execution is uncertain, the detail page provides a persisted status
refresh before execution can be attempted again.

Choose a company and inspect Evidence, Facts and Hypotheses. The tabs
page the unpaginated top-level results locally at 50 rows per page, with
independent page state reset on company change. Supporting records stay
linked or nested with the parent result. The page distinguishes loading,
fetch errors, terminal workflow outcomes and empty results. See
[Exploration provenance](workflows/exploration.md#evidence-facts-hypotheses-and-traceability).

## Engagement Strategy journey

Create an Engagement Campaign from an eligible Exploration definition.
The Campaign detail page presents the linked Exploration, Campaign
editing with the association read-only, guarded deletion and Run history.
The new Run form pages eligible completed Exploration Runs and company
observations, and requires one company and at least one of its Hypotheses.
It displays linked Facts and Evidence. Changing the source clears
dependent selections. **Generate Strategies** submits one Target and the
selected Hypothesis IDs and leaves the maximum to the backend setting.
The Run POST creates and schedules Strategy Generation.

Run detail loads persisted source, target, Hypotheses and status, and
fetches the Strategy collection separately. A terminal polling transition
refreshes the collection and Campaign Run history. Strategy detail shows
value proposition, Outreach angle, reasoning, linked Hypotheses and
prioritized Target Roles. Approve or discard a single PROPOSED Strategy.
Decisions are terminal, discard and deletion require confirmation, and
Strategy text has no edit action. Approval does not start Contact
Discovery. The backend also requires usable Target Roles. See
[Strategy review and approval](workflows/engagement-specification.md#strategy-review-and-approval).

## Contact Discovery journey

An approved Strategy shows the **Create Contact Discovery Run** action.
Usable Target Roles are checked by the backend on create and execute.
A successful create opens a persisted, unscheduled QUEUED Run. Its **Execute** action submits registration separately.
The detail page uses
the nullable execution ID to distinguish unscheduled from scheduled
QUEUED state. It polls registered QUEUED and RUNNING Runs and stops on a
detail error or terminal state. The terminal transition refreshes the
scoped Contacts and Discovery history. Revisiting a Run through its
Strategy's paginated history reads persisted state.

Contact cards follow the API's run-scoped persisted ranking order. They
show names, company and title when available, verification status, discovery
context and supporting source links and descriptions. Email and LinkedIn
attribution are optional. PARTIALLY_VERIFIED indicates grounding and
attribution checks. It does not guarantee current employment, unique
identity or deliverability. Choose individual Contacts, **Select All**,
or clear selection for Outreach under a completed Run and approved Strategy.
See the [Contact Discovery contract](workflows/engagement-specification.md#contact-discovery).

## Outreach journey

Choose Contacts, an EMAIL or LINKEDIN format and an INITIAL or FOLLOW_UP
type. The form offers both formats independently of attributed contact
channels. **Generate Outreach** starts a request-scoped batch with a
3,600-second client timeout. The backend enforces the batch size and
saves successful drafts individually. The UI shows pending state and
guards overlapping submissions from that form.

For contextual FOLLOW_UP, the backend requires a saved INITIAL for the
exact persisted Contact and exact channel in the same Discovery Run.
It uses the latest-created match, with descending draft ID as the tie
breaker, and reads its current saved subject and body. Edits leave the
created ordering intact. The form has no INITIAL selector. A missing
match produces `missing_initial_draft` for that Contact before generation.
Eligible Contacts continue. The persisted INITIAL supplies draft context
with no implication that it was sent. See
[Initial Outreach Generation](workflows/engagement-specification.md#initial-outreach-generation)
and [Contextual Follow-up Generation](workflows/engagement-specification.md#contextual-follow-up-generation).

The generation response can succeed at HTTP level with mixed results or
zero generated drafts. The UI displays requested, generated and failed
counts and lists each failed Contact with its safe message and category.
It clears Contact selection, resets draft history to the first page and
refreshes it. Generated drafts are visible in the persisted history table. **Select failed contacts for another
generation** selects the failed
Contacts. Submitting again is a separate human action.

Open a draft from paginated history to read or edit its body and, for
Email, subject. Copy the subject or body through the browser clipboard,
or confirm deletion. Saving, copying and deleting are draft interactions.
Actual message delivery occurs outside the application.

## Errors and recovery

- Read errors show messages and retry controls on the relevant pages. The
  shared query client allows one read retry by default. Mutation failures
  can preserve form inputs and surface validation or state conflicts.
  A scoped missing resource may return 404 and a guarded state change may
  return 409. Workflow failures are persisted Run outcomes.
- After an ambiguous Contact Discovery execute response, refresh persisted
  state successfully before the UI allows another eligible attempt.
  Exploration similarly exposes status refresh after an uncertain execute.
  A registered or terminal Run retains its own lifecycle.
- A rejected Outreach request (such as 409 or 422) preserves Contact
  selection so the operator can correct it. For a transport failure or 5xx,
  the UI invalidates draft history and advises inspecting it before
  another submission. Individual commits may already exist even if the
  response was lost. The user decides whether to submit again. There is
  no automatic generation retry or deduplication across submissions.

## Development and testing

Use `make frontend-install` and `make frontend-dev` from the repository
root after preparing the [native frontend environment](development-and-operations.md#development-setup).
The Make targets invoke Corepack with the pinned pnpm. The frontend
manifest defines lint, format, Vitest, Playwright and standalone build
commands. Unit and component tests live under `frontend/src/`, including
route tests. Browser tests live in [frontend/tests/e2e](../frontend/tests/e2e).
See [testing and coverage](development-and-operations.md#testing-and-coverage)
for Make targets and browser setup.
