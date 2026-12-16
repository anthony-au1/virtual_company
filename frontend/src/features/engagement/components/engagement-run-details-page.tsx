"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, RefreshCw } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { getEngagementRun } from "@/features/engagement/api/engagements";
import { engagementRunQueryKey } from "@/features/engagement/query-keys";
import {
  PageHeader,
  RetryPanel,
  RunStatus,
} from "@/features/engagement/components/shared";
import { formatDate, formatDuration } from "@/lib/format-date";

export function EngagementRunDetailsPage({
  campaignId,
  runId,
}: {
  campaignId: string;
  runId: string;
}) {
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

  const run = query.data;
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
          <Button
            onClick={() => void query.refetch()}
            size="sm"
            variant="outline"
          >
            <RefreshCw aria-hidden="true" data-icon="inline-start" /> Refresh
          </Button>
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
    </section>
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
