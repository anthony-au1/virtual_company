import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EngagementRunDetailsPage } from "@/features/engagement/components/engagement-run-details-page";
import {
  engagementRunsCampaignQueryKey,
  engagementRunsQueryKey,
} from "@/features/engagement/query-keys";

const navigation = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => navigation }));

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
const strategies = [
  {
    id: "strategy-1",
    engagement_target_id: "target-1",
    status: "PROPOSED",
    name: "Integration strategy",
    value_proposition: "Improve integration workflows for Alpine Payments.",
    outreach_angle: "Discuss the integration roadmap.",
    target_roles: [],
    reasoning: "Supported by the selected hypothesis.",
    hypotheses: [{ id: "hyp-1", statement: "Needs integration support." }],
    created_at: "2026-12-02T10:02:00Z",
    updated_at: "2026-12-02T10:02:00Z",
  },
];

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  navigation.push.mockReset();
});

describe("Persisted Engagement Run details", () => {
  it("reconstructs source and target context from the canonical targets response", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(
      async (input) =>
        new Response(
          JSON.stringify(
            String(input).includes("/strategies") ? strategies : run,
          ),
          {
            status: 200,
            headers: { "content-type": "application/json" },
          },
        ),
    );
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const invalidate = vi.spyOn(client, "invalidateQueries");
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
    expect(
      screen.getByRole("heading", { name: "Generated Strategies" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("link", { name: "Integration strategy" }),
    ).toHaveAttribute(
      "href",
      "/engagements/eng-1/runs/run-1/strategies/strategy-1",
    );
    const strategiesTable = screen.getByRole("table");
    const actionsHeader = screen.getByRole("columnheader", { name: "Actions" });
    const viewButton = screen.getByRole("link", { name: "View" });
    expect(strategiesTable).toHaveClass("table-fixed", "min-w-[57rem]");
    expect(actionsHeader).toHaveClass("w-28", "px-4", "text-right");
    expect(viewButton.closest("td")).toHaveClass("px-4", "text-right");
    expect(fetchSpy.mock.calls[0][0]).toContain(
      "/api/v1/engagements/eng-1/runs/run-1",
    );
    expect(
      JSON.stringify(client.getQueryData(["engagement-run", "eng-1", "run-1"])),
    ).not.toContain("target_companies");
    expect(invalidate).not.toHaveBeenCalled();
  });

  it("requires confirmation, prevents duplicate deletion, and returns to Campaign after success", async () => {
    let finishDelete: ((response: Response) => void) | undefined;
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation((input, init) => {
        const url = String(input);
        if (init?.method === "DELETE") {
          return new Promise<Response>((resolve) => {
            finishDelete = resolve;
          });
        }
        return Promise.resolve(
          new Response(
            JSON.stringify(url.includes("/strategies") ? strategies : run),
            {
              status: 200,
              headers: { "content-type": "application/json" },
            },
          ),
        );
      });
    const client = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
        mutations: { retry: false },
      },
    });
    const invalidate = vi.spyOn(client, "invalidateQueries");
    render(
      <QueryClientProvider client={client}>
        <EngagementRunDetailsPage campaignId="eng-1" runId="run-1" />
      </QueryClientProvider>,
    );

    fireEvent.click(await screen.findByRole("button", { name: "Delete Run" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(
      "Strategy or Contact Discovery history remains",
    );
    const confirm = within(dialog).getByRole("button", { name: "Delete Run" });
    fireEvent.click(confirm);
    fireEvent.click(confirm);
    await waitFor(() => expect(confirm).toBeDisabled());
    expect(
      fetchSpy.mock.calls.filter(([, init]) => init?.method === "DELETE"),
    ).toHaveLength(1);

    finishDelete?.(new Response(null, { status: 204 }));
    await waitFor(() =>
      expect(navigation.push).toHaveBeenCalledWith("/engagements/eng-1"),
    );
    expect(invalidate).toHaveBeenCalled();
  });

  it("shows the backend conflict when Run deletion is blocked", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (init?.method === "DELETE") {
        return new Response(
          JSON.stringify({ detail: "Run has active execution" }),
          {
            status: 409,
            headers: { "content-type": "application/json" },
          },
        );
      }
      return new Response(
        JSON.stringify(
          String(input).includes("/strategies") ? strategies : run,
        ),
        {
          status: 200,
          headers: { "content-type": "application/json" },
        },
      );
    });
    render(
      <QueryClientProvider
        client={
          new QueryClient({
            defaultOptions: {
              queries: { retry: false },
              mutations: { retry: false },
            },
          })
        }
      >
        <EngagementRunDetailsPage campaignId="eng-1" runId="run-1" />
      </QueryClientProvider>,
    );

    fireEvent.click(await screen.findByRole("button", { name: "Delete Run" }));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Delete Run",
      }),
    );

    expect(await screen.findByText(/execution is active/i)).toBeInTheDocument();
    expect(navigation.push).not.toHaveBeenCalled();
  });

  it("refreshes the Strategy list when Run polling observes completion", async () => {
    let runStatus = "RUNNING";
    let generated = [] as typeof strategies;
    let listCalls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/strategies")) {
        listCalls += 1;
        return new Response(JSON.stringify(generated), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }
      return new Response(JSON.stringify({ ...run, status: runStatus }), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    });
    const client = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
        mutations: { retry: false },
      },
    });
    const invalidate = vi.spyOn(client, "invalidateQueries");
    const ownerHistoryKey = engagementRunsQueryKey("eng-1");
    const unrelatedHistoryKey = engagementRunsQueryKey("eng-2");
    client.setQueryData(ownerHistoryKey, { items: [], total: 0 });
    client.setQueryData(unrelatedHistoryKey, { items: [], total: 0 });
    render(
      <QueryClientProvider client={client}>
        <EngagementRunDetailsPage campaignId="eng-1" runId="run-1" />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText(/Strategy Generation is still running/i),
    ).toBeInTheDocument();
    expect(listCalls).toBe(1);
    runStatus = "COMPLETED";
    generated = strategies;
    await act(async () => {
      await client.refetchQueries({
        queryKey: ["engagement-run", "eng-1", "run-1"],
      });
    });

    expect(
      await screen.findByRole("link", { name: "Integration strategy" }),
    ).toBeInTheDocument();
    await waitFor(() => expect(listCalls).toBe(2));
    expect(invalidate).toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: engagementRunsCampaignQueryKey("eng-1"),
      }),
    );
    expect(invalidate).not.toHaveBeenCalledWith(
      expect.objectContaining({ queryKey: ["engagement-runs"] }),
    );
    expect(client.getQueryState(ownerHistoryKey)?.isInvalidated).toBe(true);
    expect(client.getQueryState(unrelatedHistoryKey)?.isInvalidated).toBe(false);
  });

  it("continues polling Run status without periodically polling Strategies", async () => {
    let runRequests = 0;
    let strategyRequests = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/strategies")) {
        strategyRequests += 1;
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { "content-type": "application/json" },
        });
      }
      if (url.endsWith("/runs/run-1")) runRequests += 1;
      return new Response(JSON.stringify({ ...run, status: "RUNNING" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    });
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <EngagementRunDetailsPage campaignId="eng-1" runId="run-1" />
      </QueryClientProvider>,
    );
    expect(
      await screen.findByText(/Strategy Generation is still running/i),
    ).toBeInTheDocument();

    await new Promise((resolve) => setTimeout(resolve, 2700));
    expect(runRequests).toBeGreaterThan(1);
    expect(strategyRequests).toBe(1);
  }, 5000);

  it("distinguishes an empty completed Strategy result from a loading collection", async () => {
    let resolveStrategies: ((response: Response) => void) | undefined;
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      if (String(input).endsWith("/strategies")) {
        return new Promise<Response>((resolve) => {
          resolveStrategies = resolve;
        });
      }
      return Promise.resolve(
        new Response(JSON.stringify(run), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      );
    });
    render(
      <QueryClientProvider
        client={
          new QueryClient({ defaultOptions: { queries: { retry: false } } })
        }
      >
        <EngagementRunDetailsPage campaignId="eng-1" runId="run-1" />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Loading Strategies…")).toBeInTheDocument();
    resolveStrategies?.(
      new Response(JSON.stringify([]), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    expect(
      await screen.findByText("No Strategies were generated for this Run."),
    ).toBeInTheDocument();
  });

  it("shows a retryable error when the Strategy collection cannot be loaded", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      if (String(input).endsWith("/strategies")) {
        return new Response(
          JSON.stringify({ detail: "Temporary Strategy API failure" }),
          {
            status: 503,
            headers: { "content-type": "application/json" },
          },
        );
      }
      return new Response(JSON.stringify(run), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    });
    render(
      <QueryClientProvider
        client={
          new QueryClient({ defaultOptions: { queries: { retry: false } } })
        }
      >
        <EngagementRunDetailsPage campaignId="eng-1" runId="run-1" />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByRole("heading", {
        name: "Strategies could not be loaded",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Temporary Strategy API failure"),
    ).toBeInTheDocument();
  });
});
