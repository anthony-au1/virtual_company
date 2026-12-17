"use client";

import { useQuery } from "@tanstack/react-query";
import { WandSparkles } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { listEngagementCampaigns } from "@/features/engagement/api/engagements";
import { engagementCampaignsQueryKey } from "@/features/engagement/query-keys";
import { PAGE_SIZE, PageNavigation, RetryPanel } from "@/features/engagement/components/shared";
import { useWorkflowAvailability } from "@/features/workflows/availability";
import {
  WorkflowCampaignHeader,
  WorkflowEligibilityBanner,
  WorkflowEmptyState,
} from "@/features/workflows/components/campaigns-page-ui";
import { formatDate } from "@/lib/format-date";

export function EngagementCampaignsPage() {
  const availability = useWorkflowAvailability();
  const canCreate = availability.engagement === "available";
  const [offset, setOffset] = useState(0);
  const query = useQuery({
    queryKey: engagementCampaignsQueryKey(PAGE_SIZE, offset),
    queryFn: () => listEngagementCampaigns({ limit: PAGE_SIZE, offset }),
  });

  return (
    <section className="mx-auto max-w-6xl" aria-labelledby="page-title">
      <WorkflowCampaignHeader
        section="ENGAGEMENT"
        title="Engagement Campaigns"
        description="Develop engagement strategies, discover relevant contacts, and prepare personalized outreach."
        href="/engagements/new"
        canCreate={canCreate}
      />
      {availability.engagement === "unknown" ? (
        <WorkflowEligibilityBanner
          state={availability.isError ? "error" : "loading"}
          message={
            availability.isError
              ? "Unable to check Campaign creation availability. Please try again."
              : "Checking Campaign creation availability..."
          }
          onRetry={() => void availability.refetch()}
        />
      ) : availability.engagement === "unavailable" ? (
        <WorkflowEligibilityBanner
          state="unavailable"
          message="Complete an Exploration Run with at least one company containing business hypotheses to create an Engagement Campaign."
        />
      ) : null}
      {query.isPending ? (
        <p
          className="text-muted-foreground rounded-lg border p-8 text-center text-sm"
          role="status"
        >
          Loading Engagement Campaigns…
        </p>
      ) : query.isError ? (
        <RetryPanel
          title="Campaigns could not be loaded"
          message={query.error.message}
          onRetry={() => void query.refetch()}
        />
      ) : query.data.items.length === 0 && query.data.total === 0 ? (
        <WorkflowEmptyState
          icon={WandSparkles}
          title="No Engagement Campaigns yet"
          description="Your Engagement Campaigns will appear here."
        />
      ) : (
        <div className="overflow-hidden rounded-lg border">
          {query.data.items.length === 0 ? (
            <p className="text-muted-foreground p-6 text-center text-sm">
              No Campaigns on this page. Use Previous to view earlier Campaigns.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[900px] text-left text-sm">
                <thead className="bg-muted/50 text-muted-foreground border-b text-xs">
                  <tr>
                    <th className="px-4 py-3 font-medium" scope="col">
                      Campaign
                    </th>
                    <th className="px-4 py-3 font-medium" scope="col">
                      Exploration Campaign
                    </th>
                    <th className="px-4 py-3 font-medium" scope="col">
                      Description
                    </th>
                    <th className="px-4 py-3 font-medium" scope="col">
                      Runs
                    </th>
                    <th className="px-4 py-3 font-medium" scope="col">
                      Created
                    </th>
                    <th className="px-4 py-3" scope="col">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {query.data.items.map((campaign) => (
                    <tr className="hover:bg-muted/20" key={campaign.id}>
                      <td className="px-4 py-3 font-medium">
                        <Link
                          className="hover:underline"
                          href={`/engagements/${campaign.id}`}
                        >
                          {campaign.name}
                        </Link>
                      </td>
                      <td className="px-4 py-3">
                        <Link
                          className="hover:underline"
                          href={`/explorations/${campaign.exploration.id}`}
                        >
                          {campaign.exploration.name}
                        </Link>
                      </td>
                      <td className="text-muted-foreground max-w-80 px-4 py-3">
                        <span className="line-clamp-2">
                          {campaign.description || "—"}
                        </span>
                      </td>
                      <td className="px-4 py-3 tabular-nums">
                        {campaign.run_count}
                      </td>
                      <td className="px-4 py-3 whitespace-nowrap">
                        {formatDate(campaign.created_at)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Link
                          className="text-primary text-sm font-medium hover:underline"
                          href={`/engagements/${campaign.id}`}
                        >
                          Open
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <PageNavigation
            total={query.data.total}
            offset={query.data.offset}
            limit={query.data.limit}
            onChange={setOffset}
          />
        </div>
      )}
    </section>
  );
}
