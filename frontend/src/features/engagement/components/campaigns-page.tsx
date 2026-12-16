"use client";

import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { listEngagementCampaigns } from "@/features/engagement/api/engagements";
import { engagementCampaignsQueryKey } from "@/features/engagement/query-keys";
import {
  PAGE_SIZE,
  PageHeader,
  PageNavigation,
  RetryPanel,
} from "@/features/engagement/components/shared";
import { useWorkflowAvailability } from "@/features/workflows/availability";
import { formatDate } from "@/lib/format-date";

export function EngagementCampaignsPage() {
  const router = useRouter();
  const availability = useWorkflowAvailability();
  const canCreate = availability.engagement === "available";
  const [offset, setOffset] = useState(0);
  const query = useQuery({
    queryKey: engagementCampaignsQueryKey(PAGE_SIZE, offset),
    queryFn: () => listEngagementCampaigns({ limit: PAGE_SIZE, offset }),
  });

  return (
    <section className="mx-auto max-w-7xl" aria-labelledby="page-title">
      <PageHeader
        title="Engagement Campaigns"
        description="Manage Engagement Campaigns linked to eligible Exploration Campaigns. Historical Campaigns remain available even when their source is no longer eligible."
        actions={
          <Button
            disabled={!canCreate}
            onClick={() => router.push("/engagements/new")}
            title={
              canCreate
                ? undefined
                : availability.engagement === "unknown"
                  ? "Checking whether an eligible Exploration source is available."
                  : "Complete an Exploration Run with a persisted Hypothesis to create an Engagement Campaign."
            }
          >
            <Plus aria-hidden="true" data-icon="inline-start" />
            Create Campaign
          </Button>
        }
      />
      {availability.engagement === "unknown" ? (
        <p
          className="text-muted-foreground mb-4 rounded-md border p-3 text-sm"
          role={availability.isError ? "alert" : "status"}
        >
          {availability.isError
            ? "Eligibility could not be checked. Campaign history remains available; retry the check before creating a Campaign."
            : "Checking for eligible Exploration data. Campaign history remains available."}
        </p>
      ) : availability.engagement === "unavailable" ? (
        <p
          className="text-muted-foreground mb-4 rounded-md border p-3 text-sm"
          role="status"
        >
          No eligible Exploration source is currently available. Historical
          Campaigns remain accessible; complete an eligible Exploration Run to
          create a new Campaign.
        </p>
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
        <div className="rounded-lg border border-dashed p-10 text-center">
          <h2 className="text-sm font-semibold">No Engagement Campaigns yet</h2>
          <p className="text-muted-foreground mt-1 text-sm">
            Create a Campaign to begin working with persisted Exploration
            results.
          </p>
        </div>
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
