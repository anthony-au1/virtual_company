import { apiFetch } from "@/lib/api/client";

// The backend permits up to 10 contacts at one-at-a-time concurrency with a
// 300-second per-contact bound (50 minutes) plus sequential persistence. Keep
// a 10-minute allowance for non-provider work; deployments may impose a lower
// upstream request deadline and must be configured separately.
const OUTREACH_GENERATION_REQUEST_TIMEOUT_MS = 3_600_000;

export type EngagementRunStatus =
  | "QUEUED"
  | "RUNNING"
  | "COMPLETED"
  | "PARTIALLY_COMPLETED"
  | "FAILED"
  | "CANCELLED";
export type EngagementStrategyStatus = "PROPOSED" | "APPROVED" | "DISCARDED";
export type ContactDiscoveryRunStatus =
  "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED" | "CANCELLED";
export type ContactVerificationStatus =
  "VERIFIED" | "PARTIALLY_VERIFIED" | "UNVERIFIED";
export type OutreachMessageType = "INITIAL" | "FOLLOW_UP";
export type OutreachChannel = "EMAIL" | "LINKEDIN";

export type EngagementCampaign = {
  id: string;
  name: string;
  description: string | null;
  exploration_id: string;
  exploration: { id: string; name: string };
  run_count: number;
  created_at: string;
  updated_at: string;
};
export type EngagementCampaignPage = {
  items: EngagementCampaign[];
  total: number;
  limit: number;
  offset: number;
};
export type CreateEngagementCampaign = {
  name: string;
  exploration_id: string;
  description?: string | null;
};
export type UpdateEngagementCampaign = Partial<CreateEngagementCampaign>;

export type EngagementRunTargetInput = {
  exploration_company_id: string;
  hypothesis_ids?: string[];
};
export type CreateEngagementRun = {
  targets: [EngagementRunTargetInput];
  max_strategies?: number;
};
export type EngagementRun = {
  id: string;
  engagement_id: string;
  max_strategies: number;
  status: EngagementRunStatus;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
};
export type EngagementRunTargetSummary = {
  id: string;
  exploration_company_id: string;
  company_id: string;
  company_name: string;
};
export type EngagementRunSummary = EngagementRun & {
  engagement_name: string;
  exploration_id: string;
  exploration_name: string;
  source_exploration_run_id: string;
  source_exploration_run_status:
    | "READY"
    | "QUEUED"
    | "RUNNING"
    | "COMPLETED"
    | "PARTIAL"
    | "FAILED"
    | "CANCELLED";
  source_exploration_run_started_at: string;
  source_exploration_run_completed_at: string | null;
  target_companies: EngagementRunTargetSummary[];
  selected_hypothesis_count: number;
  generated_strategy_count: number;
};
export type EngagementRunPage = {
  items: EngagementRunSummary[];
  total: number;
  limit: number;
  offset: number;
};
export type EngagementRunDetail = EngagementRun & {
  engagement_name: string;
  exploration_id: string;
  exploration_name: string;
  source_exploration_run_id: string;
  source_exploration_run_status: EngagementRunSummary["source_exploration_run_status"];
  source_exploration_run_started_at: string;
  source_exploration_run_completed_at: string | null;
  selected_hypothesis_count: number;
  generated_strategy_count: number;
  targets: Array<
    EngagementRunTargetSummary & {
      hypotheses: Array<{ id: string; statement: string }>;
    }
  >;
};
export type EngagementRunTarget = {
  id: string;
  exploration_company_id: string;
};
export type EngagementRunCreated = EngagementRun & {
  targets: EngagementRunTarget[];
};

export type EngagementStrategyTargetRole = {
  role: string;
  priority: number;
  reason: string;
};
export type EngagementStrategyHypothesis = { id: string; statement: string };
export type EngagementStrategy = {
  id: string;
  engagement_target_id: string;
  status: EngagementStrategyStatus;
  name: string;
  value_proposition: string;
  outreach_angle: string;
  target_roles: EngagementStrategyTargetRole[];
  reasoning: string | null;
  hypotheses: EngagementStrategyHypothesis[];
  created_at: string;
  updated_at: string;
};

type ContactDiscoveryRunBase = {
  id: string;
  engagement_strategy_id: string;
  status: ContactDiscoveryRunStatus;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
};
export type ContactDiscoveryRun = ContactDiscoveryRunBase & {
  workflow_execution_id: string | null;
};
export type ContactDiscoveryRunSummary = ContactDiscoveryRunBase & {
  contact_count: number;
};
export type ContactDiscoveryRunPage = {
  items: ContactDiscoveryRunSummary[];
  total: number;
  limit: number;
  offset: number;
};
export type ContactDiscoveryExecution = ContactDiscoveryRun & {
  workflow_execution_id: string;
};
export type EngagementContactSource = { url: string; description: string };
export type EngagementContact = {
  id: string;
  discovery_run_id: string;
  full_name: string;
  job_title: string | null;
  company_name: string | null;
  email: string | null;
  linkedin_url: string | null;
  source_urls: EngagementContactSource[];
  discovery_reason: string | null;
  verification_status: ContactVerificationStatus;
  created_at: string;
  updated_at: string;
};

export type OutreachDraft = {
  id: string;
  contact_id: string;
  contact_discovery_run_id: string;
  message_type: OutreachMessageType;
  channel: OutreachChannel;
  subject: string | null;
  body: string;
  reason: string | null;
  created_at: string;
  updated_at: string;
};
export type GenerateOutreachDrafts = {
  contact_ids: string[];
  message_type: OutreachMessageType;
  channel: OutreachChannel;
};
export type OutreachDraftGeneration = {
  contact_discovery_run_id: string;
  requested_count: number;
  successful_count: number;
  failed_count: number;
  drafts: OutreachDraft[];
  failures: Array<{
    contact_id: string;
    error_category: string;
    error: string;
  }>;
};
export type OutreachDraftList = {
  items: OutreachDraft[];
  total: number;
  limit: number;
  offset: number;
};
export type UpdateOutreachDraft = {
  subject?: string | null;
  body?: string;
  reason?: string | null;
};

const root = (engagementId: string) =>
  `/api/v1/engagements/${encodeURIComponent(engagementId)}`;
const runPath = (engagementId: string, runId: string) =>
  `${root(engagementId)}/runs/${encodeURIComponent(runId)}`;
const strategyPath = (
  engagementId: string,
  runId: string,
  strategyId: string,
) =>
  `${runPath(engagementId, runId)}/strategies/${encodeURIComponent(strategyId)}`;
const discoveryPath = (
  engagementId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
) =>
  `${strategyPath(engagementId, runId, strategyId)}/contact-discovery-runs/${encodeURIComponent(discoveryRunId)}`;

export function listEngagementCampaigns(
  pagination: { explorationId?: string; limit?: number; offset?: number } = {},
): Promise<EngagementCampaignPage> {
  const query = new URLSearchParams();
  if (pagination.explorationId)
    query.set("exploration_id", pagination.explorationId);
  if (pagination.limit !== undefined)
    query.set("limit", String(pagination.limit));
  if (pagination.offset !== undefined)
    query.set("offset", String(pagination.offset));
  const suffix = query.size ? `?${query}` : "";
  return apiFetch(`/api/v1/engagements${suffix}`);
}
export function getEngagementCampaign(id: string): Promise<EngagementCampaign> {
  return apiFetch(root(id));
}
export function createEngagementCampaign(
  payload: CreateEngagementCampaign,
): Promise<EngagementCampaign> {
  return apiFetch("/api/v1/engagements", { method: "POST", body: payload });
}
export function updateEngagementCampaign(
  id: string,
  payload: UpdateEngagementCampaign,
): Promise<EngagementCampaign> {
  return apiFetch(root(id), { method: "PATCH", body: payload });
}
export function deleteEngagementCampaign(id: string): Promise<void> {
  return apiFetch(root(id), { method: "DELETE" });
}
export function listEngagementRuns(
  engagementId: string,
  pagination: { limit?: number; offset?: number } = {},
): Promise<EngagementRunPage> {
  const query = new URLSearchParams();
  if (pagination.limit !== undefined)
    query.set("limit", String(pagination.limit));
  if (pagination.offset !== undefined)
    query.set("offset", String(pagination.offset));
  return apiFetch(`${root(engagementId)}/runs${query.size ? `?${query}` : ""}`);
}
export function getEngagementRun(
  engagementId: string,
  runId: string,
): Promise<EngagementRunDetail> {
  return apiFetch(runPath(engagementId, runId));
}
export function createEngagementRun(
  engagementId: string,
  payload: CreateEngagementRun,
): Promise<EngagementRunCreated> {
  return apiFetch(`${root(engagementId)}/runs`, {
    method: "POST",
    body: payload,
  });
}
export function deleteEngagementRun(
  engagementId: string,
  runId: string,
): Promise<void> {
  return apiFetch(runPath(engagementId, runId), { method: "DELETE" });
}
export function listEngagementStrategies(
  engagementId: string,
  runId: string,
): Promise<EngagementStrategy[]> {
  return apiFetch(`${runPath(engagementId, runId)}/strategies`);
}
export function getEngagementStrategy(
  engagementId: string,
  runId: string,
  strategyId: string,
): Promise<EngagementStrategy> {
  return apiFetch(strategyPath(engagementId, runId, strategyId));
}
export function approveEngagementStrategy(
  engagementId: string,
  runId: string,
  strategyId: string,
): Promise<EngagementStrategy> {
  return apiFetch(`${strategyPath(engagementId, runId, strategyId)}/approve`, {
    method: "POST",
  });
}
export function discardEngagementStrategy(
  engagementId: string,
  runId: string,
  strategyId: string,
): Promise<EngagementStrategy> {
  return apiFetch(`${strategyPath(engagementId, runId, strategyId)}/discard`, {
    method: "POST",
  });
}
export function deleteEngagementStrategy(
  engagementId: string,
  runId: string,
  strategyId: string,
): Promise<void> {
  return apiFetch(strategyPath(engagementId, runId, strategyId), {
    method: "DELETE",
  });
}
export function createContactDiscoveryRun(
  engagementId: string,
  runId: string,
  strategyId: string,
): Promise<ContactDiscoveryRun> {
  return apiFetch(
    `${strategyPath(engagementId, runId, strategyId)}/contact-discovery-runs`,
    { method: "POST" },
  );
}
export function listContactDiscoveryRuns(
  engagementId: string,
  runId: string,
  strategyId: string,
  pagination: { limit?: number; offset?: number } = {},
): Promise<ContactDiscoveryRunPage> {
  const query = new URLSearchParams();
  if (pagination.limit !== undefined)
    query.set("limit", String(pagination.limit));
  if (pagination.offset !== undefined)
    query.set("offset", String(pagination.offset));
  return apiFetch(
    `${strategyPath(engagementId, runId, strategyId)}/contact-discovery-runs${query.size ? `?${query}` : ""}`,
  );
}
export function getContactDiscoveryRun(
  engagementId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
): Promise<ContactDiscoveryRun> {
  return apiFetch(
    discoveryPath(engagementId, runId, strategyId, discoveryRunId),
  );
}
export function executeContactDiscoveryRun(
  engagementId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
): Promise<ContactDiscoveryExecution> {
  return apiFetch(
    `${discoveryPath(engagementId, runId, strategyId, discoveryRunId)}/execute`,
    { method: "POST" },
  );
}
export function listDiscoveredContacts(
  engagementId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
): Promise<EngagementContact[]> {
  return apiFetch(
    `${discoveryPath(engagementId, runId, strategyId, discoveryRunId)}/contacts`,
  );
}
export function generateOutreachDrafts(
  engagementId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
  payload: GenerateOutreachDrafts,
): Promise<OutreachDraftGeneration> {
  return apiFetch(
    `${discoveryPath(engagementId, runId, strategyId, discoveryRunId)}/outreach-drafts/generate`,
    {
      method: "POST",
      body: payload,
      signal: AbortSignal.timeout(OUTREACH_GENERATION_REQUEST_TIMEOUT_MS),
    },
  );
}
export function listOutreachDrafts(
  engagementId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
  pagination: { limit?: number; offset?: number } = {},
): Promise<OutreachDraftList> {
  const query = new URLSearchParams();
  if (pagination.limit !== undefined)
    query.set("limit", String(pagination.limit));
  if (pagination.offset !== undefined)
    query.set("offset", String(pagination.offset));
  const suffix = query.size ? `?${query}` : "";
  return apiFetch(
    `${discoveryPath(engagementId, runId, strategyId, discoveryRunId)}/outreach-drafts${suffix}`,
  );
}
export function getOutreachDraft(
  engagementId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
  draftId: string,
): Promise<OutreachDraft> {
  return apiFetch(
    `${discoveryPath(engagementId, runId, strategyId, discoveryRunId)}/outreach-drafts/${encodeURIComponent(draftId)}`,
  );
}
export function updateOutreachDraft(
  engagementId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
  draftId: string,
  payload: UpdateOutreachDraft,
): Promise<OutreachDraft> {
  return apiFetch(
    `${discoveryPath(engagementId, runId, strategyId, discoveryRunId)}/outreach-drafts/${encodeURIComponent(draftId)}`,
    { method: "PATCH", body: payload },
  );
}
export function deleteOutreachDraft(
  engagementId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
  draftId: string,
): Promise<void> {
  return apiFetch(
    `${discoveryPath(engagementId, runId, strategyId, discoveryRunId)}/outreach-drafts/${encodeURIComponent(draftId)}`,
    { method: "DELETE" },
  );
}
