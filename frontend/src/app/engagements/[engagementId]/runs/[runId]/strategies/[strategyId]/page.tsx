import { EngagementRoutePage } from "@/features/engagement/engagement-route-page";

export default async function EngagementStrategyDetailsRoute({ params }: PageProps<"/engagements/[engagementId]/runs/[runId]/strategies/[strategyId]">) {
  const { engagementId, runId, strategyId } = await params;
  return <EngagementRoutePage title="Engagement Strategy" resourceId={strategyId} parentHref={`/engagements/${engagementId}/runs/${runId}`} />;
}
