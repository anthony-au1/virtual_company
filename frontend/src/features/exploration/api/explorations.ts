import { apiFetch } from "@/lib/api/client";

export type Exploration = {
  id: string;
  name: string;
  business_context: string;
  max_obligations: number;
  created_at: string;
  updated_at: string;
};

export type ExplorationPage<T = Exploration> = {
  items: T[];
  total: number;
  limit: number;
  offset: number;
};

export type ExplorationObligation = {
  id: string;
  exploration_id: string;
  description: string;
  created_at: string;
};

export type ExplorationRunStatus =
  | "READY"
  | "QUEUED"
  | "RUNNING"
  | "COMPLETED"
  | "PARTIAL"
  | "FAILED"
  | "CANCELLED";

export type ExplorationRunSummary = {
  id: string;
  exploration_id: string;
  research_run_id: string;
  status: ExplorationRunStatus;
  created_at: string;
  started_at: string;
  completed_at: string | null;
  campaign_name: string;
  selected_company_count: number;
};

export type StartExplorationRunPayload = {
  research_run_id: string;
  company_ids: string[];
};

export type StartedExplorationRun = {
  id: string;
  exploration_id: string;
  research_run_id: string;
  status: ExplorationRunStatus;
  started_at: string;
  completed_at: string | null;
  company_ids: string[];
};

export type ExecuteExplorationRunResponse = {
  exploration_run_id: string;
  status: ExplorationRunStatus;
};

export type ExplorationRunDetails = {
  id: string;
  exploration_id: string;
  status: ExplorationRunStatus;
  research_run_id: string;
  campaign_name: string;
  selected_company_count: number;
  created_at: string;
  started_at: string;
  completed_at: string | null;
};

export type ExplorationRunCompany = {
  id: string;
  company_id: string;
  name: string;
  website: string | null;
  domain: string | null;
  selectable_hypothesis_count: number;
};
export type ExplorationRunCompanyPage = ExplorationPage<ExplorationRunCompany>;

export type ExplorationEvidence = {
  id: string;
  exploration_company_id: string;
  exploration_obligation_id: string;
  claim: string;
  supporting_excerpt: string;
  source_url: string;
  requested_url: string | null;
  source_title: string | null;
  created_at: string;
};

export type ExplorationFact = {
  id: string;
  exploration_company_id: string;
  statement: string;
  created_at: string;
  evidence_ids: string[];
};

export type ExplorationHypothesis = {
  id: string;
  exploration_company_id: string;
  statement: string;
  created_at: string;
  fact_ids: string[];
};

export type CreateExplorationPayload = {
  name: string;
  business_context: string;
  max_obligations: number;
};

export type UpdateExplorationPayload = Partial<CreateExplorationPayload>;

export function listExplorations(
  options: {
    limit?: number;
    offset?: number;
    eligibleForEngagement?: boolean;
  } = {},
): Promise<ExplorationPage> {
  const query = new URLSearchParams();
  if (options.limit !== undefined) query.set("limit", String(options.limit));
  if (options.offset !== undefined) query.set("offset", String(options.offset));
  if (options.eligibleForEngagement)
    query.set("eligible_for_engagement", "true");
  const suffix = query.size ? `?${query.toString()}` : "";
  return apiFetch<ExplorationPage>(`/api/v1/explorations${suffix}`);
}

export function getExploration(explorationId: string): Promise<Exploration> {
  return apiFetch<Exploration>(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}`,
  );
}

export function createExploration(
  payload: CreateExplorationPayload,
): Promise<Exploration> {
  return apiFetch<Exploration>("/api/v1/explorations", {
    method: "POST",
    body: payload,
  });
}

export function updateExploration(
  explorationId: string,
  payload: UpdateExplorationPayload,
): Promise<Exploration> {
  return apiFetch<Exploration>(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}`,
    { method: "PATCH", body: payload },
  );
}

export function deleteExploration(explorationId: string): Promise<void> {
  return apiFetch<void>(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}`,
    { method: "DELETE" },
  );
}

export function listExplorationObligations(
  explorationId: string,
): Promise<ExplorationObligation[]> {
  return apiFetch<ExplorationObligation[]>(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}/obligations`,
  );
}

export function listExplorationRuns(
  explorationId: string,
  options: {
    limit?: number;
    offset?: number;
    eligibleForEngagement?: boolean;
  } = {},
): Promise<ExplorationPage<ExplorationRunSummary>> {
  const query = new URLSearchParams();
  if (options.limit !== undefined) query.set("limit", String(options.limit));
  if (options.offset !== undefined) query.set("offset", String(options.offset));
  if (options.eligibleForEngagement)
    query.set("eligible_for_engagement", "true");
  const suffix = query.size ? `?${query.toString()}` : "";
  return apiFetch(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}/runs${suffix}`,
  );
}

export function startExplorationRun(
  explorationId: string,
  payload: StartExplorationRunPayload,
): Promise<StartedExplorationRun> {
  return apiFetch<StartedExplorationRun>(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}/runs`,
    { method: "POST", body: payload },
  );
}

export function executeExplorationRun(
  explorationId: string,
  runId: string,
): Promise<ExecuteExplorationRunResponse> {
  return apiFetch<ExecuteExplorationRunResponse>(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}/runs/${encodeURIComponent(runId)}/execute`,
    { method: "POST" },
  );
}

export function getExplorationRun(
  explorationId: string,
  runId: string,
): Promise<ExplorationRunDetails> {
  return apiFetch<ExplorationRunDetails>(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}/runs/${encodeURIComponent(runId)}`,
  );
}

export function listExplorationRunCompanies(
  explorationId: string,
  runId: string,
  options: {
    limit?: number;
    offset?: number;
    eligibleForEngagement?: boolean;
  } = {},
): Promise<ExplorationRunCompanyPage> {
  const query = new URLSearchParams();
  if (options.limit !== undefined) query.set("limit", String(options.limit));
  if (options.offset !== undefined) query.set("offset", String(options.offset));
  if (options.eligibleForEngagement)
    query.set("eligible_for_engagement", "true");
  const suffix = query.size ? `?${query.toString()}` : "";
  return apiFetch(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}/runs/${encodeURIComponent(runId)}/companies${suffix}`,
  );
}

export function listExplorationCompanyEvidence(
  explorationId: string,
  companyLinkId: string,
): Promise<ExplorationEvidence[]> {
  return apiFetch<ExplorationEvidence[]>(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}/companies/${encodeURIComponent(companyLinkId)}/evidence`,
  );
}

export function listExplorationCompanyFacts(
  explorationId: string,
  companyLinkId: string,
): Promise<ExplorationFact[]> {
  return apiFetch<ExplorationFact[]>(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}/companies/${encodeURIComponent(companyLinkId)}/facts`,
  );
}

export function listExplorationCompanyHypotheses(
  explorationId: string,
  companyLinkId: string,
): Promise<ExplorationHypothesis[]> {
  return apiFetch<ExplorationHypothesis[]>(
    `/api/v1/explorations/${encodeURIComponent(explorationId)}/companies/${encodeURIComponent(companyLinkId)}/hypotheses`,
  );
}
