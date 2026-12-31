# Database Schema

## Standard timestamps and database initialization

Every application-owned table, including association tables, has
`created_at` and `updated_at` as `TIMESTAMPTZ NOT NULL DEFAULT now()`. ORM
updates use SQLAlchemy `onupdate`; explicit Core, bulk, and UPSERT write paths
set `updated_at` directly. Arbitrary SQL writers must maintain `updated_at`
themselves because no PostgreSQL trigger is installed.

The ORM in `src/virtual_company/db/models.py` and the initial revision in
`alembic/versions/0001_initial_schema.py` define the source schema. During
pre-release development, approved schema changes may be incorporated into
that baseline. After the first release the intended path is incremental
Alembic migrations. Fresh initialization runs `alembic upgrade head`. Backup
restoration is separate: PostgreSQL restores the archive's schema and data
without applying migrations or adapting historical columns, defaults,
constraints, values or Alembic metadata. Only backups made from a schema
compatible with the current application are supported; historical incompatible
backups are intentionally unsupported.

## Research entities

These tables persist entities owned by the Research workflow.
Research-scoped table names are created directly by the project's initial schema.

A Campaign is a reusable research configuration. `sealed_at` records that its
Research Definition became immutable when the first Research Run was created.
Each Research Run belongs to one Campaign. Campaign Target rows associate
reusable Research Company profiles with Campaigns across Runs. A per-Run
qualification snapshot identifies the company investigated in that Run.

Table: campaign

| Column                      | PostgreSQL type | Nullable | Description                                        |
|-----------------------------|-----------------|---------:|----------------------------------------------------|
| `id`                        | `UUID`          |       NO | unique ID campaign                                 |
| `name`                      | `VARCHAR(255)`  |       NO | name                                               |
| `description`               | `TEXT`          |      YES | detailed description                               |
| `target_market`             | `VARCHAR(255)`  |      YES | geographical market                                |
| `industry`                  | `VARCHAR(255)`  |      YES | targeted industry                                  |
| `keywords`                  | `JSONB`         |       NO | company concepts/signals used as campaign criteria |
| `company_size`              | `JSONB`         |      YES | optional direct integer min/max employee bounds    |
| `max_companies_to_research` | `INTEGER`       |       NO | campaign research cap; at least `target_count`     |
| `target_count`              | `INTEGER`       |       NO | desired eventual qualified-target count            |
| `created_at`                | `TIMESTAMPTZ`   |       NO | created date                                       |
| `updated_at`                | `TIMESTAMPTZ`   |       NO | last change date                                   |
| `sealed_at`                 | `TIMESTAMPTZ`   |      YES | first Run creation seals the definition            |

Indexes:

- PK (id)

Table: research_company

| Column            | PostgreSQL type | Nullable | Description          |
|-------------------|-----------------|---------:|----------------------|
| `id`              | `UUID`          |       NO | Internal ID          |
| `name`            | `VARCHAR(500)`  |       NO | company name         |
| `website`         | `VARCHAR(1000)` |      YES | web site             |
| `domain`          | `VARCHAR(255)`  |      YES | web domain           |
| `industry`        | `VARCHAR(255)`  |      YES | targeted industry    |
| `country`         | `VARCHAR(100)`  |      YES | country              |
| `state`           | `VARCHAR(255)`  |      YES | state                |
| `city`            | `VARCHAR(255)`  |      YES | city                 |
| `employee_number` | `INTEGER`       |      YES | number of employees  |
| `created_at`      | `TIMESTAMPTZ`   |       NO | company created date |
| `updated_at`      | `TIMESTAMPTZ`   |       NO | company updated date |

Indexes:

- PK (id)

Table: `campaign_target`

| Column        | PostgreSQL type | Nullable | Description                                                    |
|---------------|-----------------|---------:|----------------------------------------------------------------|
| `campaign_id` | UUID            |       NO | Campaign reference and primary-key component                   |
| `company_id`  | UUID            |       NO | ResearchCompany reference and primary-key component            |
| `score`       | NUMERIC         |      YES | Optional score                                                 |
| `status`      | VARCHAR         |      YES | Nullable unconstrained string; no DB enum/check defines values |
| `created_at`  | TIMESTAMPTZ     |       NO | Creation time; server default `now()`                          |
| `updated_at`  | TIMESTAMPTZ     |       NO | Last update time; server default `now()`                       |

Constraints:

- PK `campaign_target_pkey` (`campaign_id`, `company_id`)
- FK `campaign_target_campaign_id_fkey` (`campaign_id`) -> campaign (`id`)
- FK `campaign_target_research_company_id_fkey` (`company_id`) -> research_company (`id`)

Table: research_evidence

| Column            | PostgreSQL type | Nullable | Description                                     |
|-------------------|-----------------|---------:|-------------------------------------------------|
| `id`              | UUID            |       NO | Internal ID                                     |
| `company_id`      | UUID            |       NO | company                                         |
| `research_run_id` | UUID            |      YES | research execution that extracted this evidence |
| `criterion`       | VARCHAR(50)     |      YES | campaign criterion supported                    |
| `subject`         | VARCHAR(500)    |      YES | criterion value or subject                      |
| `claim`           | TEXT            |       NO | claim                                           |
| `evidence_text`   | TEXT            |       NO | evidence confirmation                           |
| `source_url`      | TEXT            |       NO | information source                              |
| `source_title`    | VARCHAR(500)    |      YES | source title                                    |
| `source_type`     | VARCHAR(50)     |      YES | careers/blog/news/etc                           |
| `confidence`      | NUMERIC(4,3)    |      YES | agent confidence                                |
| `observed_at`     | TIMESTAMPTZ     |       NO | when information was found                      |
| `created_at`      | TIMESTAMPTZ     |       NO | when evidence was saved                         |
| `updated_at`      | TIMESTAMPTZ     |       NO | last update time                                |

Indexes:

- PK (id)
- `ix_research_evidence_research_run_id` (research_run_id)
- FK (company_id) -> research_company (id)
- FK (research_run_id) -> research_run (id)

Table: research_run

| Column            | PostgreSQL type | Nullable | Description                                  |
|-------------------|-----------------|---------:|----------------------------------------------|
| `id`              | UUID            |       NO | ID execution                                 |
| `campaign_id`     | UUID            |       NO | campaign                                     |
| `status`          | VARCHAR(30)     |       NO | Application lifecycle string                 |
| `started_at`      | TIMESTAMPTZ     |       NO | creation time until worker claim replaces it |
| `completed_at`    | TIMESTAMPTZ     |      YES | terminal completion time, including failure  |
| `error`           | TEXT            |      YES | error text                                   |
| `companies_found` | INTEGER         |       NO | new Campaign Target memberships              |
| `created_at`      | TIMESTAMPTZ     |       NO | Run record creation time                     |
| `updated_at`      | TIMESTAMPTZ     |       NO | Last update time                             |

Current code uses these business-run values:

- QUEUED
- RUNNING
- COMPLETED
- FAILED

The column is a non-null `VARCHAR(30)`; the source model/migration do not
enforce these values with a database CHECK constraint. Workflow execution has
its own status column and CHECK constraint.

Indexes:

- PK (id)
- FK (campaign_id) -> campaign (id)

## Final qualification snapshots

Table: `research_company_qualification`

| Column             | PostgreSQL type | Nullable | Description                                     |
|--------------------|-----------------|----------|-------------------------------------------------|
| `id`               | UUID            | NO       | Snapshot ID                                     |
| `research_run_id`  | UUID            | NO       | FK to research_run(id)                          |
| `campaign_id`      | UUID            | NO       | FK to campaign(id)                              |
| `company_id`       | UUID            | NO       | FK to research_company(id)                      |
| `status`           | VARCHAR(30)     | NO       | QUALIFIED, NOT_QUALIFIED, INSUFFICIENT_EVIDENCE |
| `criteria_results` | JSONB           | NO       | Object containing a criteria array              |
| `created_at`       | TIMESTAMPTZ     | NO       | Database timestamp, default now()               |
| `updated_at`       | TIMESTAMPTZ     | NO       | Last update timestamp, default now()            |

Constraints:

- PK `research_company_qualification_pkey` (`id`)
- FK `research_company_qualification_research_run_id_fkey` (`research_run_id`) -> research_run (`id`)
- FK `research_company_qualification_campaign_id_fkey` (`campaign_id`) -> campaign (`id`)
- FK `research_company_qualification_research_company_id_fkey` (`company_id`) -> research_company (`id`)
- Unique constraint `uq_research_company_qualification_run_company` on
  `(research_run_id, company_id)`, also supporting lookups by run.

The JSON object stores a `criteria` array with `criterion_id`, `criterion`,
`subject`, `status`, `evidence_ids` (UUID strings), and `reason`. Optional
top-level `provenance` supports model assessment and validation explanations.
Evidence content remains in `research_evidence`. The upsert replaces status
and JSON, preserving snapshot ID and creation time. Refill can persist the
current result set before selecting the next company batch. The schema has no
separate per-round snapshot history.

Worker writes lock the running execution and commit snapshots separately
from the final count and adapter terminal transition. In the direct graph
path snapshots are staged and commit with direct Run completion. See
[Research persistence and API](workflows/research.md#persistence-and-api).

## Exploration entities

These tables describe the implemented Exploration domain and its provenance
model. The application supports CRUD, obligation generation/regeneration,
lifecycle restrictions, selected-company snapshots, and queued Company ×
Obligation LangGraph execution that collects Evidence and derives Facts and
Hypotheses. Database constraints and application-level checks are distinguished
below; see `src/virtual_company/workflows/exploration/` and
`src/virtual_company/services/exploration*.py`.

The API lifecycle is Exploration → choose one ResearchRun → choose one or more
companies from that run → `POST /api/v1/explorations/{exploration_id}/runs` →
ExplorationRun plus ExplorationCompany references. Every selected company must
have a persisted `ResearchCompanyQualification` row for the chosen ResearchRun;
qualification status does not gate eligibility. One Exploration can have
multiple ExplorationRuns, and each may refer to a different ResearchRun. A
ResearchRun may be reused. Run creation saves a READY run and does not execute
Exploration research.
The execute endpoint queues an eligible run for Taskiq and returns immediately;
existing status and result endpoints remain the business-facing contract.
`GET /api/v1/explorations/{exploration_id}/runs` returns compact run summaries
with Campaign name and selected-company count for Exploration Detail.

```text
Business Context
      ↓
Obligation
      ↓
Evidence
      ↓
Fact
      ↓
Hypothesis
```

`business_context` is free text describing the user's business goal, decision,
problem, context, capabilities, and constraints for which investigating
companies selected from existing Research results may provide useful evidence.
It may directly concern those companies or describe a broader business question
that their investigation can help answer. Exploration remains company-focused:
it is not generic market, geographic, regulatory, labour-market, or technology
research. When the context cannot meaningfully support company-applicable
obligations, a valid empty obligation set may be generated.

An Exploration Obligation is a reusable question or condition to establish about
each selected company in order to address the Business Context. The obligation
set is shared across the selected company set and is generated without company
names. Obligations remain system-managed. Exploration execution uses Evidence
to support Facts and derives Hypotheses from Facts.

Table: `exploration`

Represents an Exploration definition and its high-level business context.
Exploration definitions do not have an execution status; each Exploration Run
stores its own lifecycle status.

| Column             | PostgreSQL type | Nullable | Description                                                 |
|--------------------|-----------------|---------:|-------------------------------------------------------------|
| `id`               | UUID            |       NO | Exploration ID                                              |
| `name`             | VARCHAR(255)    |       NO | User-assigned Exploration name                              |
| `business_context` | TEXT            |       NO | Purpose/context guiding investigation of Research companies |
| `max_obligations`  | INTEGER         |       NO | Maximum system-derived obligation count; default `10`, 1–20 |
| `created_at`       | TIMESTAMPTZ     |       NO | Creation time                                               |
| `updated_at`       | TIMESTAMPTZ     |       NO | Last update time                                            |

Constraints:

- PK (`id`)
- CHECK (`max_obligations` >= 1 AND `max_obligations` <= 20)

`max_obligations` is an upper bound, not an exact requested count. For example,
`10` means at most 10 obligations may be derived; the eventual count may be
anywhere from zero through 10, including zero when no meaningful
company-applicable obligations can be derived.

Currently, when an Exploration is created, the system generates its obligation
set from `business_context` and `max_obligations`. A successful empty result is valid
and creates no obligation rows. If generation fails, creation fails without
persisting an Exploration. Before the first Exploration run, changing either
generation input regenerates and replaces the complete obligation set in the
same transaction as the input update. A failed generation or persistence
operation leaves the previous inputs and obligations intact. The Exploration
name identifies the definition but does not affect obligation generation. Once
any run exists, the name, `business_context`, and `max_obligations` are immutable.
Run-start behavior must establish this lifecycle boundary under the parent
Exploration row lock, shared with PATCH and DELETE, so start, input updates, and
deletion cannot race. PATCH requests that repeat the current values are no-ops and do not regenerate
obligations. The generated obligation order is not a guaranteed domain
property.

An Exploration may be permanently deleted when it has neither Exploration Runs
nor Engagement Campaigns. The deletion also removes its generated obligations.
The service checks both dependencies before deletion, and the Engagement
Campaign foreign key restricts deletion of the source Exploration.

Indexes:

- PK (`id`)

Table: `exploration_obligation`

Represents a reusable question or condition to establish about each selected
Research company to address the Exploration Business Context. Obligations are
system-managed and are not independently user-managed resources. Current
Exploration CRUD generates and persists them up to `max_obligations`;
Exploration execution applies them to each selected company and persists
Evidence when usable search, fetch, and extraction outputs exist.

| Column           | PostgreSQL type | Nullable | Description                                        |
|------------------|-----------------|---------:|----------------------------------------------------|
| `id`             | UUID            |       NO | Obligation ID                                      |
| `exploration_id` | UUID            |       NO | Owning Exploration                                 |
| `description`    | TEXT            |       NO | Shared company-investigation question or condition |
| `created_at`     | TIMESTAMPTZ     |       NO | Creation time                                      |
| `updated_at`     | TIMESTAMPTZ     |       NO | Last update time                                   |

Constraints:

- PK (`id`)
- FK (`exploration_id`) -> `exploration` (`id`)

Indexes:

- PK (`id`)
- `ix_exploration_obligation_exploration_id` (`exploration_id`)

Relationship: `exploration` 1 -> N `exploration_obligation`.

Table: `exploration_run`

Represents one Exploration run based on exactly one Research Run. The Research
Run identifies the persisted qualification result set from which its selected
companies must come. Starting the run stores that company selection as
`ExplorationCompany` references. The run can then be queued for implemented
company-by-obligation research execution.

| Column            | PostgreSQL type | Nullable | Description                                    |
|-------------------|-----------------|---------:|------------------------------------------------|
| `id`              | UUID            |       NO | Run ID                                         |
| `exploration_id`  | UUID            |       NO | Exploration being run                          |
| `research_run_id` | UUID            |       NO | Research result set used by this run           |
| `status`          | VARCHAR(30)     |       NO | Application lifecycle string                   |
| `started_at`      | TIMESTAMPTZ     |       NO | Row creation default, replaced by worker claim |
| `completed_at`    | TIMESTAMPTZ     |      YES | Completion time                                |
| `created_at`      | TIMESTAMPTZ     |       NO | Row creation time                              |
| `updated_at`      | TIMESTAMPTZ     |       NO | Last row update time                           |

Constraints:

- PK (`id`)
- FK (`exploration_id`) -> `exploration` (`id`)
- FK (`research_run_id`) -> `research_run` (`id`)

The application lifecycle values are `READY`, `QUEUED`, `RUNNING`,
`COMPLETED`, `PARTIAL`, `FAILED`, and `CANCELLED` (see
`src/virtual_company/domain/exploration/run.py`). `status` is a non-null
`VARCHAR(30)`; unlike `workflow_execution.status`, this table has no database
CHECK constraint for the values.

Indexes:

- PK (`id`)
- `ix_exploration_run_exploration_id` (`exploration_id`)
- `ix_exploration_run_research_run_id` (`research_run_id`)

Relationship: `exploration` 1 -> N `exploration_run`.
Each run references one ResearchRun; Campaign is derived through that
ResearchRun and is not duplicated here. ResearchRun deletion is restricted
while an ExplorationRun references it, preserving provenance. Multiple runs
under one Exploration may reference different ResearchRuns.

Table: `exploration_company`

Represents an existing `research_company` selected from Research results and
associated with one Exploration Run. It is not a company discovered by
Exploration. It carries no duplicate company identity or profile data.

| Column               | PostgreSQL type | Nullable | Description                |
|----------------------|-----------------|---------:|----------------------------|
| `id`                 | UUID            |       NO | Exploration-company ID     |
| `exploration_run_id` | UUID            |       NO | Exploration run            |
| `company_id`         | UUID            |       NO | Related `research_company` |
| `created_at`         | TIMESTAMPTZ     |       NO | Row creation time          |
| `updated_at`         | TIMESTAMPTZ     |       NO | Last row update time       |

Constraints:

- PK (`id`)
- FK (`exploration_run_id`) -> `exploration_run` (`id`)
- FK (`company_id`) -> `research_company` (`id`)
- Unique (`exploration_run_id`, `company_id`)

Indexes:

- PK (`id`)
- Unique index on (`exploration_run_id`, `company_id`), supporting run-to-company
  lookup
- `ix_exploration_company_company_id` (`company_id`), supporting company-to-run
  lookup

Relationships:

- `exploration_run` 1 -> N `exploration_company`
- `research_company` 1 -> N `exploration_company`

Table: `exploration_evidence`

Represents one grounded factual claim for one
`ExplorationCompany × ExplorationObligation` investigation. Both associations
are required: `exploration_company_id` identifies which selected company the
evidence concerns, and `exploration_obligation_id` identifies the shared
question/condition it addresses. Persistence validates that both belong to
the same Exploration. Run ownership is derived through `exploration_company`.
Evidence is an immutable derived artifact for MVP.

| Column                      | PostgreSQL type | Nullable | Description                                       |
|-----------------------------|-----------------|---------:|---------------------------------------------------|
| `id`                        | UUID            |       NO | Evidence ID                                       |
| `exploration_company_id`    | UUID            |       NO | Company context for this evidence                 |
| `exploration_obligation_id` | UUID            |       NO | Obligation motivating collection                  |
| `claim`                     | TEXT            |       NO | Concise factual assertion                         |
| `supporting_excerpt`        | TEXT            |       NO | Exact grounded source excerpt                     |
| `source_url`                | TEXT            |       NO | Final URL when available, otherwise requested URL |
| `requested_url`             | TEXT            |      YES | Original URL when redirected                      |
| `source_title`              | TEXT            |      YES | Title from fetched page                           |
| `created_at`                | TIMESTAMPTZ     |       NO | When evidence was saved                           |
| `updated_at`                | TIMESTAMPTZ     |       NO | Last update time                                  |

Constraints:

- PK (`id`)
- FK (`exploration_company_id`) -> `exploration_company` (`id`)
- FK (`exploration_obligation_id`) -> `exploration_obligation` (`id`)

Indexes:

- PK (`id`)
- `ix_exploration_evidence_exploration_company_id` (`exploration_company_id`)
- `ix_exploration_evidence_exploration_obligation_id`
  (`exploration_obligation_id`)

Search query, search-result title/snippet, provider metadata, and fetched page
body are transient. The writer prefers the final URL for `source_url` and
stores the requested URL separately only when different. Fetch and extraction grouping use requested locators. Redirect
aliases can
therefore be fetched and extracted separately. See
[Source selection and backfill](workflows/exploration.md#source-selection-and-backfill).

Table: `exploration_fact`

Represents a normalized factual statement about one ExplorationCompany,
derived from one or more Evidence records. A Fact is immutable for MVP and may
combine Evidence collected for different Obligations.

| Column                   | PostgreSQL type | Nullable | Description               |
|--------------------------|-----------------|---------:|---------------------------|
| `id`                     | UUID            |       NO | Fact ID                   |
| `exploration_company_id` | UUID            |       NO | Owning ExplorationCompany |
| `statement`              | TEXT            |       NO | Factual statement         |
| `created_at`             | TIMESTAMPTZ     |       NO | Creation time             |
| `updated_at`             | TIMESTAMPTZ     |       NO | Last update time          |

Constraints:

- PK (`id`)
- FK (`exploration_company_id`) -> `exploration_company` (`id`)

Indexes:

- PK (`id`)
- `ix_exploration_fact_exploration_company_id` (`exploration_company_id`)

Table: `exploration_fact_evidence`

Associates Evidence and Facts in a many-to-many relationship. One Fact can be
supported by multiple Evidence records, and one Evidence record can support
multiple Facts.

| Column                    | PostgreSQL type | Nullable | Description         |
|---------------------------|-----------------|---------:|---------------------|
| `exploration_fact_id`     | UUID            |       NO | Related Fact        |
| `exploration_evidence_id` | UUID            |       NO | Supporting Evidence |
| `created_at`              | TIMESTAMPTZ     |       NO | Link creation time  |
| `updated_at`              | TIMESTAMPTZ     |       NO | Link update time    |

Constraints:

- PK (`exploration_fact_id`, `exploration_evidence_id`)
- FK (`exploration_fact_id`) -> `exploration_fact` (`id`)
- FK (`exploration_evidence_id`) -> `exploration_evidence` (`id`)

Indexes:

- PK (`exploration_fact_id`, `exploration_evidence_id`), supporting Fact-to-
  Evidence lookup
- `ix_exploration_fact_evidence_exploration_evidence_id`
  (`exploration_evidence_id`), supporting Evidence-to-Fact lookup

Table: `exploration_hypothesis`

Represents a higher-level inference about one ExplorationCompany, derived from
one or more Facts. A Hypothesis is immutable for MVP and may combine Facts
ultimately originating from different Obligations.

| Column                   | PostgreSQL type | Nullable | Description               |
|--------------------------|-----------------|---------:|---------------------------|
| `id`                     | UUID            |       NO | Hypothesis ID             |
| `exploration_company_id` | UUID            |       NO | Owning ExplorationCompany |
| `statement`              | TEXT            |       NO | Inferred statement        |
| `created_at`             | TIMESTAMPTZ     |       NO | Creation time             |
| `updated_at`             | TIMESTAMPTZ     |       NO | Last update time          |

Constraints:

- PK (`id`)
- FK (`exploration_company_id`) -> `exploration_company` (`id`)

Indexes:

- PK (`id`)
- `ix_exploration_hypothesis_exploration_company_id`
  (`exploration_company_id`)

No confidence, score, or status is modeled for Evidence, Fact, or Hypothesis.
Their semantic content and ownership are immutable after creation, and no
semantic update API is provided. Deletion remains restrictive and no graph-wide
deletion operation is defined.

Table: `exploration_hypothesis_fact`

Associates Facts and Hypotheses in a many-to-many relationship. One Hypothesis
can be supported by multiple Facts, and one Fact can contribute to multiple
Hypotheses.

| Column                      | PostgreSQL type | Nullable | Description        |
|-----------------------------|-----------------|---------:|--------------------|
| `exploration_hypothesis_id` | UUID            |       NO | Related Hypothesis |
| `exploration_fact_id`       | UUID            |       NO | Supporting Fact    |
| `created_at`                | TIMESTAMPTZ     |       NO | Link creation time |
| `updated_at`                | TIMESTAMPTZ     |       NO | Link update time   |

Constraints:

- PK (`exploration_hypothesis_id`, `exploration_fact_id`)
- FK (`exploration_hypothesis_id`) -> `exploration_hypothesis` (`id`)
- FK (`exploration_fact_id`) -> `exploration_fact` (`id`)

Indexes:

- PK (`exploration_hypothesis_id`, `exploration_fact_id`), supporting
  Hypothesis-to-Fact lookup
- `ix_exploration_hypothesis_fact_exploration_fact_id`
  (`exploration_fact_id`), supporting Fact-to-Hypothesis lookup

### Provenance and domain invariants

The intended provenance chain is:

```text
Exploration
│
├── ExplorationObligation
│
└── ExplorationRun
       │
       ├── ResearchRun ─────────────→ Campaign
       │      (selected companies originate from this result set)
       │
       └── ExplorationCompany ─────→ ResearchCompany
              │
              └── ExplorationEvidence
                     │
                     │ M:N
                     ▼
              ExplorationFact
                     │
                     │ M:N
                     ▼
              ExplorationHypothesis
```

The implemented reasoning flow is Business Context → Obligation → Evidence →
Fact → Hypothesis. A Hypothesis can be traced through Facts and Evidence to its
`research_company` and the Obligation that motivated evidence collection.

The application enforces these provenance invariants in service/repository
validation (they are not all encoded as composite database constraints): the
`ExplorationCompany` and `ExplorationObligation` for Evidence must belong to the
same Exploration; all Evidence supporting one Fact must belong to the same
`ExplorationCompany`; and all Facts supporting one Hypothesis must ultimately
resolve through their Evidence to the same `ExplorationCompany`. These rules
are checked against the same selected company. Company ownership is not
duplicated on Fact or Hypothesis. See
`services/exploration_evidence_persistence.py`,
`services/exploration_fact_persistence.py`,
`services/exploration_hypothesis_persistence.py`, and
`tests/api/test_exploration_result_provenance.py`.

Run start acquires the same parent Exploration row lock used by PATCH and DELETE
before validating the ResearchRun or creating the ExplorationRun and selected
company rows. The transaction commits or rolls back the complete snapshot.

```mermaid
erDiagram
    exploration ||--o{ exploration_obligation: defines
    exploration ||--o{ exploration_run: executes
    research_run ||--o{ exploration_run: supplies_results
    exploration_run ||--o{ exploration_company: associates_selected
    research_company ||--o{ exploration_company: identifies
    exploration_company ||--o{ exploration_evidence: concerns
    exploration_obligation ||--o{ exploration_evidence: motivates
    exploration_fact ||--o{ exploration_fact_evidence: supported_by
    exploration_evidence ||--o{ exploration_fact_evidence: supports
    exploration_hypothesis ||--o{ exploration_hypothesis_fact: supported_by
    exploration_fact ||--o{ exploration_hypothesis_fact: contributes_to
```

## Shared workflow execution infrastructure

Table: `workflow_execution`

This table contains queue and worker infrastructure state separately from business run
entities. `id` is both the row primary key and the execution ownership token. A unique `(workflow_type, run_id)`
constraint allows at most one execution record per business run in this MVP. The polymorphic `run_id` has no
conventional foreign key because it can refer to different business tables. Creation validates the
referenced business run through the repository.

| Column          | PostgreSQL type | Nullable | Description                                                                         |
|-----------------|-----------------|---------:|-------------------------------------------------------------------------------------|
| `id`            | UUID            |       NO | Execution ownership token                                                           |
| `workflow_type` | VARCHAR(50)     |       NO | `research`, `exploration`, `engagement_strategy`, or `engagement_contact_discovery` |
| `run_id`        | UUID            |       NO | Corresponding business run ID                                                       |
| `status`        | VARCHAR(30)     |       NO | QUEUED, RUNNING, COMPLETED, PARTIAL, FAILED, CANCELLED                              |
| `queued_at`     | TIMESTAMPTZ     |      YES | Queue time used for stale queued reconciliation                                     |
| `started_at`    | TIMESTAMPTZ     |      YES | Worker claim time                                                                   |
| `heartbeat_at`  | TIMESTAMPTZ     |      YES | Last worker liveness update                                                         |
| `completed_at`  | TIMESTAMPTZ     |      YES | Terminal transition time                                                            |
| `created_at`    | TIMESTAMPTZ     |       NO | Execution row creation time                                                         |
| `updated_at`    | TIMESTAMPTZ     |       NO | Last execution row update time                                                      |

Indexes are the unique `(workflow_type, run_id)` constraint plus `(status, queued_at)` and `(status, heartbeat_at)` for
stale scans. Claim changes QUEUED to RUNNING atomically and uses the execution UUID for heartbeat and terminal fencing.
Exploration Evidence, Fact, and Hypothesis writes lock the live execution row through commit, so reconciliation cannot
invalidate ownership during a result transaction. There are no automatic retries, checkpoints, resumes, or multiple
attempts. Stale reconciliation fails the execution and, in the same transaction, marks its corresponding business run
FAILED only when that run is nonterminal. Business runs without an execution record are outside reconciliation.

The `workflow_type` ORM and initial-schema constraint accept `research`,
`exploration`, `engagement_strategy`, and `engagement_contact_discovery`.
Each has a registered adapter. Strategy execution uses `engagement_run.id` and
mirrors lifecycle status and timestamps on the Run and its Target. Contact
Discovery uses `engagement_contact_discovery_run.id` and mirrors lifecycle
status and timestamps on the business Discovery Run. Outreach Generation
creates draft rows through the request service and has no execution record.

The shared CHECK permits the technical status vocabulary above. Business
status columns are strings interpreted through workflow-specific transition
rules. The current Strategy adapter never emits PARTIAL, even though the
business Run vocabulary includes PARTIALLY_COMPLETED. Contact Discovery
permits no PARTIAL transition.
See [Shared workflow lifecycle](workflow-execution.md#shared-workflow-lifecycle)
for emitted outcomes and [Execution timestamps](workflow-execution.md#execution-timestamps)
for business start values that predate worker claim.

## Engagement entities (approved; schema implemented)

Engagement persists nine tables. Engagement Campaigns belong to Explorations;
Engagement Runs and targets select Exploration company observations and
Hypotheses; generated strategies link back to supporting Hypotheses; repeatable
Contact Discovery Runs own their contacts; contacts own editable outreach
drafts. The database stores the declared foreign-key relationships. Cross-row
provenance rules, including whether an observation and its selected Hypotheses
belong to the same Exploration context, are enforced by the application.

### `engagement`

An Engagement Campaign definition associated with one Exploration Campaign.

| Column           | PostgreSQL type | Nullable / default        | Description                 |
|------------------|-----------------|---------------------------|-----------------------------|
| `id`             | UUID            | NO; PK                    | Engagement identifier       |
| `name`           | VARCHAR(255)    | NO                        | Campaign name               |
| `description`    | TEXT            | YES                       | Optional description        |
| `exploration_id` | UUID            | NO; FK → `exploration.id` | Parent Exploration Campaign |
| `created_at`     | TIMESTAMPTZ     | NO; DEFAULT `now()`       | Creation time               |
| `updated_at`     | TIMESTAMPTZ     | NO; DEFAULT `now()`       | Last update time            |

Database relationship: one `exploration` may have many `engagement` rows.
The service permits changing `exploration_id` exactly when the Campaign has
no Engagement Runs. Deleting its final Run permits reparenting again.
Indexes: primary-key index on (`id`) and `ix_engagement_exploration_id`
(`exploration_id`). The secondary index supports listing Engagement Campaigns
for an Exploration.

### `engagement_run`

One background strategy-generation execution for an Engagement Campaign.

| Column           | PostgreSQL type | Nullable / default       | Description                                                                    |
|------------------|-----------------|--------------------------|--------------------------------------------------------------------------------|
| `id`             | UUID            | NO; PK                   | Run identifier                                                                 |
| `engagement_id`  | UUID            | NO; FK → `engagement.id` | Owning Engagement Campaign                                                     |
| `max_strategies` | INTEGER         | NO; DEFAULT `5`          | Requested maximum number of strategies (application range 1–10)                |
| `status`         | VARCHAR(32)     | NO                       | `QUEUED`, `RUNNING`, `COMPLETED`, `PARTIALLY_COMPLETED`, `FAILED`, `CANCELLED` |
| `error_message`  | TEXT            | YES                      | Concise sanitized run failure reason                                           |
| `created_at`     | TIMESTAMPTZ     | NO; DEFAULT `now()`      | Creation time                                                                  |
| `started_at`     | TIMESTAMPTZ     | YES                      | Execution start time                                                           |
| `completed_at`   | TIMESTAMPTZ     | YES                      | Terminal time                                                                  |
| `updated_at`     | TIMESTAMPTZ     | NO; DEFAULT `now()`      | Last update time                                                               |

Database relationship: one `engagement` may have many `engagement_run` rows.
PostgreSQL and the ORM use a fixed default of `5`. At the application
boundary, an explicit count takes precedence over the
`ENGAGEMENT_MAX_STRATEGIES` setting, which defaults to `5`. The application
validates the range `1 <= max_strategies <= 10` and explicitly persists the
effective count. Existing Run counts are stored independently of the setting.
The range is application-enforced. Run error text must not contain stack traces,
secrets, full prompts, or raw provider responses.
Indexes: primary-key index on (`id`) and
`ix_engagement_run_engagement_id` (`engagement_id`).

### `engagement_target`

The selected Exploration company observation processed by an Engagement Run.

| Column                   | PostgreSQL type | Nullable / default                | Description                                             |
|--------------------------|-----------------|-----------------------------------|---------------------------------------------------------|
| `id`                     | UUID            | NO; PK                            | Target identifier                                       |
| `engagement_run_id`      | UUID            | NO; FK → `engagement_run.id`      | Parent Engagement Run                                   |
| `exploration_company_id` | UUID            | NO; FK → `exploration_company.id` | Selected company observation                            |
| `status`                 | VARCHAR(32)     | NO                                | `QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`, `CANCELLED` |
| `error_message`          | TEXT            | YES                               | Concise sanitized target failure reason                 |
| `created_at`             | TIMESTAMPTZ     | NO; DEFAULT `now()`               | Creation time                                           |
| `started_at`             | TIMESTAMPTZ     | YES                               | Execution start time                                    |
| `completed_at`           | TIMESTAMPTZ     | YES                               | Terminal time                                           |
| `updated_at`             | TIMESTAMPTZ     | NO; DEFAULT `now()`               | Last update time                                        |

Database relationships: one `engagement_run` may have multiple target rows;
each target references one `exploration_company`. The Run creation API accepts
a `targets` collection and the current MVP enforces exactly one target through
application validation; multi-target execution is not implemented. No unique
or CHECK constraint enforcing the MVP limit is approved. Indexes: primary-key index on (`id`),
`ix_engagement_target_engagement_run_id` (`engagement_run_id`), and
`ix_engagement_target_exploration_company_id` (`exploration_company_id`).

### `engagement_target_hypothesis`

Associates a selected target with a selected Exploration Hypothesis.

| Column                      | PostgreSQL type | Nullable / default                                 | Description         |
|-----------------------------|-----------------|----------------------------------------------------|---------------------|
| `engagement_target_id`      | UUID            | NO; PK component; FK → `engagement_target.id`      | Selected target     |
| `exploration_hypothesis_id` | UUID            | NO; PK component; FK → `exploration_hypothesis.id` | Selected Hypothesis |
| `created_at`                | TIMESTAMPTZ     | NO; DEFAULT `now()`                                | Creation time       |
| `updated_at`                | TIMESTAMPTZ     | NO; DEFAULT `now()`                                | Last update time    |

The two foreign-key columns form the composite primary key. This creates a
many-to-many association at the database level. The database FKs do not assert
that the Hypothesis belongs to the target observation; the application must
validate that provenance. Indexes: composite primary-key index on (`engagement_target_id`, `exploration_hypothesis_id`),
supporting target-to-
hypothesis lookup, and `ix_engagement_target_hypothesis_exploration_hypothesis_id`
(`exploration_hypothesis_id`), supporting reverse lookup.

### `engagement_strategy`

A generated strategy for an Engagement target, with a proposed, approved, or
discarded selection status.

| Column                 | PostgreSQL type | Nullable / default              | Description                                  |
|------------------------|-----------------|---------------------------------|----------------------------------------------|
| `id`                   | UUID            | NO; PK                          | Strategy identifier                          |
| `engagement_target_id` | UUID            | NO; FK → `engagement_target.id` | Target this strategy addresses               |
| `name`                 | VARCHAR(255)    | NO                              | Strategy name                                |
| `value_proposition`    | TEXT            | NO                              | Value proposition                            |
| `outreach_angle`       | TEXT            | NO                              | Outreach angle                               |
| `target_roles`         | JSONB           | NO                              | Array of target-role objects described below |
| `reasoning`            | TEXT            | YES                             | Strategy reasoning                           |
| `status`               | VARCHAR(32)     | NO                              | `PROPOSED`, `APPROVED`, `DISCARDED`          |
| `created_at`           | TIMESTAMPTZ     | NO; DEFAULT `now()`             | Creation time                                |
| `updated_at`           | TIMESTAMPTZ     | NO; DEFAULT `now()`             | Last update time                             |

`target_roles` is a JSON array of objects with `role`, `priority`, and `reason`:

```json
[
  {
    "role": "Head of Product",
    "priority": 1,
    "reason": "Responsible for product direction and integration priorities"
  },
  {
    "role": "CTO",
    "priority": 2,
    "reason": "Responsible for technical architecture and platform integrations"
  }
]
```

Approved structure rules: `role` and `reason` are nonempty; `priority` is a
positive integer unique within the strategy; an empty array is allowed when no
defensible roles can be identified. These JSON shape rules are application
validation, not additional database constraints. MVP does not use a separate
target-role table. Indexes: primary-key index on (`id`) and
`ix_engagement_strategy_engagement_target_id` (`engagement_target_id`).

### `engagement_strategy_hypothesis`

Associates a generated strategy with its supporting Exploration Hypotheses.

| Column                      | PostgreSQL type | Nullable / default                                 | Description           |
|-----------------------------|-----------------|----------------------------------------------------|-----------------------|
| `engagement_strategy_id`    | UUID            | NO; PK component; FK → `engagement_strategy.id`    | Strategy              |
| `exploration_hypothesis_id` | UUID            | NO; PK component; FK → `exploration_hypothesis.id` | Supporting Hypothesis |
| `created_at`                | TIMESTAMPTZ     | NO; DEFAULT `now()`                                | Creation time         |
| `updated_at`                | TIMESTAMPTZ     | NO; DEFAULT `now()`                                | Last update time      |

The two foreign-key columns form the composite primary key. This is a
many-to-many association. Application validation must confirm each linked
Hypothesis belongs to the strategy's target observation. Indexes: composite
primary-key index on (`engagement_strategy_id`, `exploration_hypothesis_id`),
supporting strategy-to-hypothesis lookup, and
`ix_engagement_strategy_hypothesis_exploration_hypothesis_id`
(`exploration_hypothesis_id`), supporting reverse lookup.

### `engagement_contact_discovery_run`

One repeatable asynchronous Contact Discovery invocation for an approved
strategy.

| Column                   | PostgreSQL type | Nullable / default                | Description                                             |
|--------------------------|-----------------|-----------------------------------|---------------------------------------------------------|
| `id`                     | UUID            | NO; PK                            | Discovery Run identifier                                |
| `engagement_strategy_id` | UUID            | NO; FK → `engagement_strategy.id` | Associated approved strategy                            |
| `status`                 | VARCHAR(32)     | NO                                | `QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`, `CANCELLED` |
| `error_message`          | TEXT            | YES                               | Concise sanitized failure reason                        |
| `created_at`             | TIMESTAMPTZ     | NO; DEFAULT `now()`               | Creation time                                           |
| `started_at`             | TIMESTAMPTZ     | YES                               | Execution start time                                    |
| `completed_at`           | TIMESTAMPTZ     | YES                               | Terminal time                                           |
| `updated_at`             | TIMESTAMPTZ     | NO; DEFAULT `now()`               | Last update time                                        |

Database relationship: one `engagement_strategy` may have many discovery runs.
Indexes: primary-key index on (`id`) and
`ix_engagement_contact_discovery_run_engagement_strategy_id`
(`engagement_strategy_id`).

`started_at` and `completed_at` are nullable business-level snapshots with no
database defaults. Their lifecycle and synchronization with shared execution
are defined in [Workflow execution](workflow-execution.md#execution-timestamps).
An unscheduled Discovery Run has business status QUEUED and no shared execution record.

### `engagement_contact`

A person discovered for one Contact Discovery Run, with evidence URLs and
verification status.

| Column                | PostgreSQL type | Nullable / default                             | Description                                    |
|-----------------------|-----------------|------------------------------------------------|------------------------------------------------|
| `id`                  | UUID            | NO; PK                                         | Contact identifier                             |
| `rank`                | INTEGER         | YES                                            | One-based position within the discovery run    |
| `discovery_run_id`    | UUID            | NO; FK → `engagement_contact_discovery_run.id` | Owning discovery run                           |
| `full_name`           | VARCHAR(255)    | NO                                             | Person's name                                  |
| `job_title`           | VARCHAR(255)    | YES                                            | Job title                                      |
| `company_name`        | VARCHAR(255)    | YES                                            | Company name                                   |
| `email`               | VARCHAR(320)    | YES                                            | Email address                                  |
| `linkedin_url`        | TEXT            | YES                                            | LinkedIn URL                                   |
| `source_urls`         | JSONB           | NO; DEFAULT `'[]'::jsonb`                      | Array of evidence source objects               |
| `discovery_reason`    | TEXT            | YES                                            | Why the person is relevant to the strategy     |
| `verification_status` | VARCHAR(32)     | NO                                             | `VERIFIED`, `PARTIALLY_VERIFIED`, `UNVERIFIED` |
| `created_at`          | TIMESTAMPTZ     | NO; DEFAULT `now()`                            | Creation time                                  |
| `updated_at`          | TIMESTAMPTZ     | NO; DEFAULT `now()`                            | Last update time                               |

Each `source_urls` item contains a URL and its description. Representative
value:

```json
[
  {
    "url": "https://acme.example/about/leadership",
    "description": "Company leadership page listing John Smith as CTO"
  },
  {
    "url": "https://news.example/acme-new-cto",
    "description": "Article announcing John Smith's appointment as CTO"
  },
  {
    "url": "https://events.example/speakers/john-smith",
    "description": "Conference speaker profile confirming his role"
  }
]
```

Verification values are application vocabulary. The Discovery writer
saves PARTIALLY_VERIFIED after grounding. See
[Contact Discovery](workflows/engagement-specification.md#contact-discovery)
for what that status establishes.

Database relationship: one discovery run may have many contacts. Discovery
assigns contiguous one-based ranks after final ordering and applying the
configured contact limit. `(discovery_run_id, rank)` is unique when rank is
non-null, and non-null ranks must be positive. Null remains available for
contacts created through other paths. Contact reads order by rank ascending,
with nulls last, then `created_at ASC, id ASC`. No global contact registry
or cross-run uniqueness constraint is approved; the same person may appear in
different discovery runs. Indexes: primary-key index on (`id`) and
`ix_engagement_contact_discovery_run_id` (`discovery_run_id`).

### `engagement_outreach_draft`

An editable generated outreach message owned by one discovered contact.

| Column                  | PostgreSQL type | Nullable / default               | Description              |
|-------------------------|-----------------|----------------------------------|--------------------------|
| `id`                    | UUID            | NO; PK                           | Draft identifier         |
| `engagement_contact_id` | UUID            | NO; FK → `engagement_contact.id` | Contact owning the draft |
| `message_type`          | VARCHAR(32)     | NO                               | `INITIAL`, `FOLLOW_UP`   |
| `channel`               | VARCHAR(32)     | NO                               | `EMAIL`, `LINKEDIN`      |
| `subject`               | TEXT            | YES                              | Optional subject         |
| `body`                  | TEXT            | NO                               | Message body             |
| `created_at`            | TIMESTAMPTZ     | NO; DEFAULT `now()`              | Creation time            |
| `updated_at`            | TIMESTAMPTZ     | NO; DEFAULT `now()`              | Last update time         |

One Contact can own multiple drafts. The Contact FK scopes each draft to its
Discovery Run indirectly. Channel and message type are strings validated
in application code. EMAIL requires a subject and LINKEDIN a null subject.
The application requires a nonempty body and limits subject and body to 200
and 4,000 characters. Draft edits change content only. History orders by
`created_at DESC, id DESC`.

The latest matching INITIAL is selected by a repository query joining
existing drafts to the requested Discovery Run's exact Contact IDs and
filtering INITIAL type and exact channel. Per Contact, ordering by
`created_at DESC, id DESC` selects the row. See
[Contextual Follow-up Generation](workflows/engagement-specification.md#contextual-follow-up-generation).
There is no parent-draft FK, message delivery table or Outreach execution
entity. The draft has a primary-key index and
`ix_engagement_outreach_draft_engagement_contact_id` on the Contact FK.

### Engagement relationship diagram

```mermaid
erDiagram
    exploration ||--o{ engagement: owns
    engagement ||--o{ engagement_run: has
    engagement_run ||--o{ engagement_target: processes
    exploration_company ||--o{ engagement_target: selected_as
    engagement_target ||--o{ engagement_target_hypothesis: selects
    exploration_hypothesis ||--o{ engagement_target_hypothesis: selected_for
    engagement_target ||--o{ engagement_strategy: proposes
    engagement_strategy ||--o{ engagement_strategy_hypothesis: supported_by
    exploration_hypothesis ||--o{ engagement_strategy_hypothesis: supports
    engagement_strategy ||--o{ engagement_contact_discovery_run: discovers
    engagement_contact_discovery_run ||--o{ engagement_contact: finds
    engagement_contact ||--o{ engagement_outreach_draft: owns
```

The database relationships above are ordinary foreign keys and composite
association keys. They do not encode application provenance rules such as the
selected Hypothesis belonging to the selected observation or that observation
belonging to the Engagement's parent Exploration.

### Engagement constraints and indexes

Database constraints are the primary keys, including the two composite primary
keys, and the declared foreign keys. All Engagement foreign keys use
`ON DELETE RESTRICT` to preserve referenced rows. Contact rank adds
`ck_engagement_contact_rank_positive` (`rank IS NULL OR rank > 0`) and
`uq_engagement_contact_run_rank` on (`discovery_run_id`, `rank`). The
one-target limit and `max_strategies` range of 1–10 are application
rules. The association primary keys support lookups by their first column;
reverse indexes support lookup by the referenced Exploration Hypothesis. No
redundant index is added for either leading primary-key column.

Implemented secondary indexes are:

- `ix_engagement_exploration_id` (`engagement.exploration_id`)
- `ix_engagement_run_engagement_id` (`engagement_run.engagement_id`)
- `ix_engagement_target_engagement_run_id`
  (`engagement_target.engagement_run_id`)
- `ix_engagement_target_exploration_company_id`
  (`engagement_target.exploration_company_id`)
- `ix_engagement_target_hypothesis_exploration_hypothesis_id`
  (`engagement_target_hypothesis.exploration_hypothesis_id`)
- `ix_engagement_strategy_engagement_target_id`
  (`engagement_strategy.engagement_target_id`)
- `ix_engagement_strategy_hypothesis_exploration_hypothesis_id`
  (`engagement_strategy_hypothesis.exploration_hypothesis_id`)
- `ix_engagement_contact_discovery_run_engagement_strategy_id`
  (`engagement_contact_discovery_run.engagement_strategy_id`)
- `ix_engagement_contact_discovery_run_id`
  (`engagement_contact.discovery_run_id`)
- `ix_engagement_outreach_draft_engagement_contact_id`
  (`engagement_outreach_draft.engagement_contact_id`)

The source schema is implemented in ORM metadata and the current
pre-release initial revision. See
[Standard timestamps and database initialization](#standard-timestamps-and-database-initialization)
for baseline and archive restoration semantics.
