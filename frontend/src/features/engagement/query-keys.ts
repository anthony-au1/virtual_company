export const engagementCampaignsRootQueryKey = [
  "engagement-campaigns",
] as const;
export const engagementCampaignsQueryKey = (limit = 50, offset = 0) =>
  [...engagementCampaignsRootQueryKey, limit, offset] as const;

export const engagementCampaignQueryKey = (campaignId: string) =>
  ["engagement-campaign", campaignId] as const;

export const engagementRunsQueryKey = (
  campaignId: string,
  limit = 50,
  offset = 0,
) => ["engagement-runs", campaignId, limit, offset] as const;

export const engagementRunQueryKey = (campaignId: string, runId: string) =>
  ["engagement-run", campaignId, runId] as const;

export const engagementRunsRootQueryKey = ["engagement-runs"] as const;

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

export const eligibleExplorationsQueryKey = (limit = 50, offset = 0) =>
  ["eligible-engagement-explorations", limit, offset] as const;
