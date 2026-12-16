import { EngagementCampaignDetailsPage } from "@/features/engagement/components/engagement-campaign-details-page";

export default async function EngagementDetailsRoute({
  params,
}: PageProps<"/engagements/[engagementId]">) {
  const { engagementId } = await params;
  return <EngagementCampaignDetailsPage campaignId={engagementId} />;
}
