import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ContactDiscoveryRunDetailsPage } from "@/features/engagement/components/contact-discovery-run-details-page";
import {
  contactDiscoveryContactsQueryKey,
  contactDiscoveryRunsHistoryRootQueryKey,
  engagementStrategyQueryKey,
} from "@/features/engagement/query-keys";

const discovery = {
  id: "discovery-1",
  engagement_strategy_id: "strategy-1",
  status: "QUEUED",
  error_message: null,
  created_at: "2026-12-16T01:00:00Z",
  started_at: null,
  completed_at: null,
  updated_at: "2026-12-16T01:00:00Z",
  workflow_execution_id: null,
};
const engagementRun = {
  id: "run-1",
  engagement_id: "campaign-1",
  engagement_name: "Campaign",
  max_strategies: 5,
  status: "COMPLETED",
  error_message: null,
  created_at: "2026-12-15T10:00:00Z",
  started_at: null,
  completed_at: null,
  updated_at: "2026-12-15T10:00:00Z",
  exploration_id: "exploration-1",
  exploration_name: "Exploration",
  source_exploration_run_id: "source-run-1",
  source_exploration_run_status: "COMPLETED",
  source_exploration_run_started_at: "2026-12-14T10:00:00Z",
  source_exploration_run_completed_at: null,
  selected_hypothesis_count: 1,
  generated_strategy_count: 1,
  targets: [],
};
const strategy = {
  id: "strategy-1",
  engagement_target_id: "target-1",
  status: "APPROVED",
  name: "Strategy One",
  value_proposition: "Value",
  outreach_angle: "Angle",
  target_roles: [{ role: "CTO", priority: 1, reason: "Decision maker" }],
  reasoning: null,
  hypotheses: [],
  created_at: "2026-12-15T10:00:00Z",
  updated_at: "2026-12-15T10:00:00Z",
};
const contact = {
  id: "contact-1",
  discovery_run_id: "discovery-1",
  full_name: "Ada Example",
  job_title: "CTO",
  company_name: "Example Co",
  email: null,
  linkedin_url: "https://linkedin.com/in/ada",
  source_urls: [
    {
      url: "https://example.com/profile",
      description: "Company leadership page",
    },
  ],
  discovery_reason: "Matches the target role",
  verification_status: "VERIFIED",
  created_at: "2026-12-16T01:04:00Z",
  updated_at: "2026-12-16T01:04:00Z",
};

function response(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function renderPage(discoveryRunId = "discovery-1") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <ContactDiscoveryRunDetailsPage
          campaignId="campaign-1"
          runId="run-1"
          strategyId="strategy-1"
          discoveryRunId={discoveryRunId}
        />
      </QueryClientProvider>,
    ),
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe("Contact Discovery Run details", () => {
  it("loads persisted parents and contacts without executing on page load", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input) => {
        const url = String(input);
        if (url.endsWith("/contacts")) return response([contact]);
        if (url.includes("/outreach-drafts"))
          return response({ items: [], total: 0, limit: 25, offset: 0 });
        if (url.endsWith("/contact-discovery-runs/discovery-1"))
          return response(discovery);
        if (url.endsWith("/runs/run-1/strategies/strategy-1"))
          return response(strategy);
        if (url.endsWith("/runs/run-1")) return response(engagementRun);
        return response({ detail: "not found" }, 404);
      });
    renderPage();

    expect(
      await screen.findByRole("heading", { name: "Ada Example" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Company leadership page")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /example.com\/profile/ }),
    ).toHaveAttribute("href", "https://example.com/profile");
    expect(screen.getByText("Matches the target role")).toBeInTheDocument();
    expect(screen.getByText("Started").parentElement).toHaveTextContent("—");
    expect(
      fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(0);
    expect(
      screen.getByRole("button", { name: "Execute Contact Discovery" }),
    ).toBeInTheDocument();
  });

  it("does not poll an unscheduled queued Run", async () => {
    let detailRequests = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/contact-discovery-runs/discovery-1")) {
        detailRequests += 1;
        return response(discovery);
      }
      if (url.endsWith("/contacts")) return response([]);
      if (url.includes("/outreach-drafts"))
        return response({ items: [], total: 0, limit: 25, offset: 0 });
      if (url.endsWith("/runs/run-1/strategies/strategy-1"))
        return response(strategy);
      return response(engagementRun);
    });
    renderPage();
    expect(
      await screen.findByRole("button", { name: "Execute Contact Discovery" }),
    ).toBeEnabled();

    await new Promise((resolve) => setTimeout(resolve, 2700));
    expect(detailRequests).toBe(1);
  }, 5000);

  it("disables execution and polls a queued Run with registered execution", async () => {
    let detailRequests = 0;
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/contact-discovery-runs/discovery-1")) {
        detailRequests += 1;
        return response({ ...discovery, workflow_execution_id: "execution-1" });
      }
      if (url.endsWith("/contacts")) return response([]);
      if (url.includes("/outreach-drafts"))
        return response({ items: [], total: 0, limit: 25, offset: 0 });
      if (url.endsWith("/runs/run-1/strategies/strategy-1"))
        return response(strategy);
      return response(engagementRun);
    });
    renderPage();
    const execute = await screen.findByRole("button", { name: "Already scheduled" });
    expect(execute).toBeDisabled();
    expect(execute).toHaveAttribute("title", expect.stringContaining("registered"));
    await waitFor(() => expect(detailRequests).toBeGreaterThan(1), { timeout: 4000 });
    expect(fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
  }, 5000);

  it("does not poll after the detail request fails", async () => {
    let detailRequests = 0;
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/contact-discovery-runs/discovery-1")) {
        detailRequests += 1;
        return response({ detail: "Run not found" }, 404);
      }
      if (url.endsWith("/runs/run-1/strategies/strategy-1"))
        return response(strategy);
      return response(engagementRun);
    });
    renderPage();
    expect(
      await screen.findByRole("heading", {
        name: "Contact Discovery Run could not be loaded",
      }),
    ).toBeInTheDocument();

    await new Promise((resolve) => setTimeout(resolve, 2700));
    expect(detailRequests).toBe(1);
    expect(fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: /Execute Contact Discovery/ })).not.toBeInTheDocument();
  }, 5000);

  it("disables Execute after a failed detail refresh and restores it after reconciliation", async () => {
    let detailResponse = response(discovery);
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/contact-discovery-runs/discovery-1"))
        return detailResponse;
      if (url.endsWith("/contacts")) return response([]);
      if (url.includes("/outreach-drafts"))
        return response({ items: [], total: 0, limit: 25, offset: 0 });
      if (url.endsWith("/runs/run-1/strategies/strategy-1"))
        return response(strategy);
      return response(engagementRun);
    });
    renderPage();

    const execute = await screen.findByRole("button", {
      name: "Execute Contact Discovery",
    });
    expect(execute).toBeEnabled();

    detailResponse = response({ detail: "Run not found" }, 404);
    fireEvent.click(screen.getByRole("button", { name: /^Refresh$/ }));
    expect(
      await screen.findByText(/Latest execution status could not be refreshed/),
    ).toBeInTheDocument();
    await waitFor(() => expect(execute).toBeDisabled());
    expect(fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);

    detailResponse = response(discovery);
    fireEvent.click(screen.getByRole("button", { name: /^Refresh$/ }));
    await waitFor(() => expect(execute).toBeEnabled());

    detailResponse = response({
      ...discovery,
      workflow_execution_id: "execution-1",
    });
    fireEvent.click(screen.getByRole("button", { name: /^Refresh$/ }));
    await waitFor(() => expect(execute).toBeDisabled());
    expect(fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
  });

  it("disables Execute when a cached required Strategy refresh fails", async () => {
    let strategyResponse = response(strategy);
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/contact-discovery-runs/discovery-1"))
        return response(discovery);
      if (url.endsWith("/contacts")) return response([]);
      if (url.includes("/outreach-drafts"))
        return response({ items: [], total: 0, limit: 25, offset: 0 });
      if (url.endsWith("/runs/run-1/strategies/strategy-1"))
        return strategyResponse;
      return response(engagementRun);
    });
    const { client } = renderPage();

    const execute = await screen.findByRole("button", {
      name: "Execute Contact Discovery",
    });
    expect(execute).toBeEnabled();
    strategyResponse = response({ detail: "Strategy unavailable" }, 503);
    await client.refetchQueries({
      queryKey: engagementStrategyQueryKey("campaign-1", "run-1", "strategy-1"),
    });
    await waitFor(() => expect(execute).toBeDisabled());
    strategyResponse = response(strategy);
    await client.refetchQueries({
      queryKey: engagementStrategyQueryKey("campaign-1", "run-1", "strategy-1"),
    });
    await waitFor(() => expect(execute).toBeEnabled());
    expect(fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
  });

  it("supports local individual, Select All, and Clear Selection for eligible contacts", async () => {
    const contacts = [
      contact,
      { ...contact, id: "contact-2", full_name: "Grace Example" },
    ];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/contacts")) return response(contacts);
      if (url.includes("/outreach-drafts"))
        return response({ items: [], total: 0, limit: 25, offset: 0 });
      if (url.endsWith("/contact-discovery-runs/discovery-1"))
        return response({
          ...discovery,
          status: "COMPLETED",
          started_at: "2026-12-16T01:01:00Z",
          completed_at: "2026-12-16T01:05:00Z",
        });
      if (url.endsWith("/runs/run-1/strategies/strategy-1"))
        return response(strategy);
      return response(engagementRun);
    });
    renderPage();

    const ada = await screen.findByRole("checkbox", {
      name: "Select Ada Example",
    });
    const grace = screen.getByRole("checkbox", {
      name: "Select Grace Example",
    });
    expect(screen.getByText("0 selected")).toBeInTheDocument();
    fireEvent.click(ada);
    expect(screen.getByText("1 selected")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Select All" }));
    expect(screen.getByText("2 selected")).toBeInTheDocument();
    expect(ada).toBeChecked();
    expect(grace).toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "Clear Selection" }));
    expect(screen.getByText("0 selected")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Generate Outreach (0)" }),
    ).toBeDisabled();
  });

  it("does not carry contact selection into a different Discovery Run", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/contacts")) return response([contact]);
      if (url.includes("/outreach-drafts"))
        return response({ items: [], total: 0, limit: 25, offset: 0 });
      if (
        url.endsWith("/contact-discovery-runs/discovery-1") ||
        url.endsWith("/contact-discovery-runs/discovery-2")
      )
        return response({
          ...discovery,
          status: "COMPLETED",
          started_at: "2026-12-16T01:01:00Z",
          completed_at: "2026-12-16T01:05:00Z",
        });
      if (url.endsWith("/runs/run-1/strategies/strategy-1"))
        return response(strategy);
      return response(engagementRun);
    });
    const view = renderPage();
    fireEvent.click(
      await screen.findByRole("checkbox", { name: "Select Ada Example" }),
    );
    expect(screen.getByText("1 selected")).toBeInTheDocument();

    view.rerender(
      <QueryClientProvider client={view.client}>
        <ContactDiscoveryRunDetailsPage
          campaignId="campaign-1"
          runId="run-1"
          strategyId="strategy-1"
          discoveryRunId="discovery-2"
        />
      </QueryClientProvider>,
    );
    expect(
      await screen.findByRole("checkbox", { name: "Select Ada Example" }),
    ).not.toBeChecked();
    expect(screen.getByText("0 selected")).toBeInTheDocument();
  });

  it("executes only after explicit submission and preserves the created Run on dispatch failure", async () => {
    let detailRequests = 0;
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        if (init?.method === "POST")
          return response({ detail: "Queue outcome is unknown" }, 503);
        if (url.endsWith("/contacts")) return response([]);
        if (url.includes("/outreach-drafts"))
          return response({ items: [], total: 0, limit: 25, offset: 0 });
        if (url.endsWith("/contact-discovery-runs/discovery-1")) {
          detailRequests += 1;
          return response(
            detailRequests === 1
              ? discovery
              : { ...discovery, workflow_execution_id: "execution-1" },
          );
        }
        if (url.endsWith("/runs/run-1/strategies/strategy-1"))
          return response(strategy);
        return response(engagementRun);
      });
    renderPage();
    fireEvent.click(
      await screen.findByRole("button", { name: "Execute Contact Discovery" }),
    );

    expect(
      await screen.findByText(/dispatch result may be unknown/i),
    ).toBeInTheDocument();
    expect(
      fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(1);
    expect(
      screen.getByText(/This page shows persisted execution state/),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "Refresh persisted status" }),
      ).toBeInTheDocument(),
    );
    expect(detailRequests).toBe(1);
    fireEvent.click(screen.getByRole("button", { name: "Refresh persisted status" }));
    expect(await screen.findByRole("button", { name: "Already scheduled" })).toBeDisabled();
    expect(detailRequests).toBe(2);
    expect(
      fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(1);
  });

  it("updates the cached detail with the execution response", async () => {
    const execution = {
      ...discovery,
      workflow_execution_id: "execution-1",
    };
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (init?.method === "POST") return response(execution, 202);
      if (url.endsWith("/contact-discovery-runs/discovery-1"))
        return response(discovery);
      if (url.endsWith("/contacts")) return response([]);
      if (url.includes("/outreach-drafts"))
        return response({ items: [], total: 0, limit: 25, offset: 0 });
      if (url.endsWith("/runs/run-1/strategies/strategy-1"))
        return response(strategy);
      return response(engagementRun);
    });
    const { client } = renderPage();
    fireEvent.click(
      await screen.findByRole("button", { name: "Execute Contact Discovery" }),
    );
    expect(await screen.findByRole("button", { name: "Already scheduled" })).toBeDisabled();
    expect(
      client.getQueryData([
        "contact-discovery-runs",
        "campaign-1",
        "run-1",
        "strategy-1",
        "discovery-1",
      ]),
    ).toMatchObject(execution);
    expect(fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
  });

  it("stops polling at a terminal status and refreshes the final contacts", async () => {
    let statusRequests = 0;
    let contactRequests = 0;
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input) => {
        const url = String(input);
        if (url.endsWith("/contacts")) {
          contactRequests += 1;
          return response(contactRequests > 1 ? [contact] : []);
        }
        if (url.includes("/outreach-drafts"))
          return response({ items: [], total: 0, limit: 25, offset: 0 });
        if (url.endsWith("/contact-discovery-runs/discovery-1")) {
          statusRequests += 1;
          return response(
            statusRequests > 1
              ? {
                  ...discovery,
                  status: "COMPLETED",
                  started_at: "2026-12-16T01:01:00Z",
                  completed_at: "2026-12-16T01:05:00Z",
                }
              : {
                  ...discovery,
                  status: "RUNNING",
                  started_at: "2026-12-16T01:01:00Z",
                },
          );
        }
        if (url.endsWith("/runs/run-1/strategies/strategy-1"))
          return response(strategy);
        return response(engagementRun);
      });

    const { client } = renderPage();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    expect(await screen.findByText("RUNNING")).toBeInTheDocument();
    expect(
      await screen.findByText("COMPLETED", {}, { timeout: 4500 }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { name: "Ada Example" }),
    ).toBeInTheDocument();

    await new Promise((resolve) => setTimeout(resolve, 3000));
    expect(statusRequests).toBe(2);
    expect(contactRequests).toBe(2);
    expect(invalidate).toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: contactDiscoveryContactsQueryKey(
          "campaign-1",
          "run-1",
          "strategy-1",
          "discovery-1",
        ),
      }),
    );
    expect(invalidate).toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: contactDiscoveryRunsHistoryRootQueryKey(
          "campaign-1",
          "run-1",
          "strategy-1",
        ),
      }),
    );
    expect(
      fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(0);
  }, 10000);
});
