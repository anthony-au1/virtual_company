import { NewEngagementRunPage } from "@/features/engagement/components/new-engagement-run-page";

export default async function NewEngagementRunRoute({
  params,
}: PageProps<"/engagements/[engagementId]/runs/new">) {
  const { engagementId } = await params;
  return <NewEngagementRunPage campaignId={engagementId} />;
}
