import { EngagementRoutePage } from "@/features/engagement/engagement-route-page";

export default async function ContactDiscoveryRunDetailsRoute({ params }: PageProps<"/engagements/[engagementId]/runs/[runId]/strategies/[strategyId]/contact-discovery-runs/[discoveryRunId]">) {
  const { engagementId, runId, strategyId, discoveryRunId } = await params;
  return <EngagementRoutePage title="Contact Discovery Run" resourceId={discoveryRunId} parentHref={`/engagements/${engagementId}/runs/${runId}/strategies/${strategyId}`} />;
}
