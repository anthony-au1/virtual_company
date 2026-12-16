import { ContactDiscoveryRunDetailsPage } from "@/features/engagement/components/contact-discovery-run-details-page";

export default async function ContactDiscoveryRunDetailsRoute({
  params,
}: PageProps<"/engagements/[engagementId]/runs/[runId]/strategies/[strategyId]/contact-discovery-runs/[discoveryRunId]">) {
  const { engagementId, runId, strategyId, discoveryRunId } = await params;
  return (
    <ContactDiscoveryRunDetailsPage
      campaignId={engagementId}
      runId={runId}
      strategyId={strategyId}
      discoveryRunId={discoveryRunId}
    />
  );
}
