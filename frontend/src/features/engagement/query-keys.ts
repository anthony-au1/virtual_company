export const engagementCampaignsRootQueryKey = [
  "engagement-campaigns",
] as const;
export const engagementCampaignsQueryKey = (limit = 50, offset = 0) =>
  [...engagementCampaignsRootQueryKey, limit, offset] as const;

export const engagementCampaignQueryKey = (campaignId: string) =>
  ["engagement-campaign", campaignId] as const;

export const engagementRunsRootQueryKey = ["engagement-runs"] as const;
export const engagementRunsCampaignQueryKey = (campaignId: string) =>
  [...engagementRunsRootQueryKey, campaignId] as const;

export const engagementRunsQueryKey = (
  campaignId: string,
  limit = 50,
  offset = 0,
) => [...engagementRunsCampaignQueryKey(campaignId), limit, offset] as const;

export const engagementRunQueryKey = (campaignId: string, runId: string) =>
  ["engagement-run", campaignId, runId] as const;

export const engagementStrategiesRootQueryKey = [
  "engagement-strategies",
] as const;
export const engagementStrategiesQueryKey = (
  campaignId: string,
  runId: string,
) => [...engagementStrategiesRootQueryKey, campaignId, runId] as const;
export const engagementStrategyQueryKey = (
  campaignId: string,
  runId: string,
  strategyId: string,
) => [...engagementStrategiesQueryKey(campaignId, runId), strategyId] as const;

export const contactDiscoveryRunsRootQueryKey = (
  campaignId: string,
  runId: string,
  strategyId: string,
) => ["contact-discovery-runs", campaignId, runId, strategyId] as const;
export const contactDiscoveryRunsHistoryRootQueryKey = (
  campaignId: string,
  runId: string,
  strategyId: string,
) =>
  [
    ...contactDiscoveryRunsRootQueryKey(campaignId, runId, strategyId),
    "history",
  ] as const;
export const contactDiscoveryRunsQueryKey = (
  campaignId: string,
  runId: string,
  strategyId: string,
  limit = 25,
  offset = 0,
) =>
  [
    ...contactDiscoveryRunsHistoryRootQueryKey(campaignId, runId, strategyId),
    limit,
    offset,
  ] as const;
export const contactDiscoveryRunQueryKey = (
  campaignId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
) =>
  [
    ...contactDiscoveryRunsRootQueryKey(campaignId, runId, strategyId),
    discoveryRunId,
  ] as const;
export const contactDiscoveryContactsQueryKey = (
  campaignId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
) =>
  [
    "contact-discovery-contacts",
    campaignId,
    runId,
    strategyId,
    discoveryRunId,
  ] as const;

export const outreachDraftsRootQueryKey = (
  campaignId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
) =>
  ["outreach-drafts", campaignId, runId, strategyId, discoveryRunId] as const;
export const outreachDraftsQueryKey = (
  campaignId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
  limit = 25,
  offset = 0,
) =>
  [
    ...outreachDraftsRootQueryKey(
      campaignId,
      runId,
      strategyId,
      discoveryRunId,
    ),
    limit,
    offset,
  ] as const;
export const outreachDraftQueryKey = (
  campaignId: string,
  runId: string,
  strategyId: string,
  discoveryRunId: string,
  draftId: string,
) =>
  [
    "outreach-draft",
    campaignId,
    runId,
    strategyId,
    discoveryRunId,
    draftId,
  ] as const;

export const eligibleExplorationsQueryKey = (limit = 50, offset = 0) =>
  ["eligible-engagement-explorations", limit, offset] as const;
