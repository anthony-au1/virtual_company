import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EngagementStrategyDetailsPage } from "@/features/engagement/components/engagement-strategy-details-page";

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
  generated_strategy_count: 1,
  targets: [],
};

const strategy = {
  id: "strategy-1",
  engagement_target_id: "target-1",
  status: "PROPOSED",
  name: "Integration strategy",
  value_proposition: "Improve integration workflows for Alpine Payments.",
  outreach_angle: "Discuss the integration roadmap.",
  target_roles: [{ role: "CTO", priority: 1, reason: "Owns the roadmap." }],
  reasoning: "Supported by the selected hypothesis.",
  hypotheses: [{ id: "hyp-1", statement: "Needs integration support." }],
  created_at: "2026-12-02T10:02:00Z",
  updated_at: "2026-12-02T10:02:00Z",
};

function jsonResponse(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "content-type": "application/json" },
  });
}

const emptyDiscoveryHistory = { items: [], total: 0, limit: 25, offset: 0 };

function routePayload(input: RequestInfo | URL, fallback: unknown) {
  const url = String(input);
  if (url.includes("/contact-discovery-runs?")) return emptyDiscoveryHistory;
  return url.includes("/strategies/strategy-1") ? strategy : fallback;
}

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const view = render(
    <QueryClientProvider client={client}>
      <EngagementStrategyDetailsPage
        campaignId="eng-1"
        runId="run-1"
        strategyId="strategy-1"
      />
    </QueryClientProvider>,
  );
  return { ...view, client };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  navigation.push.mockReset();
});

describe("Persisted Engagement Strategy details", () => {
  it("shows persisted Strategy fields and parent navigation", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input) =>
        jsonResponse(routePayload(input, run)),
      );
    renderPage();

    expect(
      await screen.findByRole("heading", { name: "Integration strategy" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Improve integration workflows for Alpine Payments."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Discuss the integration roadmap."),
    ).toBeInTheDocument();
    expect(screen.getByText("Owns the roadmap.")).toBeInTheDocument();
    expect(screen.getByText("Needs integration support.")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Growth Campaign" }),
    ).toHaveAttribute("href", "/engagements/eng-1");
    expect(screen.getByRole("link", { name: "Run run-1" })).toHaveAttribute(
      "href",
      "/engagements/eng-1/runs/run-1",
    );
    expect(fetchSpy).toHaveBeenCalledTimes(3);
  });

  it("approves a proposed Strategy, invalidates related queries, and hides lifecycle actions", async () => {
    const updated = { ...strategy, status: "APPROVED" };
    let current = strategy;
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input) => {
        const url = String(input);
        if (url.endsWith("/approve")) {
          current = updated;
          return jsonResponse(updated);
        }
        if (url.includes("/contact-discovery-runs?"))
          return jsonResponse(emptyDiscoveryHistory);
        if (url.endsWith("/strategies/strategy-1"))
          return jsonResponse(current);
        if (url.endsWith("/strategies")) return jsonResponse([current]);
        return jsonResponse(run);
      });
    const { client } = renderPage();
    const invalidate = vi.spyOn(client, "invalidateQueries");

    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    await waitFor(() =>
      expect(
        fetchSpy.mock.calls.some(([url]) => String(url).endsWith("/approve")),
      ).toBe(true),
    );
    expect(await screen.findByText("APPROVED")).toBeInTheDocument();
    await waitFor(() => expect(invalidate).toHaveBeenCalled());
    expect(
      screen.queryByRole("button", { name: "Approve" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Discard" }),
    ).not.toBeInTheDocument();
    expect(
      fetchSpy.mock.calls.some(([url]) => String(url).endsWith("/approve")),
    ).toBe(true);
  });

  it("requires confirmation for discard and reports lifecycle conflicts", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/discard")) {
        return jsonResponse(
          { detail: "Only proposed strategies can be discarded" },
          409,
        );
      }
      return jsonResponse(routePayload(input, run));
    });
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Discard" }));
    expect(await screen.findByRole("alertdialog")).toHaveTextContent(
      "Discarding finalizes",
    );
    fireEvent.click(screen.getByRole("button", { name: "Discard Strategy" }));

    expect(await screen.findByText(/no longer proposed/i)).toBeInTheDocument();
    expect(
      screen.getByText("Only proposed strategies can be discarded"),
    ).toBeInTheDocument();
  });

  it("confirms Strategy deletion, handles conflict, and does not navigate on failure", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (init?.method === "DELETE") {
        return jsonResponse(
          { detail: "Strategy has Contact Discovery history" },
          409,
        );
      }
      if (url.includes("/contact-discovery-runs?"))
        return jsonResponse(emptyDiscoveryHistory);
      if (url.endsWith("/strategies/strategy-1") && !url.includes("/approve")) {
        return jsonResponse(strategy);
      }
      return jsonResponse(run);
    });
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "Delete Strategy" }),
    );
    expect(await screen.findByRole("alertdialog")).toHaveTextContent(
      "blocked while this Strategy has Contact Discovery history",
    );
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Delete Strategy",
      }),
    );

    expect(
      await screen.findByText(
        /contact discovery history and cannot be deleted/i,
      ),
    ).toBeInTheDocument();
    expect(navigation.push).not.toHaveBeenCalled();
  });

  it("deletes a Strategy after confirmation and navigates to its Run", async () => {
    let finishDelete: ((response: Response) => void) | undefined;
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation((input, init) => {
        const url = String(input);
        if (init?.method === "DELETE")
          return new Promise<Response>((resolve) => {
            finishDelete = resolve;
          });
        if (url.includes("/contact-discovery-runs?"))
          return Promise.resolve(jsonResponse(emptyDiscoveryHistory));
        if (url.endsWith("/strategies")) {
          return Promise.resolve(jsonResponse([strategy]));
        }
        return Promise.resolve(
          jsonResponse(url.includes("/strategies/strategy-1") ? strategy : run),
        );
      });
    const { client } = renderPage();
    const invalidate = vi.spyOn(client, "invalidateQueries");

    fireEvent.click(
      await screen.findByRole("button", { name: "Delete Strategy" }),
    );
    const dialog = await screen.findByRole("alertdialog");
    const confirm = within(dialog).getByRole("button", {
      name: "Delete Strategy",
    });
    fireEvent.click(confirm);
    fireEvent.click(confirm);
    await waitFor(() => expect(confirm).toBeDisabled());
    expect(
      fetchSpy.mock.calls.filter(([, init]) => init?.method === "DELETE"),
    ).toHaveLength(1);
    finishDelete?.(new Response(null, { status: 204 }));

    await waitFor(() =>
      expect(navigation.push).toHaveBeenCalledWith(
        "/engagements/eng-1/runs/run-1",
      ),
    );
    expect(invalidate).toHaveBeenCalled();
    expect(
      fetchSpy.mock.calls.some(([, init]) => init?.method === "DELETE"),
    ).toBe(true);
  });
});
