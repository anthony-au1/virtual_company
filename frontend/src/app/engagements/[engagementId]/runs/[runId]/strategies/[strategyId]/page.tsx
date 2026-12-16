import { EngagementStrategyDetailsPage } from "@/features/engagement/components/engagement-strategy-details-page";

export default async function EngagementStrategyDetailsRoute({
  params,
}: PageProps<"/engagements/[engagementId]/runs/[runId]/strategies/[strategyId]">) {
  const { engagementId, runId, strategyId } = await params;
  return (
    <EngagementStrategyDetailsPage
      campaignId={engagementId}
      runId={runId}
      strategyId={strategyId}
    />
  );
}
