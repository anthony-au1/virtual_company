"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  createEngagementCampaign,
  type EngagementCampaign,
} from "@/features/engagement/api/engagements";
import {
  eligibleExplorationsQueryKey,
  engagementCampaignsRootQueryKey,
} from "@/features/engagement/query-keys";
import {
  PAGE_SIZE,
  PageHeader,
  PageNavigation,
  RetryPanel,
} from "@/features/engagement/components/shared";
import { listExplorations } from "@/features/exploration/api/explorations";
import { apiErrorMessages } from "@/lib/api/client";

export function EngagementCampaignFormPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<{ id: string; name: string } | null>(
    null,
  );
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [validation, setValidation] = useState<string[]>([]);
  const submitLock = useRef(false);
  const explorationsQuery = useQuery({
    queryKey: eligibleExplorationsQueryKey(PAGE_SIZE, offset),
    queryFn: () =>
      listExplorations({
        eligibleForEngagement: true,
        limit: PAGE_SIZE,
        offset,
      }),
  });
  const mutation = useMutation({
    mutationFn: createEngagementCampaign,
    onSuccess: async (campaign: EngagementCampaign) => {
      queryClient.setQueryData(["engagement-campaign", campaign.id], campaign);
      await queryClient.invalidateQueries({
        queryKey: engagementCampaignsRootQueryKey,
      });
      router.push(`/engagements/${campaign.id}`);
    },
    onError: (error) => setValidation(apiErrorMessages(error)),
    onSettled: () => {
      submitLock.current = false;
    },
  });

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitLock.current || mutation.isPending) return;
    const errors: string[] = [];
    if (!name.trim()) errors.push("Enter a Campaign name.");
    if (!selected?.id) errors.push("Select an eligible Exploration Campaign.");
    setValidation(errors);
    if (errors.length) return;
    submitLock.current = true;
    mutation.mutate({
      name: name.trim(),
      description: description.trim() || null,
      exploration_id: selected!.id,
    });
  }

  return (
    <section className="mx-auto max-w-5xl" aria-labelledby="page-title">
      <Link
        className="text-muted-foreground hover:text-foreground mb-4 inline-flex items-center gap-1 text-sm hover:underline"
        href="/engagements"
      >
        <ArrowLeft aria-hidden="true" className="size-4" /> Campaigns
      </Link>
      <PageHeader
        title="Create Engagement Campaign"
        description="Choose an eligible Exploration Campaign as the persisted source for future Engagement Runs. Campaign creation does not start Strategy Generation."
      />
      <form className="space-y-6" noValidate onSubmit={submit}>
        <section
          className="space-y-4 rounded-lg border p-5"
          aria-labelledby="details-heading"
        >
          <h2 id="details-heading" className="font-semibold">
            Campaign details
          </h2>
          <label
            className="block text-sm font-medium"
            htmlFor="engagement-name"
          >
            Campaign name
            <input
              id="engagement-name"
              autoComplete="off"
              maxLength={255}
              value={name}
              onChange={(event) => setName(event.target.value)}
              className="border-input bg-background focus-visible:ring-ring mt-1 block h-9 w-full rounded-md border px-3 text-sm outline-none focus-visible:ring-2"
            />
          </label>
          <label
            className="block text-sm font-medium"
            htmlFor="engagement-description"
          >
            Description{" "}
            <span className="text-muted-foreground font-normal">
              (optional)
            </span>
            <textarea
              id="engagement-description"
              rows={3}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              className="border-input bg-background focus-visible:ring-ring mt-1 block w-full rounded-md border px-3 py-2 text-sm outline-none focus-visible:ring-2"
            />
          </label>
        </section>

        <section className="space-y-3" aria-labelledby="exploration-heading">
          <div>
            <h2 id="exploration-heading" className="font-semibold">
              Associated Exploration Campaign
            </h2>
            <p className="text-muted-foreground mt-1 text-sm">
              Only Explorations with a completed Run, company, and persisted
              Hypothesis are shown.
            </p>
          </div>
          {explorationsQuery.isPending ? (
            <p
              className="text-muted-foreground rounded-lg border p-5 text-sm"
              role="status"
            >
              Loading eligible Explorations…
            </p>
          ) : explorationsQuery.isError ? (
            <RetryPanel
              title="Eligible Explorations could not be loaded"
              message={explorationsQuery.error.message}
              onRetry={() => void explorationsQuery.refetch()}
            />
          ) : explorationsQuery.data.items.length === 0 &&
            explorationsQuery.data.total === 0 ? (
            <p className="text-muted-foreground rounded-lg border border-dashed p-5 text-sm">
              No eligible Exploration Campaigns are available yet. Complete an
              Exploration Run with at least one company Hypothesis, then try
              again.
            </p>
          ) : (
            <div className="overflow-hidden rounded-lg border">
              {selected ? (
                <p
                  className="bg-muted/30 border-b px-4 py-2 text-sm"
                  aria-live="polite"
                >
                  Selected: <strong>{selected.name}</strong>
                </p>
              ) : null}
              {explorationsQuery.data.items.length === 0 ? (
                <p className="text-muted-foreground p-5 text-sm">
                  No Explorations on this page. Use Previous to browse earlier
                  eligible sources.
                </p>
              ) : (
                <ul className="divide-y">
                  {explorationsQuery.data.items.map((exploration) => (
                    <li key={exploration.id}>
                      <label className="hover:bg-muted/30 flex cursor-pointer items-start gap-3 p-4">
                        <input
                          type="radio"
                          name="exploration"
                          value={exploration.id}
                          checked={selected?.id === exploration.id}
                          onChange={() =>
                            setSelected({
                              id: exploration.id,
                              name: exploration.name,
                            })
                          }
                          className="accent-primary mt-1"
                        />
                        <span>
                          <span className="block font-medium">
                            {exploration.name}
                          </span>
                          <span className="text-muted-foreground mt-1 line-clamp-2 block text-xs">
                            {exploration.business_context}
                          </span>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
              )}
              <PageNavigation
                total={explorationsQuery.data.total}
                offset={explorationsQuery.data.offset}
                limit={explorationsQuery.data.limit}
                onChange={setOffset}
              />
            </div>
          )}
        </section>

        {validation.length ? (
          <ul
            className="text-destructive list-inside list-disc space-y-1 text-sm"
            role="alert"
          >
            {validation.map((error, index) => (
              <li key={`${index}-${error}`}>{error}</li>
            ))}
          </ul>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button
            disabled={mutation.isPending}
            onClick={() => router.push("/engagements")}
            type="button"
            variant="outline"
          >
            Cancel
          </Button>
          <Button
            disabled={
              mutation.isPending || !selected || explorationsQuery.isError
            }
            type="submit"
          >
            {mutation.isPending ? "Creating Campaign…" : "Create Campaign"}
          </Button>
        </div>
      </form>
    </section>
  );
}
