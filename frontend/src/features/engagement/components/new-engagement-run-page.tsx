"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  createEngagementRun,
  getEngagementCampaign,
  type EngagementRunCreated,
} from "@/features/engagement/api/engagements";
import { engagementCampaignQueryKey } from "@/features/engagement/query-keys";
import {
  PAGE_SIZE,
  PageHeader,
  PageNavigation,
  RetryPanel,
  RunStatus,
} from "@/features/engagement/components/shared";
import {
  listExplorationCompanyEvidence,
  listExplorationCompanyFacts,
  listExplorationCompanyHypotheses,
  listExplorationRunCompanies,
  listExplorationRuns,
  type ExplorationEvidence,
  type ExplorationFact,
  type ExplorationHypothesis,
  type ExplorationRunCompany,
  type ExplorationRunSummary,
} from "@/features/exploration/api/explorations";
import {
  explorationCompanyEvidenceQueryKey,
  explorationCompanyFactsQueryKey,
  explorationCompanyHypothesesQueryKey,
  explorationRunCompaniesQueryKey,
  explorationRunsQueryKey,
} from "@/features/exploration/query-keys";
import { apiErrorMessages } from "@/lib/api/client";
import { formatDate } from "@/lib/format-date";

export function NewEngagementRunPage({ campaignId }: { campaignId: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const submitLock = useRef(false);
  const [runOffset, setRunOffset] = useState(0);
  const [companyOffset, setCompanyOffset] = useState(0);
  const [selectedRun, setSelectedRun] = useState<ExplorationRunSummary | null>(
    null,
  );
  const [selectedCompany, setSelectedCompany] =
    useState<ExplorationRunCompany | null>(null);
  const [selectedHypothesisIds, setSelectedHypothesisIds] = useState<
    Set<string>
  >(() => new Set());

  const campaignQuery = useQuery({
    queryKey: engagementCampaignQueryKey(campaignId),
    queryFn: () => getEngagementCampaign(campaignId),
  });
  const explorationId = campaignQuery.data?.exploration_id ?? "";
  const sourceRunsQuery = useQuery({
    queryKey: explorationRunsQueryKey(explorationId, runOffset, true),
    queryFn: () =>
      listExplorationRuns(explorationId, {
        limit: PAGE_SIZE,
        offset: runOffset,
        eligibleForEngagement: true,
      }),
    enabled: Boolean(explorationId),
  });
  const companiesQuery = useQuery({
    queryKey: explorationRunCompaniesQueryKey(
      explorationId,
      selectedRun?.id ?? "",
      companyOffset,
      true,
    ),
    queryFn: () =>
      listExplorationRunCompanies(explorationId, selectedRun!.id, {
        limit: PAGE_SIZE,
        offset: companyOffset,
        eligibleForEngagement: true,
      }),
    enabled: Boolean(explorationId && selectedRun?.id),
  });
  const factsQuery = useQuery({
    queryKey: explorationCompanyFactsQueryKey(
      explorationId,
      selectedRun?.id ?? "",
      selectedCompany?.id,
    ),
    queryFn: () =>
      listExplorationCompanyFacts(explorationId, selectedCompany!.id),
    enabled: Boolean(explorationId && selectedRun?.id && selectedCompany?.id),
  });
  const evidenceQuery = useQuery({
    queryKey: explorationCompanyEvidenceQueryKey(
      explorationId,
      selectedRun?.id ?? "",
      selectedCompany?.id,
    ),
    queryFn: () =>
      listExplorationCompanyEvidence(explorationId, selectedCompany!.id),
    enabled: Boolean(explorationId && selectedRun?.id && selectedCompany?.id),
  });
  const hypothesesQuery = useQuery({
    queryKey: explorationCompanyHypothesesQueryKey(
      explorationId,
      selectedRun?.id ?? "",
      selectedCompany?.id,
    ),
    queryFn: () =>
      listExplorationCompanyHypotheses(explorationId, selectedCompany!.id),
    enabled: Boolean(explorationId && selectedRun?.id && selectedCompany?.id),
  });

  const facts = useMemo(
    () =>
      selectedCompany &&
      factsQuery.data?.every(
        (fact) => fact.exploration_company_id === selectedCompany.id,
      )
        ? factsQuery.data
        : [],
    [factsQuery.data, selectedCompany],
  );
  const evidence = useMemo(
    () =>
      selectedCompany &&
      evidenceQuery.data?.every(
        (item) => item.exploration_company_id === selectedCompany.id,
      )
        ? evidenceQuery.data
        : [],
    [evidenceQuery.data, selectedCompany],
  );
  const hypotheses = useMemo(
    () =>
      selectedCompany &&
      hypothesesQuery.data?.every(
        (item) => item.exploration_company_id === selectedCompany.id,
      )
        ? hypothesesQuery.data
        : [],
    [hypothesesQuery.data, selectedCompany],
  );

  const mutation = useMutation({
    mutationFn: () =>
      createEngagementRun(campaignId, {
        targets: [
          {
            exploration_company_id: selectedCompany!.id,
            hypothesis_ids: [...selectedHypothesisIds],
          },
        ],
      }),
    onSuccess: async (run: EngagementRunCreated) => {
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: ["engagement-campaign", campaignId],
        }),
        queryClient.invalidateQueries({ queryKey: ["engagement-campaigns"] }),
        queryClient.invalidateQueries({
          queryKey: ["engagement-runs", campaignId],
        }),
      ]);
      router.push(`/engagements/${campaignId}/runs/${run.id}`);
    },
    onSettled: () => {
      submitLock.current = false;
    },
  });

  function chooseRun(run: ExplorationRunSummary) {
    if (run.id === selectedRun?.id) return;
    setSelectedRun(run);
    setSelectedCompany(null);
    setSelectedHypothesisIds(new Set());
    setCompanyOffset(0);
    mutation.reset();
  }

  function chooseCompany(company: ExplorationRunCompany) {
    if (company.id === selectedCompany?.id) return;
    setSelectedCompany(company);
    setSelectedHypothesisIds(new Set());
    mutation.reset();
  }

  function submit() {
    if (
      submitLock.current ||
      mutation.isPending ||
      !selectedCompany ||
      selectedHypothesisIds.size === 0 ||
      hypotheses.length === 0
    )
      return;
    submitLock.current = true;
    mutation.mutate();
  }

  if (campaignQuery.isPending)
    return (
      <p
        role="status"
        className="text-muted-foreground mx-auto max-w-6xl rounded-lg border p-8 text-center text-sm"
      >
        Loading Campaign…
      </p>
    );
  if (campaignQuery.isError)
    return (
      <section className="mx-auto max-w-6xl">
        <Link href="/engagements" className="text-sm hover:underline">
          ← Campaigns
        </Link>
        <RetryPanel
          title="Campaign could not be loaded"
          message={campaignQuery.error.message}
          onRetry={() => void campaignQuery.refetch()}
        />
      </section>
    );

  const supportIsLoading = Boolean(
    selectedCompany &&
    (factsQuery.isPending ||
      evidenceQuery.isPending ||
      hypothesesQuery.isPending),
  );
  const supportError =
    factsQuery.error ?? evidenceQuery.error ?? hypothesesQuery.error;
  const allHypothesesSelected =
    hypotheses.length > 0 && selectedHypothesisIds.size === hypotheses.length;

  return (
    <section className="mx-auto max-w-7xl" aria-labelledby="page-title">
      <Link
        className="text-muted-foreground hover:text-foreground mb-4 inline-flex items-center gap-1 text-sm hover:underline"
        href={`/engagements/${campaignId}`}
      >
        <ArrowLeft aria-hidden="true" className="size-4" />{" "}
        {campaignQuery.data.name}
      </Link>
      <PageHeader
        eyebrow="Engagement Run"
        title="Create Run"
        description={`Source Exploration: ${campaignQuery.data.exploration.name}. Select one eligible source Run, one company, and its persisted Hypotheses.`}
      />
      <div className="mb-6 rounded-lg border border-amber-500/30 bg-amber-500/5 p-4 text-sm">
        <p className="font-semibold">Generate Strategies starts execution</p>
        <p className="text-muted-foreground mt-1">
          Submitting creates this Engagement Run and queues Strategy Generation.
          No provider is called until you choose Generate Strategies.
        </p>
      </div>

      <div className="space-y-8">
        <section aria-labelledby="source-runs-title">
          <h2 id="source-runs-title" className="mb-3 text-lg font-semibold">
            1. Eligible Exploration Run
          </h2>
          {sourceRunsQuery.isPending ? (
            <p
              role="status"
              className="text-muted-foreground rounded-lg border p-5 text-sm"
            >
              Loading eligible source Runs…
            </p>
          ) : sourceRunsQuery.isError ? (
            <RetryPanel
              title="Eligible source Runs could not be loaded"
              message={sourceRunsQuery.error.message}
              onRetry={() => void sourceRunsQuery.refetch()}
            />
          ) : sourceRunsQuery.data.items.length === 0 &&
            sourceRunsQuery.data.total === 0 ? (
            <p className="text-muted-foreground rounded-lg border border-dashed p-5 text-sm">
              This Exploration has no eligible source Runs yet.
            </p>
          ) : (
            <div className="overflow-hidden rounded-lg border">
              {selectedRun &&
              !sourceRunsQuery.data.items.some(
                (run) => run.id === selectedRun.id,
              ) ? (
                <p
                  className="bg-muted/30 border-b px-4 py-2 text-sm"
                  aria-live="polite"
                >
                  Selected source Run:{" "}
                  <span className="font-mono">
                    {selectedRun.id.slice(0, 8)}
                  </span>{" "}
                  · {selectedRun.campaign_name}
                </p>
              ) : null}
              {sourceRunsQuery.data.items.length === 0 ? (
                <p className="text-muted-foreground p-5 text-sm">
                  No Runs on this page. Use Previous to view other eligible
                  Runs.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[700px] text-left text-sm">
                    <thead className="bg-muted/50 text-muted-foreground border-b text-xs">
                      <tr>
                        <th className="w-10 px-3 py-3" scope="col">
                          <span className="sr-only">Select</span>
                        </th>
                        <th className="px-3 py-3 font-medium" scope="col">
                          Source Run
                        </th>
                        <th className="px-3 py-3 font-medium" scope="col">
                          Status
                        </th>
                        <th className="px-3 py-3 font-medium" scope="col">
                          Created
                        </th>
                        <th className="px-3 py-3 font-medium" scope="col">
                          Started
                        </th>
                        <th className="px-3 py-3 font-medium" scope="col">
                          Companies
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {sourceRunsQuery.data.items.map((run) => (
                        <tr
                          key={run.id}
                          className={
                            run.id === selectedRun?.id
                              ? "bg-primary/5"
                              : "hover:bg-muted/20"
                          }
                        >
                          <td className="px-3 py-3">
                            <input
                              aria-label={`Select Exploration Run ${run.id}`}
                              checked={run.id === selectedRun?.id}
                              onChange={() => chooseRun(run)}
                              type="radio"
                              name="source-run"
                              className="accent-primary"
                            />
                          </td>
                          <td className="px-3 py-3">
                            <Link
                              className="text-primary font-mono text-xs hover:underline"
                              href={`/explorations/${explorationId}/runs/${run.id}`}
                              target="_blank"
                            >
                              {run.id.slice(0, 8)}{" "}
                              <ExternalLink
                                aria-hidden="true"
                                className="inline size-3"
                              />
                            </Link>
                            <span className="text-muted-foreground mt-1 block text-xs">
                              {run.campaign_name}
                            </span>
                          </td>
                          <td className="px-3 py-3">
                            <RunStatus status={run.status} />
                          </td>
                          <td className="px-3 py-3 whitespace-nowrap">
                            {formatDate(run.created_at)}
                          </td>
                          <td className="px-3 py-3 whitespace-nowrap">
                            {formatDate(run.started_at)}
                          </td>
                          <td className="px-3 py-3 tabular-nums">
                            {run.selected_company_count}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <PageNavigation
                total={sourceRunsQuery.data.total}
                offset={sourceRunsQuery.data.offset}
                limit={sourceRunsQuery.data.limit}
                onChange={setRunOffset}
              />
            </div>
          )}
        </section>

        {selectedRun ? (
          <section aria-labelledby="companies-title">
            <h2 id="companies-title" className="mb-3 text-lg font-semibold">
              2. Eligible company in Run {selectedRun.id.slice(0, 8)}
            </h2>
            {companiesQuery.isPending ? (
              <p
                role="status"
                className="text-muted-foreground rounded-lg border p-5 text-sm"
              >
                Loading eligible companies…
              </p>
            ) : companiesQuery.isError ? (
              <RetryPanel
                title="Eligible companies could not be loaded"
                message={companiesQuery.error.message}
                onRetry={() => void companiesQuery.refetch()}
              />
            ) : companiesQuery.data.items.length === 0 &&
              companiesQuery.data.total === 0 ? (
              <p className="text-muted-foreground rounded-lg border border-dashed p-5 text-sm">
                No eligible companies are available for this source Run.
              </p>
            ) : (
              <div className="overflow-hidden rounded-lg border">
                {selectedCompany &&
                !companiesQuery.data.items.some(
                  (company) => company.id === selectedCompany.id,
                ) ? (
                  <p
                    className="bg-muted/30 border-b px-4 py-2 text-sm"
                    aria-live="polite"
                  >
                    Selected company: <strong>{selectedCompany.name}</strong>
                  </p>
                ) : null}
                {companiesQuery.data.items.length === 0 ? (
                  <p className="text-muted-foreground p-5 text-sm">
                    No companies on this page. Use Previous to view others.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[720px] text-left text-sm">
                      <thead className="bg-muted/50 text-muted-foreground border-b text-xs">
                        <tr>
                          <th className="w-10 px-3 py-3" scope="col">
                            <span className="sr-only">Select</span>
                          </th>
                          <th className="px-3 py-3 font-medium" scope="col">
                            Company
                          </th>
                          <th className="px-3 py-3 font-medium" scope="col">
                            Website
                          </th>
                          <th className="px-3 py-3 font-medium" scope="col">
                            Domain
                          </th>
                          <th className="px-3 py-3 font-medium" scope="col">
                            Hypotheses
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y">
                        {companiesQuery.data.items.map((company) => (
                          <tr
                            key={company.id}
                            className={
                              company.id === selectedCompany?.id
                                ? "bg-primary/5"
                                : "hover:bg-muted/20"
                            }
                          >
                            <td className="px-3 py-3">
                              <input
                                aria-label={`Select ${company.name}`}
                                checked={company.id === selectedCompany?.id}
                                onChange={() => chooseCompany(company)}
                                type="radio"
                                name="source-company"
                                className="accent-primary"
                              />
                            </td>
                            <td className="px-3 py-3 font-medium">
                              {company.name}
                            </td>
                            <td className="px-3 py-3">
                              {company.website ? (
                                <a
                                  className="text-primary hover:underline"
                                  href={company.website}
                                  target="_blank"
                                  rel="noreferrer"
                                >
                                  {company.website}
                                </a>
                              ) : (
                                "—"
                              )}
                            </td>
                            <td className="px-3 py-3">
                              {company.domain ?? "—"}
                            </td>
                            <td className="px-3 py-3 tabular-nums">
                              {company.selectable_hypothesis_count}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                <PageNavigation
                  total={companiesQuery.data.total}
                  offset={companiesQuery.data.offset}
                  limit={companiesQuery.data.limit}
                  onChange={setCompanyOffset}
                />
              </div>
            )}
          </section>
        ) : null}

        {selectedCompany ? (
          <section aria-labelledby="hypotheses-title">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 id="hypotheses-title" className="text-lg font-semibold">
                  3. Hypotheses and supporting evidence
                </h2>
                <p className="text-muted-foreground mt-1 text-sm">
                  Review persisted support before selecting one or more
                  Hypotheses for {selectedCompany.name}.
                </p>
              </div>
              <div className="flex gap-2">
                <Button
                  disabled={supportIsLoading || hypotheses.length === 0}
                  onClick={() =>
                    setSelectedHypothesisIds(
                      allHypothesesSelected
                        ? new Set()
                        : new Set(
                            hypotheses.map((hypothesis) => hypothesis.id),
                          ),
                    )
                  }
                  size="sm"
                  variant="outline"
                >
                  {allHypothesesSelected ? "Clear selection" : "Select all"}
                </Button>
                <Button
                  disabled={
                    supportIsLoading || selectedHypothesisIds.size === 0
                  }
                  onClick={() => setSelectedHypothesisIds(new Set())}
                  size="sm"
                  variant="outline"
                >
                  Clear
                </Button>
              </div>
            </div>
            {supportIsLoading ? (
              <p
                role="status"
                className="text-muted-foreground rounded-lg border p-5 text-sm"
              >
                Loading persisted Hypotheses, Facts, and Evidence…
              </p>
            ) : supportError ? (
              <RetryPanel
                title="Source support could not be loaded"
                message={supportError.message}
                onRetry={() => {
                  void factsQuery.refetch();
                  void evidenceQuery.refetch();
                  void hypothesesQuery.refetch();
                }}
              />
            ) : hypotheses.length === 0 ? (
              <p className="text-muted-foreground rounded-lg border border-dashed p-5 text-sm">
                No persisted Hypotheses are available for this company.
              </p>
            ) : (
              <div className="space-y-3">
                {hypotheses.map((hypothesis) => (
                  <HypothesisCard
                    key={hypothesis.id}
                    hypothesis={hypothesis}
                    facts={facts}
                    evidence={evidence}
                    selected={selectedHypothesisIds.has(hypothesis.id)}
                    onSelected={(checked) =>
                      setSelectedHypothesisIds((current) => {
                        const next = new Set(current);
                        if (checked) next.add(hypothesis.id);
                        else next.delete(hypothesis.id);
                        return next;
                      })
                    }
                  />
                ))}
              </div>
            )}
            <p
              className="text-muted-foreground mt-2 text-xs"
              aria-live="polite"
            >
              {selectedHypothesisIds.size} Hypotheses selected. Select at least
              one.
            </p>
          </section>
        ) : null}
      </div>

      {mutation.isError ? (
        <div
          className="border-destructive/30 mt-6 rounded-lg border p-4"
          role="alert"
        >
          <h2 className="text-sm font-semibold">Run could not be created</h2>
          <ul className="text-destructive mt-2 list-inside list-disc space-y-1 text-sm">
            {apiErrorMessages(mutation.error).map((message, index) => (
              <li key={`${index}-${message}`}>{message}</li>
            ))}
          </ul>
          <p className="text-muted-foreground mt-2 text-xs">
            Selections are preserved. Review the Run history before retrying if
            the server reported an uncertain queue outcome.
          </p>
        </div>
      ) : null}
      <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t pt-5">
        <p className="text-muted-foreground text-xs">
          Backend Strategy limit defaults are preserved; this request does not
          override max_strategies.
        </p>
        <Button
          disabled={
            mutation.isPending ||
            !selectedRun ||
            !selectedCompany ||
            selectedHypothesisIds.size === 0 ||
            supportIsLoading ||
            Boolean(supportError)
          }
          onClick={submit}
        >
          {mutation.isPending
            ? "Creating Run and queueing…"
            : "Generate Strategies"}
        </Button>
      </div>
    </section>
  );
}

function HypothesisCard({
  hypothesis,
  facts,
  evidence,
  selected,
  onSelected,
}: {
  hypothesis: ExplorationHypothesis;
  facts: ExplorationFact[];
  evidence: ExplorationEvidence[];
  selected: boolean;
  onSelected: (checked: boolean) => void;
}) {
  const relatedFacts = facts.filter((fact) =>
    hypothesis.fact_ids.includes(fact.id),
  );
  const evidenceIds = new Set(
    relatedFacts.flatMap((fact) => fact.evidence_ids),
  );
  const relatedEvidence = evidence.filter((item) => evidenceIds.has(item.id));
  return (
    <article className="rounded-lg border p-4">
      <label className="flex cursor-pointer items-start gap-3">
        <input
          aria-label={`Select hypothesis: ${hypothesis.statement}`}
          checked={selected}
          onChange={(event) => onSelected(event.target.checked)}
          type="checkbox"
          className="accent-primary mt-1"
        />
        <span>
          <span className="block font-medium">{hypothesis.statement}</span>
          <span className="text-muted-foreground mt-1 block text-xs">
            Hypothesis {hypothesis.id.slice(0, 8)}
          </span>
        </span>
      </label>
      <div className="mt-4 ml-6 grid gap-4 lg:grid-cols-2">
        <section>
          <h3 className="text-muted-foreground text-xs font-semibold tracking-wide uppercase">
            Supporting Facts
          </h3>
          {relatedFacts.length ? (
            <ul className="mt-2 space-y-2">
              {relatedFacts.map((fact) => (
                <li
                  className="bg-muted/30 rounded-md p-3 text-sm"
                  key={fact.id}
                >
                  {fact.statement}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-muted-foreground mt-2 text-sm">
              No linked Facts.
            </p>
          )}
        </section>
        <section>
          <h3 className="text-muted-foreground text-xs font-semibold tracking-wide uppercase">
            Supporting Evidence
          </h3>
          {relatedEvidence.length ? (
            <ul className="mt-2 space-y-2">
              {relatedEvidence.map((item) => (
                <li
                  className="bg-muted/30 rounded-md p-3 text-sm"
                  key={item.id}
                >
                  <p className="font-medium">{item.claim}</p>
                  {item.supporting_excerpt ? (
                    <blockquote className="text-muted-foreground mt-1 border-l-2 pl-3 text-xs">
                      {item.supporting_excerpt}
                    </blockquote>
                  ) : null}
                  <a
                    className="text-primary mt-2 inline-block text-xs break-all hover:underline"
                    href={item.source_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {item.source_title || item.source_url}
                  </a>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-muted-foreground mt-2 text-sm">
              No linked Evidence.
            </p>
          )}
        </section>
      </div>
    </article>
  );
}
