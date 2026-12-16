import { EngagementRoutePage } from "@/features/engagement/engagement-route-page";

export default async function NewEngagementRunRoute({ params }: PageProps<"/engagements/[engagementId]/runs/new">) {
  const { engagementId } = await params;
  return <EngagementRoutePage title="Create Engagement Run" parentHref={`/engagements/${engagementId}`} />;
}
