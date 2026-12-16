"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { Button, buttonVariants } from "@/components/ui/button";
import {
  createContactDiscoveryRun,
  type ContactDiscoveryRun,
  type EngagementStrategyStatus,
  listContactDiscoveryRuns,
} from "@/features/engagement/api/engagements";
import {
  contactDiscoveryRunQueryKey,
  contactDiscoveryRunsHistoryRootQueryKey,
  contactDiscoveryRunsQueryKey,
} from "@/features/engagement/query-keys";
import {
  PAGE_SIZE,
  PageNavigation,
  RetryPanel,
  RunStatus,
} from "@/features/engagement/components/shared";
import { apiErrorMessages, ApiError } from "@/lib/api/client";
import { formatDate, formatDuration } from "@/lib/format-date";
import { cn } from "@/lib/utils";

export function ContactDiscoveryRunsSection({
  campaignId,
  runId,
  strategyId,
  strategyStatus,
}: {
  campaignId: string;
  runId: string;
  strategyId: string;
  strategyStatus: EngagementStrategyStatus;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const submitLock = useRef(false);
  const historyKey = contactDiscoveryRunsQueryKey(
    campaignId,
    runId,
    strategyId,
    PAGE_SIZE,
    offset,
  );
  const historyQuery = useQuery({
    queryKey: historyKey,
    queryFn: () =>
      listContactDiscoveryRuns(campaignId, runId, strategyId, {
        limit: PAGE_SIZE,
        offset,
      }),
  });
  const createMutation = useMutation({
    mutationFn: () => createContactDiscoveryRun(campaignId, runId, strategyId),
    retry: false,
    onSuccess: async (discoveryRun) => {
      setOffset(0);
      queryClient.setQueryData<ContactDiscoveryRun>(
        contactDiscoveryRunQueryKey(
          campaignId,
          runId,
          strategyId,
          discoveryRun.id,
        ),
        discoveryRun,
      );
      await queryClient.invalidateQueries({
        queryKey: contactDiscoveryRunsHistoryRootQueryKey(
          campaignId,
          runId,
          strategyId,
        ),
      });
      router.push(
        `/engagements/${campaignId}/runs/${runId}/strategies/${strategyId}/contact-discovery-runs/${discoveryRun.id}`,
      );
    },
  });
  const approved = strategyStatus === "APPROVED";

  return (
    <section
      className="mt-5 overflow-hidden rounded-lg border"
      aria-labelledby="discovery-history-title"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3">
        <div>
          <h2 id="discovery-history-title" className="font-semibold">
            Contact Discovery history
          </h2>
          <p className="text-muted-foreground mt-1 text-xs">
            Each search creates a new persisted Run and preserves earlier
            results.
          </p>
        </div>
        {approved ? (
          <Button
            disabled={createMutation.isPending}
            onClick={() => {
              if (submitLock.current || createMutation.isPending) return;
              submitLock.current = true;
              createMutation.reset();
              createMutation.mutate(undefined, {
                onSettled: () => {
                  submitLock.current = false;
                },
              });
            }}
            size="sm"
          >
            <Plus aria-hidden="true" data-icon="inline-start" />
            {createMutation.isPending
              ? "Creating Run…"
              : historyQuery.data?.total
                ? "Create another Run"
                : "Create Contact Discovery Run"}
          </Button>
        ) : (
          <p className="text-muted-foreground text-xs">
            Approve this Strategy to create a Contact Discovery Run.
          </p>
        )}
      </div>

      {createMutation.isError ? (
        <div className="border-b px-4 py-3" role="alert">
          {createMutation.error instanceof ApiError &&
          createMutation.error.status === 409 ? (
            <p className="text-sm font-medium">
              This Strategy cannot start Contact Discovery in its current state.
              Confirm it is still approved, then refresh before trying again.
            </p>
          ) : null}
          <ul className="text-destructive mt-1 space-y-1 text-sm">
            {apiErrorMessages(createMutation.error).map((message, index) => (
              <li key={`${index}-${message}`}>{message}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {historyQuery.isPending ? (
        <p className="text-muted-foreground p-5 text-sm" role="status">
          Loading Contact Discovery history…
        </p>
      ) : historyQuery.isError && !historyQuery.data ? (
        <div className="p-4">
          <RetryPanel
            title="Contact Discovery history could not be loaded"
            message={historyQuery.error.message}
            onRetry={() => void historyQuery.refetch()}
          />
        </div>
      ) : historyQuery.data.items.length === 0 &&
        historyQuery.data.total === 0 ? (
        <p className="text-muted-foreground p-5 text-sm">
          No Contact Discovery Runs yet.
        </p>
      ) : historyQuery.data.items.length === 0 ? (
        <p className="text-muted-foreground p-5 text-sm">
          No Runs on this page. Use Previous to view earlier records.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[850px] text-left text-sm">
            <thead className="bg-muted/50 text-muted-foreground border-b text-xs">
              <tr>
                <th className="px-3 py-3 font-medium" scope="col">
                  Run
                </th>
                <th className="px-3 py-3 font-medium" scope="col">
                  Status
                </th>
                <th className="px-3 py-3 font-medium" scope="col">
                  Contacts
                </th>
                <th className="px-3 py-3 font-medium" scope="col">
                  Started At
                </th>
                <th className="px-3 py-3 font-medium" scope="col">
                  Duration
                </th>
                <th className="px-3 py-3 font-medium" scope="col">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {historyQuery.data.items.map((discoveryRun) => (
                <tr className="hover:bg-muted/20" key={discoveryRun.id}>
                  <td className="px-3 py-3 font-mono text-xs">
                    <Link
                      className="text-primary hover:underline"
                      href={discoveryRunHref(
                        campaignId,
                        runId,
                        strategyId,
                        discoveryRun.id,
                      )}
                    >
                      {discoveryRun.id.slice(0, 8)}
                    </Link>
                    <span className="text-muted-foreground mt-1 block">
                      Created {formatDate(discoveryRun.created_at)}
                    </span>
                  </td>
                  <td className="px-3 py-3">
                    <RunStatus status={discoveryRun.status} />
                  </td>
                  <td className="px-3 py-3 tabular-nums">
                    {discoveryRun.contact_count}
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    {formatDate(discoveryRun.started_at)}
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    {formatDuration(
                      discoveryRun.started_at,
                      discoveryRun.completed_at,
                    ) ?? "—"}
                  </td>
                  <td className="px-3 py-3">
                    <Link
                      className={cn(
                        buttonVariants({ variant: "outline", size: "sm" }),
                      )}
                      href={discoveryRunHref(
                        campaignId,
                        runId,
                        strategyId,
                        discoveryRun.id,
                      )}
                    >
                      Open <ArrowRight aria-hidden="true" />
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {historyQuery.isRefetchError ? (
        <p className="text-destructive border-t px-4 py-3 text-xs" role="alert">
          The latest Contact Discovery history could not be refreshed. Showing
          the last available page.
        </p>
      ) : null}
      {historyQuery.data ? (
        <PageNavigation
          total={historyQuery.data.total}
          offset={offset}
          limit={historyQuery.data.limit}
          onChange={setOffset}
        />
      ) : null}
    </section>
  );
}

function discoveryRunHref(
  campaignId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
): string {
  return `/engagements/${campaignId}/runs/${runId}/strategies/${strategyId}/contact-discovery-runs/${discoveryRunId}`;
}
