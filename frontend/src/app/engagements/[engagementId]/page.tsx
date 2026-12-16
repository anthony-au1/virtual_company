import { EngagementRoutePage } from "@/features/engagement/engagement-route-page";

export default async function EngagementDetailsRoute({ params }: PageProps<"/engagements/[engagementId]">) {
  const { engagementId } = await params;
  return <EngagementRoutePage title="Engagement Campaign" resourceId={engagementId} />;
}
