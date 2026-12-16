"use client";

import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "@/lib/api/client";

export type WorkflowAvailability = "available" | "unavailable" | "unknown";
export type WorkflowAvailabilityResponse = {
  research: boolean;
  exploration: boolean;
  engagement: boolean;
};

export const workflowAvailabilityQueryKey = ["workflow-availability"] as const;

export function getWorkflowAvailability(): Promise<WorkflowAvailabilityResponse> {
  return apiFetch("/api/v1/workflows/availability");
}

export function useWorkflowAvailability() {
  const query = useQuery({
    queryKey: workflowAvailabilityQueryKey,
    queryFn: getWorkflowAvailability,
  });
  return {
    exploration: availability(query.data?.exploration, query),
    engagement: availability(query.data?.engagement, query),
    isLoading: query.isPending,
    isError: query.isError,
    refetch: query.refetch,
  };
}

function availability(value: boolean | undefined, query: { isError: boolean; isPending: boolean }): WorkflowAvailability {
  if (query.isError || query.isPending || value === undefined) return "unknown";
  return value ? "available" : "unavailable";
}
