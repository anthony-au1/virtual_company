"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  deleteOutreachDraft,
  getEngagementRun,
  getEngagementStrategy,
  getOutreachDraft,
  listDiscoveredContacts,
  updateOutreachDraft,
  type OutreachDraft,
} from "@/features/engagement/api/engagements";
import {
  contactDiscoveryContactsQueryKey,
  engagementRunQueryKey,
  engagementStrategyQueryKey,
  outreachDraftQueryKey,
  outreachDraftsRootQueryKey,
} from "@/features/engagement/query-keys";
import {
  PageHeader,
  RetryPanel,
} from "@/features/engagement/components/shared";
import { apiErrorMessages, ApiError } from "@/lib/api/client";
import { formatDate } from "@/lib/format-date";

export function OutreachDraftDetailsPage({
  campaignId,
  runId,
  strategyId,
  discoveryRunId,
  draftId,
}: {
  campaignId: string;
  runId: string;
  strategyId: string;
  discoveryRunId: string;
  draftId: string;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [clipboardMessage, setClipboardMessage] = useState("");
  const draftKey = outreachDraftQueryKey(
    campaignId,
    runId,
    strategyId,
    discoveryRunId,
    draftId,
  );
  const collectionKey = outreachDraftsRootQueryKey(
    campaignId,
    runId,
    strategyId,
    discoveryRunId,
  );
  const draftQuery = useQuery({
    queryKey: draftKey,
    queryFn: () =>
      getOutreachDraft(campaignId, runId, strategyId, discoveryRunId, draftId),
  });
  const contactsQuery = useQuery({
    queryKey: contactDiscoveryContactsQueryKey(
      campaignId,
      runId,
      strategyId,
      discoveryRunId,
    ),
    queryFn: () =>
      listDiscoveredContacts(campaignId, runId, strategyId, discoveryRunId),
  });
  const runQuery = useQuery({
    queryKey: engagementRunQueryKey(campaignId, runId),
    queryFn: () => getEngagementRun(campaignId, runId),
  });
  const strategyQuery = useQuery({
    queryKey: engagementStrategyQueryKey(campaignId, runId, strategyId),
    queryFn: () => getEngagementStrategy(campaignId, runId, strategyId),
  });
  const updateMutation = useMutation({
    mutationFn: (payload: { subject: string | null; body: string }) =>
      updateOutreachDraft(
        campaignId,
        runId,
        strategyId,
        discoveryRunId,
        draftId,
        payload,
      ),
    retry: false,
    onSuccess: async (updatedDraft) => {
      queryClient.setQueryData(draftKey, updatedDraft);
      await queryClient.invalidateQueries({ queryKey: collectionKey });
    },
  });
  const deleteMutation = useMutation({
    mutationFn: () =>
      deleteOutreachDraft(
        campaignId,
        runId,
        strategyId,
        discoveryRunId,
        draftId,
      ),
    retry: false,
    onSuccess: async () => {
      setConfirmingDelete(false);
      queryClient.removeQueries({ queryKey: draftKey });
      await queryClient.invalidateQueries({ queryKey: collectionKey });
      router.push(discoveryHref(campaignId, runId, strategyId, discoveryRunId));
    },
  });

  if (draftQuery.isPending || runQuery.isPending || strategyQuery.isPending) {
    return (
      <p
        className="text-muted-foreground mx-auto max-w-4xl rounded-lg border p-8 text-center text-sm"
        role="status"
      >
        Loading persisted Outreach Draft…
      </p>
    );
  }
  if (
    (draftQuery.isError && !draftQuery.data) ||
    (runQuery.isError && !runQuery.data) ||
    (strategyQuery.isError && !strategyQuery.data)
  ) {
    const error =
      draftQuery.error ??
      strategyQuery.error ??
      runQuery.error ??
      new Error("Outreach Draft could not be loaded");
    return (
      <section className="mx-auto max-w-4xl">
        <RetryPanel
          title="Outreach Draft could not be loaded"
          message={error.message}
          onRetry={() => {
            void draftQuery.refetch();
            void runQuery.refetch();
            void strategyQuery.refetch();
          }}
        />
      </section>
    );
  }
  if (!draftQuery.data || !runQuery.data || !strategyQuery.data)
    return (
      <p
        className="text-muted-foreground mx-auto max-w-4xl p-8 text-center text-sm"
        role="status"
      >
        Loading persisted Outreach Draft…
      </p>
    );

  const draft = draftQuery.data;
  const contact = contactsQuery.data?.find(
    (item) => item.id === draft.contact_id,
  );
  return (
    <DraftEditor
      key={`${draft.id}:${draft.updated_at}`}
      campaignId={campaignId}
      runId={runId}
      strategyId={strategyId}
      discoveryRunId={discoveryRunId}
      draft={draft}
      contactName={contact?.full_name ?? draft.contact_id}
      campaignName={runQuery.data.engagement_name}
      strategyName={strategyQuery.data.name}
      confirmingDelete={confirmingDelete}
      clipboardMessage={clipboardMessage}
      setConfirmingDelete={setConfirmingDelete}
      setClipboardMessage={setClipboardMessage}
      updateMutation={updateMutation}
      deleteMutation={deleteMutation}
    />
  );
}

function DraftEditor({
  campaignId,
  runId,
  strategyId,
  discoveryRunId,
  draft,
  contactName,
  campaignName,
  strategyName,
  confirmingDelete,
  clipboardMessage,
  setConfirmingDelete,
  setClipboardMessage,
  updateMutation,
  deleteMutation,
}: {
  campaignId: string;
  runId: string;
  strategyId: string;
  discoveryRunId: string;
  draft: OutreachDraft;
  contactName: string;
  campaignName: string;
  strategyName: string;
  confirmingDelete: boolean;
  clipboardMessage: string;
  setConfirmingDelete: (value: boolean) => void;
  setClipboardMessage: (value: string) => void;
  updateMutation: ReturnType<
    typeof useMutation<
      OutreachDraft,
      Error,
      { subject: string | null; body: string }
    >
  >;
  deleteMutation: ReturnType<typeof useMutation<void, Error, void>>;
}) {
  const [subject, setSubject] = useState(draft.subject ?? "");
  const [body, setBody] = useState(draft.body);
  const [localError, setLocalError] = useState("");
  const [copyError, setCopyError] = useState("");
  const submitLockRef = useRef(false);
  const saving = updateMutation.isPending;
  const deleting = deleteMutation.isPending;

  async function copy(value: string, label: string) {
    setCopyError("");
    setClipboardMessage("");
    try {
      if (!navigator.clipboard?.writeText)
        throw new Error("Clipboard access is unavailable.");
      await navigator.clipboard.writeText(value);
      setClipboardMessage(`${label} copied.`);
    } catch {
      setCopyError(
        `Could not copy ${label.toLowerCase()}. Check browser clipboard permissions and try again.`,
      );
    }
  }

  function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitLockRef.current || saving) return;
    const normalizedBody = body.trim();
    const normalizedSubject = subject.trim();
    if (draft.channel === "EMAIL" && !normalizedSubject) {
      setLocalError("Email Drafts require a non-empty subject.");
      return;
    }
    if (!normalizedBody) {
      setLocalError("Message body cannot be empty.");
      return;
    }
    if (normalizedSubject.length > 200 || normalizedBody.length > 4000) {
      setLocalError(
        "Subject must be at most 200 characters and body at most 4,000 characters.",
      );
      return;
    }
    setLocalError("");
    submitLockRef.current = true;
    updateMutation.mutate(
      {
        subject: draft.channel === "EMAIL" ? normalizedSubject : null,
        body: normalizedBody,
      },
      {
        onSettled: () => {
          submitLockRef.current = false;
        },
      },
    );
  }

  return (
    <section className="mx-auto max-w-4xl" aria-labelledby="page-title">
      <nav
        aria-label="Breadcrumb"
        className="text-muted-foreground mb-4 text-sm"
      >
        <Link className="hover:underline" href="/engagements">
          Engagement
        </Link>
        <span aria-hidden="true"> / </span>
        <Link className="hover:underline" href={`/engagements/${campaignId}`}>
          {campaignName}
        </Link>
        <span aria-hidden="true"> / </span>
        <Link
          className="hover:underline"
          href={`/engagements/${campaignId}/runs/${runId}`}
        >
          Run {runId.slice(0, 8)}
        </Link>
        <span aria-hidden="true"> / </span>
        <Link
          className="hover:underline"
          href={`/engagements/${campaignId}/runs/${runId}/strategies/${strategyId}`}
        >
          {strategyName}
        </Link>
        <span aria-hidden="true"> / </span>
        <Link
          className="hover:underline"
          href={discoveryHref(campaignId, runId, strategyId, discoveryRunId)}
        >
          Contact Discovery
        </Link>
        <span aria-hidden="true"> / </span>
        <span>Draft</span>
      </nav>
      <PageHeader
        eyebrow={`${draft.channel} · ${draft.message_type.replace("_", " ")}`}
        title="Outreach Draft"
        description="Review and edit this persisted message. Saving or copying never sends it."
        actions={
          <Button
            disabled={deleting || saving}
            onClick={() => {
              deleteMutation.reset();
              setConfirmingDelete(true);
            }}
            variant="destructive"
          >
            <Trash2 aria-hidden="true" data-icon="inline-start" />
            Delete Draft
          </Button>
        }
      />

      <dl className="mb-5 grid gap-3 rounded-lg border p-4 sm:grid-cols-2">
        <Value label="Contact" value={contactName} />
        <Value label="Channel" value={draft.channel} />
        <Value label="Message type" value={draft.message_type} />
        <Value label="Created" value={formatDate(draft.created_at)} />
        <Value label="Updated" value={formatDate(draft.updated_at)} />
        <Value
          label="Reason"
          value={draft.reason || "No generation reason was persisted."}
        />
      </dl>

      <form className="space-y-4 rounded-lg border p-4" onSubmit={save}>
        {draft.channel === "EMAIL" ? (
          <label className="grid gap-1 text-sm font-medium">
            Subject
            <input
              className="bg-background h-10 rounded-md border px-3 font-normal"
              maxLength={200}
              required
              value={subject}
              onChange={(event) => setSubject(event.target.value)}
            />
          </label>
        ) : (
          <div>
            <p className="text-sm font-medium">Subject</p>
            <p className="text-muted-foreground mt-1 text-sm">
              Not used for LinkedIn Drafts.
            </p>
          </div>
        )}
        <label className="grid gap-1 text-sm font-medium">
          Message body
          <textarea
            className="bg-background min-h-48 rounded-md border p-3 font-normal"
            maxLength={4000}
            required
            value={body}
            onChange={(event) => setBody(event.target.value)}
          />
        </label>
        <p className="text-muted-foreground text-xs">
          {body.length} / 4,000 characters
          {draft.channel === "EMAIL"
            ? ` · Subject ${subject.length} / 200`
            : ""}
        </p>
        {localError || updateMutation.isError ? (
          <div className="text-destructive text-sm" role="alert">
            <p>
              {localError ||
                (updateMutation.error instanceof ApiError &&
                updateMutation.error.status === 409
                  ? "This Draft changed or is no longer editable. Refresh and review the persisted version."
                  : "Draft could not be saved.")}
            </p>
            {updateMutation.isError ? (
              <ul className="mt-1">
                {apiErrorMessages(updateMutation.error).map(
                  (message, index) => (
                    <li key={`${index}-${message}`}>{message}</li>
                  ),
                )}
              </ul>
            ) : null}
          </div>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <Button disabled={saving || deleting} type="submit">
            {saving ? "Saving…" : "Save Changes"}
          </Button>
          <Button
            disabled={saving || deleting}
            onClick={() => {
              setSubject(draft.subject ?? "");
              setBody(draft.body);
              setLocalError("");
              updateMutation.reset();
            }}
            type="button"
            variant="outline"
          >
            Cancel
          </Button>
          {draft.channel === "EMAIL" ? (
            <Button
              disabled={saving || deleting}
              onClick={() => void copy(subject, "Subject")}
              type="button"
              variant="outline"
            >
              <Copy aria-hidden="true" data-icon="inline-start" />
              Copy Subject
            </Button>
          ) : null}
          <Button
            disabled={saving || deleting}
            onClick={() => void copy(body, "Message body")}
            type="button"
            variant="outline"
          >
            <Copy aria-hidden="true" data-icon="inline-start" />
            Copy Message Body
          </Button>
        </div>
        {clipboardMessage ? (
          <p className="text-sm text-emerald-700" role="status">
            {clipboardMessage}
          </p>
        ) : null}
        {copyError ? (
          <p className="text-destructive text-sm" role="alert">
            {copyError}
          </p>
        ) : null}
      </form>

      {confirmingDelete ? (
        <div
          className="border-destructive/40 mt-4 rounded-lg border p-4"
          role="alertdialog"
          aria-labelledby="delete-draft-title"
          aria-describedby="delete-draft-description"
        >
          <h2 id="delete-draft-title" className="font-semibold">
            Delete this Draft?
          </h2>
          <p
            id="delete-draft-description"
            className="text-muted-foreground mt-1 text-sm"
          >
            This permanently removes this Draft only. It does not delete its
            contact or other Drafts.
          </p>
          {deleteMutation.isError ? (
            <div className="text-destructive mt-2 text-sm" role="alert">
              {apiErrorMessages(deleteMutation.error).join(" ")}
            </div>
          ) : null}
          <div className="mt-3 flex gap-2">
            <Button
              disabled={deleting}
              onClick={() => {
                if (submitLockRef.current || deleting) return;
                submitLockRef.current = true;
                deleteMutation.mutate(undefined, {
                  onSettled: () => {
                    submitLockRef.current = false;
                  },
                });
              }}
              variant="destructive"
            >
              {deleting ? "Deleting…" : "Delete Draft"}
            </Button>
            <Button
              disabled={deleting}
              onClick={() => setConfirmingDelete(false)}
              variant="outline"
            >
              Cancel
            </Button>
          </div>
        </div>
      ) : null}
    </section>
  );
}

function Value({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-muted-foreground text-xs">{label}</dt>
      <dd className="mt-1 text-sm break-words whitespace-pre-wrap">{value}</dd>
    </div>
  );
}

function discoveryHref(
  campaignId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
) {
  return `/engagements/${campaignId}/runs/${runId}/strategies/${strategyId}/contact-discovery-runs/${discoveryRunId}`;
}
