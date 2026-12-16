"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { Button, buttonVariants } from "@/components/ui/button";
import { ContactDiscoveryRunsSection } from "@/features/engagement/components/contact-discovery-runs-section";
import {
  approveEngagementStrategy,
  deleteEngagementStrategy,
  discardEngagementStrategy,
  getEngagementRun,
  getEngagementStrategy,
  type EngagementStrategy,
} from "@/features/engagement/api/engagements";
import {
  engagementRunQueryKey,
  engagementRunsRootQueryKey,
  engagementStrategyQueryKey,
  engagementStrategiesQueryKey,
} from "@/features/engagement/query-keys";
import {
  PageHeader,
  RetryPanel,
  StrategyStatus,
} from "@/features/engagement/components/shared";
import { apiErrorMessages, ApiError } from "@/lib/api/client";
import { formatDate } from "@/lib/format-date";
import { cn } from "@/lib/utils";

type LifecycleAction = "approve" | "discard";

export function EngagementStrategyDetailsPage({
  campaignId,
  runId,
  strategyId,
}: {
  campaignId: string;
  runId: string;
  strategyId: string;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const submitLock = useRef(false);
  const [confirmAction, setConfirmAction] = useState<
    "discard" | "delete" | null
  >(null);
  const strategyKey = engagementStrategyQueryKey(campaignId, runId, strategyId);
  const strategyQuery = useQuery({
    queryKey: strategyKey,
    queryFn: () => getEngagementStrategy(campaignId, runId, strategyId),
  });
  const runQuery = useQuery({
    queryKey: engagementRunQueryKey(campaignId, runId),
    queryFn: () => getEngagementRun(campaignId, runId),
  });
  const lifecycleMutation = useMutation({
    mutationFn: (action: LifecycleAction) =>
      action === "approve"
        ? approveEngagementStrategy(campaignId, runId, strategyId)
        : discardEngagementStrategy(campaignId, runId, strategyId),
    onSuccess: async (strategy) => {
      queryClient.setQueryData<EngagementStrategy>(strategyKey, strategy);
      setConfirmAction(null);
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: engagementStrategiesQueryKey(campaignId, runId),
        }),
        queryClient.invalidateQueries({
          queryKey: engagementRunsRootQueryKey,
        }),
      ]);
    },
  });
  const deleteMutation = useMutation({
    mutationFn: () => deleteEngagementStrategy(campaignId, runId, strategyId),
    onSuccess: async () => {
      setConfirmAction(null);
      queryClient.removeQueries({ queryKey: strategyKey });
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: engagementStrategiesQueryKey(campaignId, runId),
        }),
        queryClient.invalidateQueries({
          queryKey: engagementRunQueryKey(campaignId, runId),
        }),
        queryClient.invalidateQueries({
          queryKey: engagementRunsRootQueryKey,
        }),
      ]);
      router.push(`/engagements/${campaignId}/runs/${runId}`);
    },
  });

  if (strategyQuery.isPending || runQuery.isPending) {
    return (
      <p
        role="status"
        className="text-muted-foreground mx-auto max-w-5xl rounded-lg border p-8 text-center text-sm"
      >
        Loading persisted Strategy…
      </p>
    );
  }
  if (
    (strategyQuery.isError && !strategyQuery.data) ||
    (runQuery.isError && !runQuery.data)
  ) {
    const error =
      strategyQuery.error ??
      runQuery.error ??
      new Error("Strategy could not be loaded");
    return (
      <section className="mx-auto max-w-5xl">
        <Link
          className="text-muted-foreground mb-4 inline-flex items-center gap-1 text-sm hover:underline"
          href={`/engagements/${campaignId}/runs/${runId}`}
        >
          <ArrowLeft aria-hidden="true" className="size-4" /> Parent Run
        </Link>
        <RetryPanel
          title="Strategy could not be loaded"
          message={error.message}
          onRetry={() => {
            void strategyQuery.refetch();
            void runQuery.refetch();
          }}
        />
      </section>
    );
  }

  if (!strategyQuery.data || !runQuery.data) {
    return (
      <p
        role="status"
        className="text-muted-foreground mx-auto max-w-5xl rounded-lg border p-8 text-center text-sm"
      >
        Loading persisted Strategy…
      </p>
    );
  }

  const strategy = strategyQuery.data;
  const run = runQuery.data;
  const proposed = strategy.status === "PROPOSED";
  const pending = lifecycleMutation.isPending || deleteMutation.isPending;

  function update(action: LifecycleAction) {
    if (
      !strategy ||
      strategy.status !== "PROPOSED" ||
      submitLock.current ||
      pending
    )
      return;
    if (action === "discard") {
      setConfirmAction("discard");
      return;
    }
    submitLock.current = true;
    lifecycleMutation.mutate(action, {
      onSettled: () => {
        submitLock.current = false;
      },
    });
  }

  function confirm() {
    if (submitLock.current || pending) return;
    submitLock.current = true;
    if (confirmAction === "discard") {
      lifecycleMutation.mutate("discard", {
        onSettled: () => {
          submitLock.current = false;
        },
      });
    } else if (confirmAction === "delete") {
      deleteMutation.mutate(undefined, {
        onSettled: () => {
          submitLock.current = false;
        },
      });
    } else {
      submitLock.current = false;
    }
  }

  return (
    <section className="mx-auto max-w-5xl" aria-labelledby="page-title">
      <nav
        aria-label="Breadcrumb"
        className="text-muted-foreground mb-4 text-sm"
      >
        <Link className="hover:underline" href="/engagements">
          Engagement
        </Link>
        <span aria-hidden="true"> / </span>
        <Link className="hover:underline" href={`/engagements/${campaignId}`}>
          {run.engagement_name}
        </Link>
        <span aria-hidden="true"> / </span>
        <Link
          className="hover:underline"
          href={`/engagements/${campaignId}/runs/${runId}`}
        >
          Run {run.id.slice(0, 8)}
        </Link>
        <span aria-hidden="true"> / </span>
        <span>Strategy</span>
      </nav>
      <PageHeader
        eyebrow="Persisted Engagement Strategy"
        title={strategy.name}
        description="Review the generated Strategy and its persisted Hypothesis references."
        actions={
          <div className="flex flex-wrap gap-2">
            {proposed ? (
              <>
                <Button
                  disabled={pending}
                  onClick={() => update("approve")}
                  size="sm"
                >
                  {lifecycleMutation.isPending &&
                  lifecycleMutation.variables === "approve"
                    ? "Approving…"
                    : "Approve"}
                </Button>
                <Button
                  disabled={pending}
                  onClick={() => update("discard")}
                  size="sm"
                  variant="outline"
                >
                  Discard
                </Button>
              </>
            ) : null}
            <Button
              disabled={pending}
              onClick={() => {
                lifecycleMutation.reset();
                deleteMutation.reset();
                setConfirmAction("delete");
              }}
              size="sm"
              variant="destructive"
            >
              <Trash2 aria-hidden="true" data-icon="inline-start" /> Delete
              Strategy
            </Button>
          </div>
        }
      />

      <div className="mb-5 flex flex-wrap items-center gap-3 rounded-lg border p-4">
        <StrategyStatus status={strategy.status} />
        <span className="text-muted-foreground text-sm">
          Created {formatDate(strategy.created_at)}
        </span>
        <span className="text-muted-foreground text-sm">
          Updated {formatDate(strategy.updated_at)}
        </span>
      </div>

      {lifecycleMutation.isError && confirmAction === null ? (
        <MutationError error={lifecycleMutation.error} action="lifecycle" />
      ) : null}
      {strategyQuery.isRefetchError ? (
        <p className="text-destructive mb-4 text-sm" role="alert">
          The latest Strategy state could not be refreshed.{" "}
          <button
            className="underline"
            onClick={() => void strategyQuery.refetch()}
          >
            Retry
          </button>
        </p>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <DetailPanel title="Value Proposition">
          <p className="text-sm leading-6 whitespace-pre-wrap">
            {strategy.value_proposition}
          </p>
        </DetailPanel>
        <DetailPanel title="Outreach Angle">
          <p className="text-sm leading-6 whitespace-pre-wrap">
            {strategy.outreach_angle}
          </p>
        </DetailPanel>
        <DetailPanel title="Target Roles">
          <ul className="space-y-3">
            {strategy.target_roles.map((role, index) => (
              <li
                className="rounded-md border p-3"
                key={`${role.role}-${index}`}
              >
                <div className="flex items-center justify-between gap-3">
                  <span className="font-medium">{role.role}</span>
                  <span className="text-muted-foreground text-xs">
                    Priority {role.priority}
                  </span>
                </div>
                <p className="text-muted-foreground mt-1 text-sm">
                  {role.reason}
                </p>
              </li>
            ))}
          </ul>
        </DetailPanel>
        <DetailPanel title="Reasoning">
          <p className="text-sm leading-6 whitespace-pre-wrap">
            {strategy.reasoning || "No reasoning was persisted."}
          </p>
        </DetailPanel>
        <DetailPanel title="Associated Hypotheses">
          {strategy.hypotheses.length ? (
            <ol className="list-inside list-decimal space-y-3">
              {strategy.hypotheses.map((hypothesis) => (
                <li className="text-sm leading-6" key={hypothesis.id}>
                  {hypothesis.statement}
                  <span className="text-muted-foreground ml-2 block font-mono text-[10px]">
                    {hypothesis.id}
                  </span>
                </li>
              ))}
            </ol>
          ) : (
            <p className="text-muted-foreground text-sm">
              No associated Hypotheses.
            </p>
          )}
        </DetailPanel>
      </div>

      <ContactDiscoveryRunsSection
        campaignId={campaignId}
        runId={runId}
        strategyId={strategyId}
        strategyStatus={strategy.status}
      />

      {confirmAction ? (
        <div className="bg-background/70 fixed inset-0 z-50 flex items-center justify-center p-4 backdrop-blur-sm">
          <section
            aria-labelledby="strategy-confirm-title"
            aria-modal="true"
            className="bg-background w-full max-w-md rounded-lg border p-5 shadow-lg"
            role="alertdialog"
          >
            <h2 id="strategy-confirm-title" className="font-semibold">
              {confirmAction === "delete"
                ? "Delete Strategy?"
                : "Discard Strategy?"}
            </h2>
            <p className="text-muted-foreground mt-2 text-sm">
              {confirmAction === "delete"
                ? "Deletion is permanent and is blocked while this Strategy has Contact Discovery history. No related records will be cascade-deleted."
                : "Discarding finalizes this proposed Strategy. It cannot later be approved."}
            </p>
            {confirmAction === "discard" && lifecycleMutation.isError ? (
              <MutationError
                error={lifecycleMutation.error}
                action="lifecycle"
              />
            ) : null}
            {confirmAction === "delete" && deleteMutation.isError ? (
              <MutationError error={deleteMutation.error} action="delete" />
            ) : null}
            <div className="mt-5 flex justify-end gap-2">
              <Button
                disabled={pending}
                onClick={() => setConfirmAction(null)}
                variant="outline"
              >
                Cancel
              </Button>
              <Button
                disabled={pending}
                onClick={confirm}
                variant={confirmAction === "delete" ? "destructive" : "default"}
              >
                {pending
                  ? "Saving…"
                  : confirmAction === "delete"
                    ? "Delete Strategy"
                    : "Discard Strategy"}
              </Button>
            </div>
          </section>
        </div>
      ) : null}
      <Link
        className={cn(buttonVariants({ variant: "outline" }), "mt-5")}
        href={`/engagements/${campaignId}/runs/${runId}`}
      >
        <ArrowLeft aria-hidden="true" data-icon="inline-start" /> Back to Run
      </Link>
    </section>
  );
}

function DetailPanel({
  title,
  children,
}: React.PropsWithChildren<{ title: string }>) {
  return (
    <section className="rounded-lg border p-4">
      <h2 className="mb-3 font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function MutationError({
  error,
  action,
}: {
  error: unknown;
  action: "lifecycle" | "delete";
}) {
  const conflict = error instanceof ApiError && error.status === 409;
  return (
    <div
      className="border-destructive/30 mb-4 rounded-lg border p-4"
      role="alert"
    >
      {conflict ? (
        <p className="text-sm font-medium">
          {action === "delete"
            ? "This Strategy has Contact Discovery history and cannot be deleted."
            : "This Strategy is no longer proposed. Refresh its persisted status before trying another lifecycle action."}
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
