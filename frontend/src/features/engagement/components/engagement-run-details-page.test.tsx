import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EngagementRunDetailsPage } from "@/features/engagement/components/engagement-run-details-page";

const run = {
  id: "run-1",
  engagement_id: "eng-1",
  engagement_name: "Growth Campaign",
  exploration_id: "exp-1",
  exploration_name: "Expansion research",
  source_exploration_run_id: "source-run-1",
  source_exploration_run_status: "COMPLETED",
  source_exploration_run_started_at: "2026-12-01T09:00:00Z",
  source_exploration_run_completed_at: "2026-12-01T09:10:00Z",
  max_strategies: 5,
  status: "COMPLETED",
  error_message: null,
  created_at: "2026-12-02T10:00:00Z",
  started_at: "2026-12-02T10:01:00Z",
  completed_at: "2026-12-02T10:04:00Z",
  updated_at: "2026-12-02T10:04:00Z",
  selected_hypothesis_count: 1,
  generated_strategy_count: 2,
  targets: [
    {
      id: "target-1",
      exploration_company_id: "company-link-1",
      company_id: "company-1",
      company_name: "Alpine Payments",
      hypotheses: [{ id: "hyp-1", statement: "Needs integration support." }],
    },
  ],
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Persisted Engagement Run details", () => {
  it("reconstructs source and target context from the canonical targets response", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        new Response(JSON.stringify(run), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      );
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={client}>
        <EngagementRunDetailsPage campaignId="eng-1" runId="run-1" />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByRole("heading", { name: "Run run-1" }),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole("link", { name: "Growth Campaign" })[0],
    ).toHaveAttribute("href", "/engagements/eng-1");
    expect(
      screen.getByRole("link", { name: "Expansion research" }),
    ).toHaveAttribute("href", "/explorations/exp-1");
    expect(screen.getByRole("link", { name: "source-run-1" })).toHaveAttribute(
      "href",
      "/explorations/exp-1/runs/source-run-1",
    );
    expect(screen.getByText("Alpine Payments")).toBeInTheDocument();
    expect(screen.getByText("Needs integration support.")).toBeInTheDocument();
    expect(screen.getByText("3m 0s")).toBeInTheDocument();
    expect(fetchSpy.mock.calls[0][0]).toContain(
      "/api/v1/engagements/eng-1/runs/run-1",
    );
    expect(
      JSON.stringify(client.getQueryData(["engagement-run", "eng-1", "run-1"])),
    ).not.toContain("target_companies");
  });
});
