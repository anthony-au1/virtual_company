import { EngagementRoutePage } from "@/features/engagement/engagement-route-page";

export default async function OutreachDraftDetailsRoute({ params }: PageProps<"/engagements/[engagementId]/runs/[runId]/strategies/[strategyId]/contact-discovery-runs/[discoveryRunId]/outreach-drafts/[draftId]">) {
  const { engagementId, runId, strategyId, discoveryRunId, draftId } = await params;
  const parentHref = `/engagements/${engagementId}/runs/${runId}/strategies/${strategyId}/contact-discovery-runs/${discoveryRunId}`;
  return <EngagementRoutePage title="Outreach Draft" resourceId={draftId} parentHref={parentHref} />;
}
