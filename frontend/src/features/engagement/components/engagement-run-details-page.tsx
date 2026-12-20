"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { UseQueryResult } from "@tanstack/react-query";
import { ArrowLeft, RefreshCw, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  deleteEngagementRun,
  getEngagementRun,
  listEngagementStrategies,
  type EngagementRunStatus,
  type EngagementStrategy,
} from "@/features/engagement/api/engagements";
import {
  engagementCampaignQueryKey,
  engagementCampaignsRootQueryKey,
  engagementRunQueryKey,
  engagementRunsQueryKey,
  engagementRunsCampaignQueryKey,
  engagementStrategiesQueryKey,
  engagementStrategiesRootQueryKey,
} from "@/features/engagement/query-keys";
import {
  PageHeader,
  RetryPanel,
  RunStatus,
  StrategyStatus,
} from "@/features/engagement/components/shared";
import { formatDate, formatDuration } from "@/lib/format-date";
import { apiErrorMessages, ApiError } from "@/lib/api/client";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function EngagementRunDetailsPage({
  campaignId,
  runId,
}: {
  campaignId: string;
  runId: string;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const submitLock = useRef(false);
  const query = useQuery({
    queryKey: engagementRunQueryKey(campaignId, runId),
    queryFn: () => getEngagementRun(campaignId, runId),
    refetchInterval: (current) => {
      const status = current.state.data?.status;
      return status &&
        !["COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"].includes(
          status,
        )
        ? 2500
        : false;
    },
  });
  const run = query.data;
  const strategiesQuery = useQuery({
    queryKey: engagementStrategiesQueryKey(campaignId, runId),
    queryFn: () => listEngagementStrategies(campaignId, runId),
    enabled: query.isSuccess,
  });
  const currentRunStatus = run?.status;
  const previousRun = useRef<
    { campaignId: string; runId: string; status: EngagementRunStatus } | undefined
  >(undefined);
  useEffect(() => {
    if (
      currentRunStatus &&
      previousRun.current?.campaignId === campaignId &&
      previousRun.current.runId === runId &&
      !isTerminal(previousRun.current.status) &&
      isTerminal(currentRunStatus)
    ) {
      void queryClient.invalidateQueries({
        queryKey: engagementStrategiesQueryKey(campaignId, runId),
      });
      void queryClient.invalidateQueries({
        queryKey: engagementRunsCampaignQueryKey(campaignId),
      });
    }
    if (currentRunStatus) {
      previousRun.current = { campaignId, runId, status: currentRunStatus };
    }
  }, [campaignId, currentRunStatus, queryClient, runId]);
  const deleteMutation = useMutation({
    mutationFn: () => deleteEngagementRun(campaignId, runId),
    onSuccess: async () => {
      setConfirmingDelete(false);
      queryClient.removeQueries({
        queryKey: engagementRunQueryKey(campaignId, runId),
      });
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: engagementCampaignQueryKey(campaignId),
        }),
        queryClient.invalidateQueries({
          queryKey: engagementCampaignsRootQueryKey,
        }),
        queryClient.invalidateQueries({
          queryKey: engagementRunsQueryKey(campaignId),
        }),
        queryClient.invalidateQueries({
          queryKey: engagementStrategiesRootQueryKey,
        }),
      ]);
      router.push(`/engagements/${campaignId}`);
    },
  });

  if (query.isPending)
    return (
      <p
        role="status"
        className="text-muted-foreground mx-auto max-w-5xl rounded-lg border p-8 text-center text-sm"
      >
        Loading persisted Run…
      </p>
    );
  if (query.isError && !query.data)
    return (
      <section className="mx-auto max-w-5xl">
        <Link
          className="text-muted-foreground mb-4 inline-flex items-center gap-1 text-sm hover:underline"
          href={`/engagements/${campaignId}`}
        >
          <ArrowLeft aria-hidden="true" className="size-4" /> Campaign
        </Link>
        <RetryPanel
          title="Engagement Run could not be loaded"
          message={query.error.message}
          onRetry={() => void query.refetch()}
        />
      </section>
    );

  if (!run) {
    return (
      <p
        role="status"
        className="text-muted-foreground mx-auto max-w-5xl rounded-lg border p-8 text-center text-sm"
      >
        Loading persisted Run…
      </p>
    );
  }

  const duration = formatDuration(run.started_at, run.completed_at);
  return (
    <section className="mx-auto max-w-5xl" aria-labelledby="page-title">
      <Link
        className="text-muted-foreground hover:text-foreground mb-4 inline-flex items-center gap-1 text-sm hover:underline"
        href={`/engagements/${campaignId}`}
      >
        <ArrowLeft aria-hidden="true" className="size-4" />{" "}
        {run.engagement_name}
      </Link>
      <PageHeader
        eyebrow="Persisted Engagement Run"
        title={`Run ${run.id.slice(0, 8)}`}
        description="This page is reconstructed from persisted Engagement and Exploration records and works on direct links and browser refresh."
        actions={
          <div className="flex flex-wrap gap-2">
            <Button
              onClick={() => void query.refetch()}
              size="sm"
              variant="outline"
            >
              <RefreshCw aria-hidden="true" data-icon="inline-start" /> Refresh
            </Button>
            <Button
              disabled={deleteMutation.isPending}
              onClick={() => {
                deleteMutation.reset();
                setConfirmingDelete(true);
              }}
              size="sm"
              variant="destructive"
            >
              <Trash2 aria-hidden="true" data-icon="inline-start" /> Delete Run
            </Button>
          </div>
        }
      />

      <section
        className="mb-5 rounded-lg border p-4"
        aria-labelledby="status-title"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2
              id="status-title"
              className="text-muted-foreground text-xs font-semibold tracking-wide uppercase"
            >
              Execution status
            </h2>
            <div className="mt-2 flex items-center gap-2">
              <RunStatus status={run.status} />
              {run.started_at ? (
                <span className="text-muted-foreground text-sm">
                  Started {formatDate(run.started_at)}
                </span>
              ) : (
                <span className="text-muted-foreground text-sm">
                  Not started
                </span>
              )}
            </div>
          </div>
          <dl className="grid gap-3 text-sm sm:grid-cols-2">
            <DateDetail label="Created" value={run.created_at} />
            <DateDetail label="Started" value={run.started_at} />
            <DateDetail label="Completed" value={run.completed_at} />
            <Detail label="Duration" value={duration ?? "—"} />
          </dl>
        </div>
        {run.error_message ? (
          <div
            className="border-destructive/30 mt-4 rounded-md border p-3"
            role="alert"
          >
            <h3 className="text-sm font-semibold">Execution information</h3>
            <p className="text-destructive mt-1 text-sm whitespace-pre-wrap">
              {run.error_message}
            </p>
          </div>
        ) : null}
        {query.isRefetchError ? (
          <div
            className="mt-3 flex items-center justify-between gap-3"
            role="alert"
          >
            <p className="text-destructive text-xs">
              Latest status could not be refreshed. Showing the last persisted
              response.
            </p>
            <Button
              onClick={() => void query.refetch()}
              size="sm"
              variant="outline"
            >
              Retry
            </Button>
          </div>
        ) : null}
      </section>

      <div className="grid gap-5 lg:grid-cols-2">
        <section
          className="rounded-lg border p-4"
          aria-labelledby="provenance-title"
        >
          <h2 id="provenance-title" className="mb-3 font-semibold">
            Persisted source
          </h2>
          <dl className="space-y-3">
            <Detail
              label="Engagement Campaign"
              value={
                <Link
                  className="text-primary hover:underline"
                  href={`/engagements/${campaignId}`}
                >
                  {run.engagement_name}
                </Link>
              }
            />
            <Detail
              label="Exploration Campaign"
              value={
                <Link
                  className="text-primary hover:underline"
                  href={`/explorations/${run.exploration_id}`}
                >
                  {run.exploration_name}
                </Link>
              }
            />
            <Detail
              label="Source Exploration Run"
              value={
                <Link
                  className="text-primary font-mono hover:underline"
                  href={`/explorations/${run.exploration_id}/runs/${run.source_exploration_run_id}`}
                >
                  {run.source_exploration_run_id}
                </Link>
              }
            />
            <Detail
              label="Source Run status"
              value={<RunStatus status={run.source_exploration_run_status} />}
            />
            <DateDetail
              label="Source Run started"
              value={run.source_exploration_run_started_at}
            />
            <DateDetail
              label="Source Run completed"
              value={run.source_exploration_run_completed_at}
            />
          </dl>
        </section>
        <section
          className="rounded-lg border p-4"
          aria-labelledby="configuration-title"
        >
          <h2 id="configuration-title" className="mb-3 font-semibold">
            Run configuration
          </h2>
          <dl className="space-y-3">
            <Detail
              label="Strategy generation limit"
              value={String(run.max_strategies)}
            />
            <Detail
              label="Selected Hypotheses"
              value={String(run.selected_hypothesis_count)}
            />
            <Detail
              label="Generated Strategies"
              value={String(run.generated_strategy_count)}
            />
          </dl>
        </section>
      </div>

      <section
        className="mt-5 rounded-lg border p-4"
        aria-labelledby="target-title"
      >
        <h2 id="target-title" className="mb-3 font-semibold">
          Selected target and Hypotheses
        </h2>
        <div className="space-y-4">
          {run.targets.map((target) => (
            <article className="bg-muted/20 rounded-md p-4" key={target.id}>
              <h3 className="font-medium">{target.company_name}</h3>
              <p className="text-muted-foreground mt-1 text-xs">
                Company record {target.company_id}
              </p>
              <p className="text-muted-foreground mt-1 text-xs">
                Exploration company record {target.exploration_company_id}
              </p>
              <h4 className="mt-4 text-xs font-semibold tracking-wide uppercase">
                Selected Hypotheses
              </h4>
              {target.hypotheses.length ? (
                <ol className="mt-2 list-inside list-decimal space-y-2 text-sm">
                  {target.hypotheses.map((hypothesis) => (
                    <li key={hypothesis.id}>
                      {hypothesis.statement}
                      <span className="text-muted-foreground ml-2 font-mono text-[10px]">
                        {hypothesis.id.slice(0, 8)}
                      </span>
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="text-muted-foreground mt-2 text-sm">
                  No Hypotheses were persisted on this target.
                </p>
              )}
            </article>
          ))}
        </div>
      </section>

      <EngagementStrategiesSection
        campaignId={campaignId}
        runId={runId}
        status={run.status}
        query={strategiesQuery}
      />

      {confirmingDelete ? (
        <div className="bg-background/70 fixed inset-0 z-50 flex items-center justify-center p-4 backdrop-blur-sm">
          <section
            aria-labelledby="delete-engagement-run-title"
            aria-modal="true"
            className="bg-background w-full max-w-md rounded-lg border p-5 shadow-lg"
            role="alertdialog"
          >
            <h2 id="delete-engagement-run-title" className="font-semibold">
              Delete Engagement Run?
            </h2>
            <p className="text-muted-foreground mt-2 text-sm">
              Runs cannot be deleted while execution is active or while any
              Strategy or Contact Discovery history remains. No related records
              will be cascade-deleted.
            </p>
            {deleteMutation.isError ? (
              <MutationError error={deleteMutation.error} resource="Run" />
            ) : null}
            <div className="mt-5 flex justify-end gap-2">
              <Button
                disabled={deleteMutation.isPending}
                onClick={() => setConfirmingDelete(false)}
                variant="outline"
              >
                Cancel
              </Button>
              <Button
                disabled={deleteMutation.isPending}
                onClick={() => {
                  if (submitLock.current || deleteMutation.isPending) return;
                  submitLock.current = true;
                  deleteMutation.mutate(undefined, {
                    onSettled: () => {
                      submitLock.current = false;
                    },
                  });
                }}
                variant="destructive"
              >
                {deleteMutation.isPending ? "Deleting…" : "Delete Run"}
              </Button>
            </div>
          </section>
        </div>
      ) : null}
    </section>
  );
}

type StrategyListQuery = UseQueryResult<EngagementStrategy[], Error>;

function EngagementStrategiesSection({
  campaignId,
  runId,
  status,
  query,
}: {
  campaignId: string;
  runId: string;
  status: EngagementRunStatus;
  query: StrategyListQuery;
}) {
  const running = !isTerminal(status);
  return (
    <section
      className="mt-5 overflow-hidden rounded-lg border"
      aria-labelledby="strategies-title"
    >
      <div className="border-b px-4 py-3">
        <h2 id="strategies-title" className="font-semibold">
          Generated Strategies
        </h2>
        <p className="text-muted-foreground mt-1 text-xs">
          Strategy Generation follows Run creation and does not start Contact
          Discovery.
        </p>
      </div>
      {query.isPending ? (
        <p className="text-muted-foreground p-5 text-sm" role="status">
          Loading Strategies…
        </p>
      ) : query.isError && !query.data ? (
        <div className="p-4">
          <RetryPanel
            title="Strategies could not be loaded"
            message={query.error.message}
            onRetry={() => void query.refetch()}
          />
        </div>
      ) : query.data.length === 0 ? (
        <p className="text-muted-foreground p-5 text-sm">
          {running
            ? "Strategy Generation is still running. Strategies will refresh automatically."
            : "No Strategies were generated for this Run."}
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[57rem] table-fixed text-left text-sm">
            <thead className="bg-muted/50 text-muted-foreground border-b text-xs">
              <tr>
                <th className="w-40 px-3 py-3 font-medium" scope="col">
                  Strategy
                </th>
                <th className="w-24 px-3 py-3 font-medium" scope="col">
                  Status
                </th>
                <th className="w-56 px-3 py-3 font-medium" scope="col">
                  Value proposition
                </th>
                <th className="w-40 px-3 py-3 font-medium" scope="col">
                  Created At
                </th>
                <th className="w-40 px-3 py-3 font-medium" scope="col">
                  Updated At
                </th>
                <th
                  className="w-28 px-4 py-3 text-right font-medium"
                  scope="col"
                >
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {query.data.map((strategy) => (
                <tr className="hover:bg-muted/20" key={strategy.id}>
                  <td className="px-3 py-3 font-medium">
                    <Link
                      className="text-primary hover:underline"
                      href={`/engagements/${campaignId}/runs/${runId}/strategies/${strategy.id}`}
                    >
                      {strategy.name}
                    </Link>
                  </td>
                  <td className="px-3 py-3">
                    <StrategyStatus status={strategy.status} />
                  </td>
                  <td className="text-muted-foreground max-w-sm truncate px-3 py-3">
                    {strategy.value_proposition}
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    {formatDate(strategy.created_at)}
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    {formatDate(strategy.updated_at)}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link
                      className={cn(
                        buttonVariants({ variant: "outline", size: "sm" }),
                      )}
                      href={`/engagements/${campaignId}/runs/${runId}/strategies/${strategy.id}`}
                    >
                      View
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {query.isRefetchError ? (
        <p className="text-destructive border-t p-3 text-xs" role="alert">
          Latest Strategy status could not be refreshed. Showing the last
          available results.
        </p>
      ) : null}
    </section>
  );
}

function MutationError({
  error,
  resource,
}: {
  error: unknown;
  resource: string;
}) {
  const conflict = error instanceof ApiError && error.status === 409;
  return (
    <div className="mt-3" role="alert">
      {conflict ? (
        <p className="text-sm font-medium">
          This {resource} has dependent workflow history or its state changed.
          Refresh the page and resolve the dependency before retrying.
        </p>
      ) : null}
      <ul className="text-destructive mt-1 space-y-1 text-sm">
        {apiErrorMessages(error).map((message, index) => (
          <li key={`${index}-${message}`}>{message}</li>
        ))}
      </ul>
    </div>
  );
}

function isTerminal(status: EngagementRunStatus): boolean {
  return ["COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"].includes(
    status,
  );
}

function Detail({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-muted-foreground text-xs">{label}</dt>
      <dd className="mt-1 text-sm">{value}</dd>
    </div>
  );
}

function DateDetail({ label, value }: { label: string; value: string | null }) {
  return <Detail label={label} value={formatDate(value)} />;
}
