"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, Play, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  executeContactDiscoveryRun,
  getContactDiscoveryRun,
  getEngagementRun,
  getEngagementStrategy,
  listDiscoveredContacts,
  type ContactDiscoveryRunStatus,
  type EngagementContact,
} from "@/features/engagement/api/engagements";
import { OutreachDraftsSection } from "@/features/engagement/components/outreach-drafts-section";
import {
  contactDiscoveryContactsQueryKey,
  contactDiscoveryRunQueryKey,
  contactDiscoveryRunsHistoryRootQueryKey,
  engagementRunQueryKey,
  engagementStrategyQueryKey,
} from "@/features/engagement/query-keys";
import {
  PageHeader,
  RetryPanel,
  RunStatus,
  StrategyStatus,
} from "@/features/engagement/components/shared";
import { apiErrorMessages, ApiError } from "@/lib/api/client";
import { formatDate, formatDuration } from "@/lib/format-date";

export function ContactDiscoveryRunDetailsPage({
  campaignId,
  runId,
  strategyId,
  discoveryRunId,
}: {
  campaignId: string;
  runId: string;
  strategyId: string;
  discoveryRunId: string;
}) {
  const queryClient = useQueryClient();
  const submitLock = useRef(false);
  const [contactSelection, setContactSelection] = useState<{
    discoveryRunId: string;
    contactIds: string[];
  }>({ discoveryRunId, contactIds: [] });
  const runKey = contactDiscoveryRunQueryKey(
    campaignId,
    runId,
    strategyId,
    discoveryRunId,
  );
  const contactsKey = contactDiscoveryContactsQueryKey(
    campaignId,
    runId,
    strategyId,
    discoveryRunId,
  );
  const discoveryQuery = useQuery({
    queryKey: runKey,
    queryFn: () =>
      getContactDiscoveryRun(campaignId, runId, strategyId, discoveryRunId),
    refetchInterval: (current) => {
      const discovery = current.state.data;
      if (!discovery || current.state.status === "error") return false;
      if (discovery.status === "RUNNING") return 2500;
      if (
        discovery.status === "QUEUED" &&
        discovery.workflow_execution_id !== null
      ) {
        return 2500;
      }
      return false;
    },
  });
  const runQuery = useQuery({
    queryKey: engagementRunQueryKey(campaignId, runId),
    queryFn: () => getEngagementRun(campaignId, runId),
  });
  const strategyQuery = useQuery({
    queryKey: engagementStrategyQueryKey(campaignId, runId, strategyId),
    queryFn: () => getEngagementStrategy(campaignId, runId, strategyId),
  });
  const contactsQuery = useQuery({
    queryKey: contactsKey,
    queryFn: () =>
      listDiscoveredContacts(campaignId, runId, strategyId, discoveryRunId),
    enabled: discoveryQuery.isSuccess,
  });
  const previousStatus = useRef<ContactDiscoveryRunStatus | undefined>(
    undefined,
  );
  useEffect(() => {
    const currentStatus = discoveryQuery.data?.status;
    if (
      currentStatus &&
      previousStatus.current !== undefined &&
      !isTerminal(previousStatus.current) &&
      isTerminal(currentStatus)
    ) {
      void queryClient.invalidateQueries({
        queryKey: contactDiscoveryContactsQueryKey(
          campaignId,
          runId,
          strategyId,
          discoveryRunId,
        ),
      });
      void queryClient.invalidateQueries({
        queryKey: contactDiscoveryRunsHistoryRootQueryKey(
          campaignId,
          runId,
          strategyId,
        ),
      });
    }
    if (currentStatus) previousStatus.current = currentStatus;
  }, [
    campaignId,
    discoveryQuery.data?.status,
    discoveryRunId,
    queryClient,
    runId,
    strategyId,
  ]);

  const executionMutation = useMutation({
    mutationFn: () =>
      executeContactDiscoveryRun(campaignId, runId, strategyId, discoveryRunId),
    retry: false,
    onSuccess: async (execution) => {
      queryClient.setQueryData(runKey, execution);
      await queryClient.invalidateQueries({
        queryKey: contactDiscoveryRunsHistoryRootQueryKey(
          campaignId,
          runId,
          strategyId,
        ),
      });
    },
  });

  async function refreshPersistedStatus() {
    const result = await discoveryQuery.refetch();
    if (result.isSuccess && executionMutation.isError) {
      executionMutation.reset();
    }
  }

  if (
    discoveryQuery.isPending ||
    runQuery.isPending ||
    strategyQuery.isPending
  ) {
    return (
      <p
        role="status"
        className="text-muted-foreground mx-auto max-w-5xl rounded-lg border p-8 text-center text-sm"
      >
        Loading persisted Contact Discovery Run…
      </p>
    );
  }
  if (
    (discoveryQuery.isError && !discoveryQuery.data) ||
    (runQuery.isError && !runQuery.data) ||
    (strategyQuery.isError && !strategyQuery.data)
  ) {
    const error =
      discoveryQuery.error ??
      runQuery.error ??
      strategyQuery.error ??
      new Error("Contact Discovery Run could not be loaded");
    return (
      <section className="mx-auto max-w-5xl">
        <Link
          className="text-muted-foreground mb-4 inline-flex items-center gap-1 text-sm hover:underline"
          href={strategyHref(campaignId, runId, strategyId)}
        >
          <ArrowLeft aria-hidden="true" className="size-4" /> Strategy
        </Link>
        <RetryPanel
          title="Contact Discovery Run could not be loaded"
          message={error.message}
          onRetry={() => {
            void discoveryQuery.refetch();
            void runQuery.refetch();
            void strategyQuery.refetch();
          }}
        />
      </section>
    );
  }
  if (!discoveryQuery.data || !runQuery.data || !strategyQuery.data) {
    return (
      <p
        role="status"
        className="text-muted-foreground mx-auto max-w-5xl rounded-lg border p-8 text-center text-sm"
      >
        Loading persisted Contact Discovery Run…
      </p>
    );
  }

  const discoveryRun = discoveryQuery.data;
  const run = runQuery.data;
  const strategy = strategyQuery.data;
  const contacts = contactsQuery.data ?? [];
  const selectedContactIds =
    contactSelection.discoveryRunId === discoveryRunId
      ? contactSelection.contactIds
      : [];
  const canGenerateOutreach =
    strategy.status === "APPROVED" && discoveryRun.status === "COMPLETED";
  const selectedContacts = contacts
    .filter((contact) => selectedContactIds.includes(contact.id))
    .map(({ id, full_name }) => ({ id, full_name }));
  const duration = formatDuration(
    discoveryRun.started_at,
    discoveryRun.completed_at,
  );
  const canExecute =
    discoveryQuery.isSuccess &&
    runQuery.isSuccess &&
    strategyQuery.isSuccess &&
    strategy.status === "APPROVED" &&
    discoveryRun.status === "QUEUED" &&
    discoveryRun.workflow_execution_id === null &&
    !executionMutation.isPending &&
    !executionMutation.isSuccess &&
    !executionMutation.isError;

  function execute() {
    if (!canExecute || submitLock.current) return;
    submitLock.current = true;
    executionMutation.mutate(undefined, {
      onSettled: () => {
        submitLock.current = false;
      },
    });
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
        <Link
          className="hover:underline"
          href={strategyHref(campaignId, runId, strategyId)}
        >
          {strategy.name}
        </Link>
        <span aria-hidden="true"> / </span>
        <span>Contact Discovery</span>
      </nav>
      <PageHeader
        eyebrow="Persisted Contact Discovery Run"
        title={`Run ${discoveryRun.id.slice(0, 8)}`}
        description="This page shows persisted execution state and contacts. Refreshing it never starts another discovery operation."
        actions={
          <div className="flex flex-wrap gap-2">
            {strategy.status === "APPROVED" ? (
              <Button
                disabled={!canExecute}
                onClick={execute}
                title={
                  discoveryRun.workflow_execution_id !== null
                    ? "This Run already has a registered Workflow Execution."
                    : undefined
                }
              >
                <Play aria-hidden="true" data-icon="inline-start" />
                {executionMutation.isPending
                  ? "Starting…"
                  : discoveryRun.workflow_execution_id !== null
                    ? "Already scheduled"
                    : "Execute Contact Discovery"}
              </Button>
            ) : null}
            <Button
              onClick={() => void refreshPersistedStatus()}
              size="sm"
              variant="outline"
            >
              <RefreshCw aria-hidden="true" data-icon="inline-start" /> Refresh
            </Button>
          </div>
        }
      />

      <section
        className="mb-5 rounded-lg border p-4"
        aria-labelledby="discovery-status-title"
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2
              id="discovery-status-title"
              className="text-muted-foreground text-xs font-semibold tracking-wide uppercase"
            >
              Execution status
            </h2>
            <div className="mt-2 flex items-center gap-2">
              <RunStatus status={discoveryRun.status} />
              {discoveryRun.started_at ? (
                <span className="text-muted-foreground text-sm">
                  Started {formatDate(discoveryRun.started_at)}
                </span>
              ) : (
                <span className="text-muted-foreground text-sm">
                  Not started
                </span>
              )}
            </div>
          </div>
          <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <DateValue label="Created" value={discoveryRun.created_at} />
            <DateValue label="Started" value={discoveryRun.started_at} />
            <DateValue label="Completed" value={discoveryRun.completed_at} />
            <Value label="Duration" value={duration ?? "—"} />
            <Value
              label="Contacts"
              value={
                contactsQuery.isPending
                  ? "Loading…"
                  : contactsQuery.isError && !contactsQuery.data
                    ? "Unavailable"
                    : String(contactsQuery.data?.length ?? 0)
              }
            />
          </dl>
        </div>
        {discoveryRun.error_message ? (
          <div
            className="border-destructive/30 mt-4 rounded-md border p-3"
            role="alert"
          >
            <h3 className="text-sm font-semibold">Execution information</h3>
            <p className="text-destructive mt-1 text-sm whitespace-pre-wrap">
              {discoveryRun.error_message}
            </p>
          </div>
        ) : null}
        {executionMutation.isError ? (
          <MutationError
            error={executionMutation.error}
            onRefresh={() => void refreshPersistedStatus()}
          />
        ) : null}
        {discoveryQuery.isRefetchError ? (
          <p className="text-destructive mt-3 text-sm" role="alert">
            Latest execution status could not be refreshed. Showing the last
            persisted state.
          </p>
        ) : null}
      </section>

      <div className="mb-5 grid gap-4 lg:grid-cols-2">
        <section
          className="rounded-lg border p-4"
          aria-labelledby="parents-title"
        >
          <h2 id="parents-title" className="mb-3 font-semibold">
            Parent records
          </h2>
          <dl className="space-y-3">
            <Value
              label="Campaign"
              value={
                <Link
                  className="text-primary hover:underline"
                  href={`/engagements/${campaignId}`}
                >
                  {run.engagement_name}
                </Link>
              }
            />
            <Value
              label="Engagement Run"
              value={
                <Link
                  className="text-primary font-mono hover:underline"
                  href={`/engagements/${campaignId}/runs/${runId}`}
                >
                  {run.id}
                </Link>
              }
            />
            <Value
              label="Strategy"
              value={
                <Link
                  className="text-primary hover:underline"
                  href={strategyHref(campaignId, runId, strategyId)}
                >
                  {strategy.name}
                </Link>
              }
            />
            <Value
              label="Strategy status"
              value={<StrategyStatus status={strategy.status} />}
            />
          </dl>
        </section>
        <section
          className="rounded-lg border p-4"
          aria-labelledby="configuration-title"
        >
          <h2 id="configuration-title" className="mb-3 font-semibold">
            Discovery configuration
          </h2>
          <p className="text-muted-foreground mb-3 text-xs">
            Discovery uses the approved Strategy’s persisted target roles. This
            Run has no additional user-supplied configuration.
          </p>
          {strategy.target_roles.length ? (
            <ul className="space-y-2">
              {strategy.target_roles.map((role, index) => (
                <li
                  className="rounded-md border p-3"
                  key={`${role.role}-${index}`}
                >
                  <div className="flex items-center justify-between gap-2">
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
          ) : (
            <p className="text-muted-foreground text-sm">
              No target roles are persisted for this Strategy.
            </p>
          )}
        </section>
      </div>

      <section
        className="overflow-hidden rounded-lg border"
        aria-labelledby="contacts-title"
      >
        <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3">
          <div>
            <h2 id="contacts-title" className="font-semibold">
              Discovered contacts
            </h2>
            <p className="text-muted-foreground mt-1 text-xs">
              Contact information and source descriptions are shown as
              persisted.
            </p>
          </div>
          {contacts.length && canGenerateOutreach ? (
            <div className="flex flex-wrap items-center gap-2">
              <span
                className="text-muted-foreground text-xs"
                aria-live="polite"
              >
                {selectedContactIds.length} selected
              </span>
              <Button
                onClick={() =>
                  setContactSelection({
                    discoveryRunId,
                    contactIds: contacts.map((contact) => contact.id),
                  })
                }
                size="sm"
                variant="outline"
              >
                Select All
              </Button>
              <Button
                disabled={!selectedContactIds.length}
                onClick={() =>
                  setContactSelection({ discoveryRunId, contactIds: [] })
                }
                size="sm"
                variant="outline"
              >
                Clear Selection
              </Button>
            </div>
          ) : null}
        </div>
        {contactsQuery.isPending ? (
          <p className="text-muted-foreground p-5 text-sm" role="status">
            Loading discovered contacts…
          </p>
        ) : contactsQuery.isError && !contactsQuery.data ? (
          <div className="p-4">
            <RetryPanel
              title="Discovered contacts could not be loaded"
              message={contactsQuery.error.message}
              onRetry={() => void contactsQuery.refetch()}
            />
          </div>
        ) : contactsQuery.data.length === 0 ? (
          <p className="text-muted-foreground p-5 text-sm">
            {isTerminal(discoveryRun.status)
              ? "No contacts were discovered for this Run."
              : "No contacts have been persisted yet. Results will be refreshed when execution completes."}
          </p>
        ) : (
          <div className="divide-y">
            {contactsQuery.data.map((contact) => (
              <ContactCard
                contact={contact}
                key={contact.id}
                selectable={canGenerateOutreach}
                selected={selectedContactIds.includes(contact.id)}
                onSelectionChange={(checked) =>
                  setContactSelection({
                    discoveryRunId,
                    contactIds: checked
                      ? [...new Set([...selectedContactIds, contact.id])]
                      : selectedContactIds.filter((id) => id !== contact.id),
                  })
                }
              />
            ))}
          </div>
        )}
        {contactsQuery.isRefetchError ? (
          <p className="text-destructive border-t p-3 text-xs" role="alert">
            The final contact list could not be refreshed. Showing the last
            available results.
          </p>
        ) : null}
      </section>
      <OutreachDraftsSection
        campaignId={campaignId}
        runId={runId}
        strategyId={strategyId}
        discoveryRunId={discoveryRunId}
        contacts={contacts}
        selectedContacts={selectedContacts}
        eligible={canGenerateOutreach}
        onSelectionChange={(contactIds) =>
          setContactSelection({ discoveryRunId, contactIds })
        }
      />
    </section>
  );
}

function ContactCard({
  contact,
  selectable,
  selected,
  onSelectionChange,
}: {
  contact: EngagementContact;
  selectable: boolean;
  selected: boolean;
  onSelectionChange: (checked: boolean) => void;
}) {
  return (
    <article className="p-4" aria-labelledby={`contact-${contact.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          {selectable ? (
            <input
              aria-label={`Select ${contact.full_name}`}
              checked={selected}
              className="accent-primary mt-1 size-4"
              onChange={(event) => onSelectionChange(event.target.checked)}
              type="checkbox"
            />
          ) : null}
          <div>
            <h3 id={`contact-${contact.id}`} className="font-semibold">
              {contact.full_name}
            </h3>
            <p className="text-muted-foreground mt-1 text-sm">
              {contact.job_title || "Role unavailable"} ·{" "}
              {contact.company_name || "Company unavailable"}
            </p>
          </div>
        </div>
        <span className="text-muted-foreground text-xs">
          {contact.verification_status.replaceAll("_", " ")}
        </span>
      </div>
      <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
        <Value
          label="Email"
          value={
            contact.email ? (
              <a
                className="text-primary hover:underline"
                href={`mailto:${contact.email}`}
              >
                {contact.email}
              </a>
            ) : (
              "Unavailable"
            )
          }
        />
        <Value label="LinkedIn" value={profileLink(contact.linkedin_url)} />
        <DateValue label="Discovered" value={contact.created_at} />
      </dl>
      {contact.discovery_reason ? (
        <div className="mt-4">
          <h4 className="text-xs font-semibold tracking-wide uppercase">
            Discovery context
          </h4>
          <p className="text-muted-foreground mt-1 text-sm">
            {contact.discovery_reason}
          </p>
        </div>
      ) : null}
      <div className="mt-4">
        <h4 className="text-xs font-semibold tracking-wide uppercase">
          Supporting sources
        </h4>
        {contact.source_urls.length ? (
          <ul className="mt-2 space-y-2">
            {contact.source_urls.map((source, index) => (
              <li
                className="bg-muted/30 rounded-md p-3"
                key={`${source.url}-${index}`}
              >
                <p className="text-sm">
                  {source.description || "No source description was provided."}
                </p>
                <SourceLink url={source.url} />
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-muted-foreground mt-2 text-sm">
            No source URLs were persisted for this contact.
          </p>
        )}
      </div>
    </article>
  );
}

function SourceLink({ url }: { url: string }) {
  const safeUrl = safeHttpUrl(url);
  return safeUrl ? (
    <a
      className="text-primary mt-2 inline-flex items-center gap-1 text-xs break-all hover:underline"
      href={safeUrl}
      target="_blank"
      rel="noreferrer"
    >
      {url} <ExternalLink aria-hidden="true" className="size-3 shrink-0" />
    </a>
  ) : (
    <p className="text-muted-foreground mt-2 font-mono text-xs break-all">
      {url || "Source URL unavailable"}
    </p>
  );
}

function profileLink(url: string | null) {
  const safeUrl = safeHttpUrl(url);
  return safeUrl ? (
    <a
      className="text-primary inline-flex items-center gap-1 hover:underline"
      href={safeUrl}
      target="_blank"
      rel="noreferrer"
    >
      View profile <ExternalLink aria-hidden="true" className="size-3" />
    </a>
  ) : (
    "Unavailable"
  );
}

function safeHttpUrl(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" || url.protocol === "http:"
      ? url.toString()
      : null;
  } catch {
    return null;
  }
}

function Value({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-muted-foreground text-xs">{label}</dt>
      <dd className="mt-1 text-sm break-words">{value}</dd>
    </div>
  );
}

function DateValue({ label, value }: { label: string; value: string | null }) {
  return <Value label={label} value={formatDate(value)} />;
}

function MutationError({
  error,
  onRefresh,
}: {
  error: unknown;
  onRefresh: () => void;
}) {
  const apiError = error instanceof ApiError ? error : null;
  return (
    <div
      className="border-destructive/30 mt-4 rounded-md border p-3"
      role="alert"
    >
      {apiError?.status === 409 ? (
        <p className="text-sm font-medium">
          The Run may already be scheduled or no longer eligible. Refresh its
          persisted status before attempting any action again.
        </p>
      ) : apiError?.status === 503 ? (
        <p className="text-sm font-medium">
          The dispatch result may be unknown. This Run was preserved. Inspect
          its persisted status; no replacement Run was created.
        </p>
      ) : null}
      <ul className="text-destructive mt-1 space-y-1 text-sm">
        {apiErrorMessages(error).map((message, index) => (
          <li key={`${index}-${message}`}>{message}</li>
        ))}
      </ul>
      {apiError?.status === 503 ? (
        <Button
          className="mt-2"
          onClick={onRefresh}
          size="sm"
          variant="outline"
        >
          Refresh persisted status
        </Button>
      ) : null}
    </div>
  );
}

function strategyHref(campaignId: string, runId: string, strategyId: string) {
  return `/engagements/${campaignId}/runs/${runId}/strategies/${strategyId}`;
}

function isTerminal(status: ContactDiscoveryRunStatus): boolean {
  return (
    status === "COMPLETED" || status === "FAILED" || status === "CANCELLED"
  );
}
