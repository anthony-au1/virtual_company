import { OutreachDraftDetailsPage } from "@/features/engagement/components/outreach-draft-details-page";

export default async function OutreachDraftDetailsRoute({
  params,
}: PageProps<"/engagements/[engagementId]/runs/[runId]/strategies/[strategyId]/contact-discovery-runs/[discoveryRunId]/outreach-drafts/[draftId]">) {
  const { engagementId, runId, strategyId, discoveryRunId, draftId } =
    await params;
  return (
    <OutreachDraftDetailsPage
      campaignId={engagementId}
      runId={runId}
      strategyId={strategyId}
      discoveryRunId={discoveryRunId}
      draftId={draftId}
    />
  );
}
