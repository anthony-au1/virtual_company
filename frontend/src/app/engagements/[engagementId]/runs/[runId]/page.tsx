import { EngagementRunDetailsPage } from "@/features/engagement/components/engagement-run-details-page";

export default async function EngagementRunDetailsRoute({
  params,
}: PageProps<"/engagements/[engagementId]/runs/[runId]">) {
  const { engagementId, runId } = await params;
  return <EngagementRunDetailsPage campaignId={engagementId} runId={runId} />;
}
