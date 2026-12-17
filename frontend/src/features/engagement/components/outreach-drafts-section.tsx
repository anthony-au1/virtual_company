"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import Link from "next/link";

import { Button, buttonVariants } from "@/components/ui/button";
import {
  generateOutreachDrafts,
  listOutreachDrafts,
  type EngagementContact,
  type OutreachChannel,
  type OutreachDraftGeneration,
  type OutreachMessageType,
} from "@/features/engagement/api/engagements";
import {
  outreachDraftsQueryKey,
  outreachDraftsRootQueryKey,
} from "@/features/engagement/query-keys";
import {
  PAGE_SIZE,
  PageNavigation,
  RetryPanel,
} from "@/features/engagement/components/shared";
import { apiErrorMessages, ApiError } from "@/lib/api/client";
import { formatDate } from "@/lib/format-date";
import { cn } from "@/lib/utils";

type SelectedContact = Pick<EngagementContact, "id" | "full_name">;

export function OutreachDraftsSection({
  campaignId,
  runId,
  strategyId,
  discoveryRunId,
  contacts,
  selectedContacts,
  eligible,
  onSelectionChange,
}: {
  campaignId: string;
  runId: string;
  strategyId: string;
  discoveryRunId: string;
  contacts: EngagementContact[];
  selectedContacts: SelectedContact[];
  eligible: boolean;
  onSelectionChange: (contactIds: string[]) => void;
}) {
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [channel, setChannel] = useState<OutreachChannel>("EMAIL");
  const [messageType, setMessageType] =
    useState<OutreachMessageType>("INITIAL");
  const [generationState, setGenerationState] = useState<{
    discoveryRunId: string;
    result: OutreachDraftGeneration;
  } | null>(null);
  const generation =
    generationState?.discoveryRunId === discoveryRunId
      ? generationState.result
      : null;
  const submitLock = useRef(false);
  const rootKey = outreachDraftsRootQueryKey(
    campaignId,
    runId,
    strategyId,
    discoveryRunId,
  );
  const historyQuery = useQuery({
    queryKey: outreachDraftsQueryKey(
      campaignId,
      runId,
      strategyId,
      discoveryRunId,
      PAGE_SIZE,
      offset,
    ),
    queryFn: () =>
      listOutreachDrafts(campaignId, runId, strategyId, discoveryRunId, {
        limit: PAGE_SIZE,
        offset,
      }),
  });
  const generationMutation = useMutation({
    mutationFn: () =>
      generateOutreachDrafts(campaignId, runId, strategyId, discoveryRunId, {
        contact_ids: selectedContacts.map((contact) => contact.id),
        channel,
        message_type: messageType,
      }),
    retry: false,
    onSuccess: async (result) => {
      setGenerationState({ discoveryRunId, result });
      setOffset(0);
      onSelectionChange([]);
      await queryClient.invalidateQueries({ queryKey: rootKey });
    },
    onError: async (error) => {
      // A timeout or lost response does not prove the independent Draft
      // transactions rolled back. Reload persisted history before another try.
      if (isAmbiguousGenerationError(error)) {
        await queryClient.invalidateQueries({ queryKey: rootKey });
      }
    },
  });
  const contactNames = new Map(
    contacts.map((contact) => [contact.id, contact.full_name]),
  );
  const failedContacts =
    generation?.failures.map((failure) => failure.contact_id) ?? [];

  function generate() {
    if (
      !eligible ||
      !selectedContacts.length ||
      submitLock.current ||
      generationMutation.isPending
    )
      return;
    submitLock.current = true;
    generationMutation.reset();
    setGenerationState(null);
    generationMutation.mutate(undefined, {
      onSettled: () => {
        submitLock.current = false;
      },
    });
  }

  return (
    <section
      className="mt-5 overflow-hidden rounded-lg border"
      aria-labelledby="outreach-title"
    >
      <div className="border-b px-4 py-3">
        <h2 id="outreach-title" className="font-semibold">
          Outreach Drafts
        </h2>
        <p className="text-muted-foreground mt-1 text-xs">
          Generation is a synchronous provider operation and may take some time.
          Drafts are saved independently for each contact; no message is sent.
        </p>
      </div>

      {eligible ? (
        <div className="grid gap-3 border-b p-4 sm:grid-cols-4 sm:items-end">
          <label className="grid gap-1 text-sm">
            <span>Channel</span>
            <select
              className="bg-background h-9 rounded-md border px-2"
              value={channel}
              onChange={(event) =>
                setChannel(event.target.value as OutreachChannel)
              }
            >
              <option value="EMAIL">Email</option>
              <option value="LINKEDIN">LinkedIn</option>
            </select>
          </label>
          <label className="grid gap-1 text-sm">
            <span>Message type</span>
            <select
              className="bg-background h-9 rounded-md border px-2"
              value={messageType}
              onChange={(event) =>
                setMessageType(event.target.value as OutreachMessageType)
              }
            >
              <option value="INITIAL">Initial</option>
              <option value="FOLLOW_UP">Follow-up</option>
            </select>
          </label>
          <p className="text-muted-foreground text-xs sm:col-span-1">
            The backend enforces its configured batch limit. Selection and
            validation errors are preserved for correction.
          </p>
          <Button
            disabled={!selectedContacts.length || generationMutation.isPending}
            onClick={generate}
          >
            {generationMutation.isPending
              ? "Generating Drafts…"
              : `Generate Outreach (${selectedContacts.length})`}
          </Button>
          {generationMutation.isPending ? (
            <p
              className="text-muted-foreground text-sm sm:col-span-4"
              role="status"
            >
              Generating Drafts for {selectedContacts.length} contact
              {selectedContacts.length === 1 ? "" : "s"}. This can take a few
              minutes; keep this page open while the request completes.
            </p>
          ) : null}
        </div>
      ) : (
        <p className="text-muted-foreground border-b p-4 text-sm">
          New Draft generation requires a completed Contact Discovery Run under
          an approved Strategy. Existing Draft history remains available.
        </p>
      )}

      {generationMutation.isError ? (
        <div className="border-b p-4" role="alert">
          <p className="text-sm font-medium">
            {isAmbiguousGenerationError(generationMutation.error)
              ? "The generation response was not received. Existing Drafts have been refreshed because some may already have been persisted. Inspect the history before starting another generation."
              : "Generation was rejected. Review the response and correct the selections or request details before trying again."}
          </p>
          <ul className="text-destructive mt-2 space-y-1 text-sm">
            {apiErrorMessages(generationMutation.error).map(
              (message, index) => (
                <li key={`${index}-${message}`}>{message}</li>
              ),
            )}
          </ul>
        </div>
      ) : null}

      {generation ? (
        <div
          className="space-y-3 border-b p-4"
          role="status"
          aria-label="Generation results"
        >
          <p className="text-sm">
            Requested {generation.requested_count}; generated{" "}
            {generation.successful_count}; failed {generation.failed_count}.
          </p>
          {generation.failures.length ? (
            <div className="rounded-md border p-3">
              <h3 className="text-sm font-medium">Contact failures</h3>
              <ul className="mt-2 space-y-2 text-sm">
                {generation.failures.map((failure) => (
                  <li
                    className="flex flex-wrap items-start justify-between gap-2"
                    key={failure.contact_id}
                  >
                    <span>
                      <strong>
                        {contactNames.get(failure.contact_id) ??
                          failure.contact_id}
                      </strong>
                      : {failure.error}{" "}
                      <span className="text-muted-foreground">
                        ({failure.error_category})
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
              {eligible ? (
                <Button
                  className="mt-3"
                  onClick={() => onSelectionChange(failedContacts)}
                  size="sm"
                  variant="outline"
                >
                  Select failed contacts for another generation
                </Button>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}

      {historyQuery.isPending ? (
        <p className="text-muted-foreground p-5 text-sm" role="status">
          Loading Draft history…
        </p>
      ) : historyQuery.isError && !historyQuery.data ? (
        <div className="p-4">
          <RetryPanel
            title="Draft history could not be loaded"
            message={historyQuery.error.message}
            onRetry={() => void historyQuery.refetch()}
          />
        </div>
      ) : historyQuery.data.items.length === 0 ? (
        <p className="text-muted-foreground p-5 text-sm">
          No Outreach Drafts have been saved for this Contact Discovery Run.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] text-left text-sm">
            <thead className="bg-muted/50 text-muted-foreground border-b text-xs">
              <tr>
                <th className="px-3 py-3 font-medium" scope="col">
                  Contact
                </th>
                <th className="px-3 py-3 font-medium" scope="col">
                  Channel / Type
                </th>
                <th className="px-3 py-3 font-medium" scope="col">
                  Subject / Preview
                </th>
                <th className="px-3 py-3 font-medium" scope="col">
                  Created
                </th>
                <th className="px-3 py-3 font-medium" scope="col">
                  Updated
                </th>
                <th className="px-3 py-3 font-medium" scope="col">
                  Actions
                </th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {historyQuery.data.items.map((draft) => (
                <tr key={draft.id}>
                  <td className="px-3 py-3">
                    {contactNames.get(draft.contact_id) ?? draft.contact_id}
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    {draft.channel} · {draft.message_type.replace("_", " ")}
                  </td>
                  <td className="max-w-sm px-3 py-3">
                    {draft.subject ? (
                      <p className="font-medium">{draft.subject}</p>
                    ) : null}
                    <p className="text-muted-foreground line-clamp-2 whitespace-pre-wrap">
                      {draft.body}
                    </p>
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    {formatDate(draft.created_at)}
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap">
                    {formatDate(draft.updated_at)}
                  </td>
                  <td className="px-3 py-3">
                    <Link
                      className={cn(
                        buttonVariants({ variant: "outline", size: "sm" }),
                      )}
                      href={draftHref(
                        campaignId,
                        runId,
                        strategyId,
                        discoveryRunId,
                        draft.id,
                      )}
                    >
                      View / Edit
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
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

function isAmbiguousGenerationError(error: unknown): boolean {
  return !(error instanceof ApiError) || error.status >= 500;
}

function draftHref(
  campaignId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
  draftId: string,
) {
  return `/engagements/${campaignId}/runs/${runId}/strategies/${strategyId}/contact-discovery-runs/${discoveryRunId}/outreach-drafts/${draftId}`;
}
