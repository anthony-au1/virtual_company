"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { Button, buttonVariants } from "@/components/ui/button";
import {
  deleteEngagementCampaign,
  getEngagementCampaign,
  listEngagementRuns,
  updateEngagementCampaign,
} from "@/features/engagement/api/engagements";
import {
  engagementCampaignQueryKey,
  engagementCampaignsRootQueryKey,
  engagementRunsQueryKey,
} from "@/features/engagement/query-keys";
import {
  PAGE_SIZE,
  PageHeader,
  PageNavigation,
  RetryPanel,
  RunStatus,
} from "@/features/engagement/components/shared";
import { apiErrorMessages } from "@/lib/api/client";
import { formatDate } from "@/lib/format-date";
import { cn } from "@/lib/utils";

export function EngagementCampaignDetailsPage({
  campaignId,
}: {
  campaignId: string;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [runOffset, setRunOffset] = useState(0);
  const [editing, setEditing] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const submitLock = useRef(false);
  const campaignQuery = useQuery({
    queryKey: engagementCampaignQueryKey(campaignId),
    queryFn: () => getEngagementCampaign(campaignId),
  });
  const runsQuery = useQuery({
    queryKey: engagementRunsQueryKey(campaignId, PAGE_SIZE, runOffset),
    queryFn: () =>
      listEngagementRuns(campaignId, { limit: PAGE_SIZE, offset: runOffset }),
  });
  const updateMutation = useMutation({
    mutationFn: ({
      id,
      payload,
    }: {
      id: string;
      payload: { name: string; description: string | null };
    }) => updateEngagementCampaign(id, payload),
    onSuccess: async (campaign) => {
      queryClient.setQueryData(
        engagementCampaignQueryKey(campaignId),
        campaign,
      );
      await queryClient.invalidateQueries({
        queryKey: engagementCampaignsRootQueryKey,
      });
      setEditing(false);
    },
  });
  const deleteMutation = useMutation({
    mutationFn: () => deleteEngagementCampaign(campaignId),
    onSuccess: async () => {
      setConfirmingDelete(false);
      queryClient.removeQueries({
        queryKey: engagementCampaignQueryKey(campaignId),
      });
      await queryClient.invalidateQueries({
        queryKey: engagementCampaignsRootQueryKey,
      });
      router.push("/engagements");
    },
  });

  if (campaignQuery.isPending) {
    return (
      <p
        className="text-muted-foreground mx-auto max-w-5xl rounded-lg border p-8 text-center text-sm"
        role="status"
      >
        Loading Campaign…
      </p>
    );
  }
  if (campaignQuery.isError) {
    return (
      <section className="mx-auto max-w-5xl">
        <Link
          className="text-muted-foreground text-sm hover:underline"
          href="/engagements"
        >
          ← Campaigns
        </Link>
        <RetryPanel
          title="Campaign could not be loaded"
          message={campaignQuery.error.message}
          onRetry={() => void campaignQuery.refetch()}
        />
      </section>
    );
  }
  const campaign = campaignQuery.data;

  function beginEdit() {
    setName(campaign.name);
    setDescription(campaign.description ?? "");
    updateMutation.reset();
    setEditing(true);
  }

  return (
    <section className="mx-auto max-w-7xl" aria-labelledby="page-title">
      <Link
        className="text-muted-foreground hover:text-foreground mb-4 inline-flex items-center gap-1 text-sm hover:underline"
        href="/engagements"
      >
        <ArrowLeft aria-hidden="true" className="size-4" /> Campaigns
      </Link>
      <PageHeader
        eyebrow="Campaign workspace"
        title={campaign.name}
        description={campaign.description || "No description provided."}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button onClick={beginEdit} variant="outline">
              Edit Campaign
            </Button>
            <Link
              className={cn(buttonVariants())}
              href={`/engagements/${campaignId}/runs/new`}
            >
              <Plus aria-hidden="true" data-icon="inline-start" /> Generate
              Strategies
            </Link>
            <Button
              disabled={deleteMutation.isPending || campaign.run_count > 0}
              onClick={() => {
                deleteMutation.reset();
                setConfirmingDelete(true);
              }}
              variant="destructive"
            >
              Delete Campaign
            </Button>
          </div>
        }
      />
      <div className="mb-6 grid gap-3 rounded-lg border p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Detail
          label="Exploration Campaign"
          value={
            <Link
              className="text-primary hover:underline"
              href={`/explorations/${campaign.exploration.id}`}
            >
              {campaign.exploration.name}
            </Link>
          }
        />
        <Detail label="Engagement Runs" value={String(campaign.run_count)} />
        <Detail label="Created" value={formatDate(campaign.created_at)} />
        <Detail label="Updated" value={formatDate(campaign.updated_at)} />
      </div>
      {campaign.run_count > 0 ? (
        <p className="text-muted-foreground mb-5 text-xs">
          Campaigns with Engagement Runs cannot be deleted.
        </p>
      ) : null}

      {editing ? (
        <form
          className="mb-6 space-y-3 rounded-lg border p-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (submitLock.current || updateMutation.isPending || !name.trim())
              return;
            submitLock.current = true;
            updateMutation.mutate(
              {
                id: campaignId,
                payload: {
                  name: name.trim(),
                  description: description.trim() || null,
                },
              },
              {
                onSettled: () => {
                  submitLock.current = false;
                },
              },
            );
          }}
        >
          <h2 className="font-semibold">Edit Campaign</h2>
          <label
            className="block text-sm font-medium"
            htmlFor="edit-engagement-name"
          >
            Campaign name
            <input
              id="edit-engagement-name"
              maxLength={255}
              value={name}
              onChange={(event) => setName(event.target.value)}
              className="border-input bg-background mt-1 block h-9 w-full rounded-md border px-3"
            />
          </label>
          <label
            className="block text-sm font-medium"
            htmlFor="edit-engagement-description"
          >
            Description
            <textarea
              id="edit-engagement-description"
              rows={3}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              className="border-input bg-background mt-1 block w-full rounded-md border px-3 py-2"
            />
          </label>
          {updateMutation.isError ? (
            <ErrorList error={updateMutation.error} />
          ) : null}
          <p className="text-muted-foreground text-xs">
            The associated Exploration Campaign is read-only.
          </p>
          <div className="flex justify-end gap-2">
            <Button
              disabled={updateMutation.isPending}
              onClick={() => setEditing(false)}
              type="button"
              variant="outline"
            >
              Cancel
            </Button>
            <Button
              disabled={updateMutation.isPending || !name.trim()}
              type="submit"
            >
              {updateMutation.isPending ? "Saving…" : "Save changes"}
            </Button>
          </div>
        </form>
      ) : null}

      <section
        aria-labelledby="history-title"
        className="overflow-hidden rounded-lg border"
      >
        <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3">
          <div>
            <h2 id="history-title" className="font-semibold">
              Engagement Run history
            </h2>
            <p className="text-muted-foreground mt-1 text-xs">
              {campaign.run_count} {campaign.run_count === 1 ? "Run" : "Runs"}{" "}
              total
            </p>
          </div>
          <Link
            className={cn(buttonVariants({ variant: "outline", size: "sm" }))}
            href={`/engagements/${campaignId}/runs/new`}
          >
            Create Run
          </Link>
        </div>
        {runsQuery.isPending ? (
          <p role="status" className="text-muted-foreground p-5 text-sm">
            Loading Engagement Run history…
          </p>
        ) : runsQuery.isError ? (
          <div className="p-4">
            <RetryPanel
              title="Run history could not be loaded"
              message={runsQuery.error.message}
              onRetry={() => void runsQuery.refetch()}
            />
          </div>
        ) : runsQuery.data.items.length === 0 && runsQuery.data.total === 0 ? (
          <p className="text-muted-foreground p-6 text-sm">
            No Engagement Runs yet. Create a Run when you are ready to generate
            Strategies.
          </p>
        ) : (
          <>
            {runsQuery.data.items.length === 0 ? (
              <p className="text-muted-foreground p-5 text-sm">
                No Runs on this page. Use Previous to view later records.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[1050px] text-left text-sm">
                  <thead className="bg-muted/50 text-muted-foreground border-b text-xs">
                    <tr>
                      <th className="px-3 py-3 font-medium" scope="col">
                        Run
                      </th>
                      <th className="px-3 py-3 font-medium" scope="col">
                        Target company
                      </th>
                      <th className="px-3 py-3 font-medium" scope="col">
                        Source Exploration Run
                      </th>
                      <th className="px-3 py-3 font-medium" scope="col">
                        Status
                      </th>
                      <th className="px-3 py-3 font-medium" scope="col">
                        Hypotheses
                      </th>
                      <th className="px-3 py-3 font-medium" scope="col">
                        Strategies
                      </th>
                      <th className="px-3 py-3 font-medium" scope="col">
                        Started
                      </th>
                      <th className="px-3 py-3" scope="col">
                        Actions
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {runsQuery.data.items.map((run) => (
                      <tr className="hover:bg-muted/20" key={run.id}>
                        <td className="px-3 py-3 font-mono text-xs">
                          <Link
                            className="text-primary hover:underline"
                            href={`/engagements/${campaignId}/runs/${run.id}`}
                          >
                            {run.id.slice(0, 8)}
                          </Link>
                          <span className="text-muted-foreground mt-1 block">
                            Created {formatDate(run.created_at)}
                          </span>
                        </td>
                        <td className="px-3 py-3">
                          {run.target_companies.map((target) => (
                            <span className="block" key={target.id}>
                              {target.company_name}
                            </span>
                          ))}
                        </td>
                        <td className="px-3 py-3">
                          <Link
                            className="text-primary hover:underline"
                            href={`/explorations/${run.exploration_id}/runs/${run.source_exploration_run_id}`}
                          >
                            {run.source_exploration_run_id.slice(0, 8)}
                          </Link>
                          <span className="text-muted-foreground mt-1 block text-xs">
                            {run.exploration_name}
                          </span>
                        </td>
                        <td className="px-3 py-3">
                          <RunStatus status={run.status} />
                        </td>
                        <td className="px-3 py-3 tabular-nums">
                          {run.selected_hypothesis_count}
                        </td>
                        <td className="px-3 py-3 tabular-nums">
                          {run.generated_strategy_count}
                        </td>
                        <td className="px-3 py-3 whitespace-nowrap">
                          {formatDate(run.started_at)}
                        </td>
                        <td className="px-3 py-3">
                          <Link
                            className="text-primary hover:underline"
                            href={`/engagements/${campaignId}/runs/${run.id}`}
                          >
                            Details
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <PageNavigation
              total={runsQuery.data.total}
              offset={runsQuery.data.offset}
              limit={runsQuery.data.limit}
              onChange={setRunOffset}
            />
          </>
        )}
      </section>

      {confirmingDelete ? (
        <div className="bg-background/70 fixed inset-0 z-50 flex items-center justify-center p-4 backdrop-blur-sm">
          <section
            aria-labelledby="delete-engagement-title"
            aria-modal="true"
            className="bg-background w-full max-w-md rounded-lg border p-5 shadow-lg"
            role="alertdialog"
          >
            <h2 id="delete-engagement-title" className="font-semibold">
              Delete Engagement Campaign?
            </h2>
            <p className="text-muted-foreground mt-2 text-sm">
              This permanently deletes the Campaign. Campaigns containing
              Engagement Runs cannot be deleted. Run data is never deleted as a
              cascade.
            </p>
            {deleteMutation.isError ? (
              <ErrorList error={deleteMutation.error} />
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
                disabled={deleteMutation.isPending || campaign.run_count > 0}
                onClick={() => deleteMutation.mutate()}
                variant="destructive"
              >
                {deleteMutation.isPending ? "Deleting…" : "Delete Campaign"}
              </Button>
            </div>
          </section>
        </div>
      ) : null}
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

function ErrorList({ error }: { error: unknown }) {
  return (
    <ul
      className="text-destructive list-inside list-disc space-y-1 text-sm"
      role="alert"
    >
      {apiErrorMessages(error).map((message, index) => (
        <li key={`${index}-${message}`}>{message}</li>
      ))}
    </ul>
  );
}
