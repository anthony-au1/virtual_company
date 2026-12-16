import { EngagementRoutePage } from "@/features/engagement/engagement-route-page";

export default async function EngagementRunDetailsRoute({ params }: PageProps<"/engagements/[engagementId]/runs/[runId]">) {
  const { engagementId, runId } = await params;
  return <EngagementRoutePage title="Engagement Run" resourceId={runId} parentHref={`/engagements/${engagementId}`} />;
}
