# Virtual Company Overview

## Purpose

Virtual Company helps people develop business opportunities from public-source
company research. It progresses from Campaign qualification to contextual
Exploration, then to a proposed commercial Strategy, Contact Discovery and
editable outreach drafts. People choose inputs at each handoff, approve
individual Strategies and review drafts before external use.

## End-to-end workflow

| Step                                            | What happens                                                                                                                                                                                                                                                                                                                                                              |
|-------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| 1. Campaign and Research Definition             | Create a Campaign with criteria such as market, industry, keywords and company size, a qualified-company target, and a cap on investigation. The first Research Run seals the definition.                                                                                                                                                                                 |
| 2. Research execution                           | Start a background Research Run for the Campaign.                                                                                                                                                                                                                                                                                                                         |
| 3. Discovery and qualification                  | Research ranks candidates, investigates selected companies, collects Evidence and evaluates the Campaign criteria. Run results retain company-level qualification snapshots and supporting Evidence references. Evidence can be present yet insufficient to decide a criterion.                                                                                           |
| 4. Exploration Definition and company selection | Define a Business Context and review the shared obligations generated from it. Creating a definition requires at least one QUALIFIED snapshot in any completed Research Run. For a particular Exploration Run, select one completed Research Run and one or more of its companies with snapshots, of any qualification status. Save the selection and execute when ready. |
| 5. Evidence, Facts and Hypotheses               | Exploration investigates the selected company against the obligations. Evidence records sourced claims, Facts normalize supported statements, and Hypotheses are interpretations supported by Facts. The links let people inspect the supporting chain.                                                                                                                   |
| 6. Strategy Generation                          | Create an Engagement Campaign linked to an eligible Exploration definition. For each Engagement Run, select one company observation from a completed Run of that Exploration and at least one Hypothesis belonging to that observation. The background task proposes Strategies for mutual value using the selected Hypotheses, their support and the Business Context.   |
| 7. Human Strategy approval                      | Inspect proposed Strategies, including their reasoning, support and Target Roles. Approve or discard them individually. An approved Strategy needs at least one usable Target Role before Contact Discovery can start.                                                                                                                                                    |
| 8. Contact Discovery                            | Create a Discovery Run for the approved Strategy and execute it separately. The worker searches public sources for relevant Contacts, grounds findings and persists the ordered results.                                                                                                                                                                                  |
| 9. Human contact selection                      | Review the sources and select Contacts from a completed Discovery Run. Partial verification describes source grounding. Current employment, identity and channel deliverability still require judgment.                                                                                                                                                                   |
| 10. Initial Outreach Generation                 | Generate editable INITIAL Email or LinkedIn drafts for selected Contacts under the approved Strategy. The format can be chosen when the corresponding address or profile is unavailable.                                                                                                                                                                                  |
| 11. Contextual Follow-up Generation             | Choose FOLLOW_UP to generate a continuation using the current saved content of the latest-created INITIAL for each exact Contact and channel. Contacts without a matching INITIAL fail individually. Eligible Contacts can still produce drafts.                                                                                                                          |
| 12. Human review and external use               | Inspect, edit and copy drafts as needed. Actual communication takes place outside the application. Saved drafts establish generation context only.                                                                                                                                                                                                                        |

## Progression and evidence boundaries

Each workflow retains its own Runs and outputs. Exploration uses the selected
Research result set and retains its own company observations. Engagement
uses those observations and their Hypotheses as source records. Its Run ends
with Strategy Generation. Approval, Discovery and Outreach are subsequent
actions. A valid empty result, such as no eligible Hypotheses, no Strategies
or no Contacts, can stop progression without a workflow failure.

The current functionality is a human-supervised MVP. Sending, delivery and
read tracking, reply processing, and conversation synchronization are
outside the implemented application. Operational preparation, deployment
readiness and commercial validation remain separate from functional acceptance.
See [Project status](project-status.md).

## Workflow references

- [Research](workflows/research.md) covers investigation,
  [qualification](workflows/research.md#research-qualification) and Run results.
- [Exploration](workflows/exploration.md) covers selection and
  [Evidence, Facts and Hypotheses](workflows/exploration.md#evidence-facts-hypotheses-and-traceability).
- [Engagement](workflows/engagement-specification.md) covers
  [Strategy approval](workflows/engagement-specification.md#strategy-review-and-approval),
  [Contact Discovery](workflows/engagement-specification.md#contact-discovery),
  [INITIAL](workflows/engagement-specification.md#initial-outreach-generation) and
  [contextual FOLLOW_UP](workflows/engagement-specification.md#contextual-follow-up-generation).
- [Frontend journeys](frontend.md) and [architecture](architecture.md) explain
  the interface and runtime boundaries.
