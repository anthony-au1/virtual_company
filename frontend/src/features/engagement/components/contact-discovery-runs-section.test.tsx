import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ContactDiscoveryRunsSection } from "@/features/engagement/components/contact-discovery-runs-section";

const navigation = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => navigation }));

const history = {
  items: [
    {
      id: "discovery-1",
      engagement_strategy_id: "strategy-1",
      status: "COMPLETED",
      error_message: null,
      created_at: "2026-12-10T10:00:00Z",
      started_at: "2026-12-10T10:01:00Z",
      completed_at: "2026-12-10T10:05:00Z",
      updated_at: "2026-12-10T10:05:00Z",
      contact_count: 2,
    },
  ],
  total: 30,
  limit: 25,
  offset: 0,
};

function jsonResponse(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function renderSection(
  strategyStatus: "PROPOSED" | "APPROVED" | "DISCARDED" = "APPROVED",
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <ContactDiscoveryRunsSection
          campaignId="eng-1"
          runId="run-1"
          strategyId="strategy-1"
          strategyStatus={strategyStatus}
        />
      </QueryClientProvider>,
    ),
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  navigation.push.mockReset();
});

describe("Contact Discovery Run history", () => {
  it("shows persisted summaries and supports backend pagination", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(jsonResponse(history));
    renderSection("DISCARDED");

    expect(
      await screen.findByRole("link", { name: "discover" }),
    ).toHaveAttribute(
      "href",
      "/engagements/eng-1/runs/run-1/strategies/strategy-1/contact-discovery-runs/discovery-1",
    );
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText("4m 0s")).toBeInTheDocument();
    expect(
      screen.getByText(
        /Approve this Strategy to create a Contact Discovery Run/,
      ),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() =>
      expect(fetchSpy).toHaveBeenCalledWith(
        "/api/backend/api/v1/engagements/eng-1/runs/run-1/strategies/strategy-1/contact-discovery-runs?limit=25&offset=25",
        expect.anything(),
      ),
    );
  });

  it("creates a new Run only for an approved Strategy and navigates to persisted details", async () => {
    let finishCreate: ((response: Response) => void) | undefined;
    const created = {
      id: "discovery-2",
      engagement_strategy_id: "strategy-1",
      status: "QUEUED",
      error_message: null,
      created_at: "2026-12-16T01:00:00Z",
      started_at: null,
      completed_at: null,
      updated_at: "2026-12-16T01:00:00Z",
    };
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation((input, init) => {
        if (init?.method === "POST") {
          return new Promise<Response>((resolve) => {
            finishCreate = resolve;
          });
        }
        return Promise.resolve(jsonResponse(history));
      });
    renderSection("APPROVED");

    const create = await screen.findByRole("button", {
      name: "Create another Run",
    });
    fireEvent.click(create);
    fireEvent.click(create);
    await waitFor(() => expect(create).toBeDisabled());
    expect(
      fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(1);
    finishCreate?.(jsonResponse(created, 201));

    await waitFor(() =>
      expect(navigation.push).toHaveBeenCalledWith(
        "/engagements/eng-1/runs/run-1/strategies/strategy-1/contact-discovery-runs/discovery-2",
      ),
    );
    expect(fetchSpy.mock.calls[0]?.[0]).toContain(
      "contact-discovery-runs?limit=25&offset=0",
    );
  });

  it("shows a backend conflict when the Strategy is no longer eligible", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      if (init?.method === "POST") {
        return jsonResponse(
          { detail: "Contact Discovery requires an approved Strategy" },
          409,
        );
      }
      return jsonResponse({ ...history, items: [], total: 0 });
    });
    renderSection("APPROVED");

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Create Contact Discovery Run",
      }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("current state");
    expect(
      screen.getByText("Contact Discovery requires an approved Strategy"),
    ).toBeInTheDocument();
  });

  it("invalidates only this Strategy's history after creation", async () => {
    const created = {
      id: "discovery-3",
      engagement_strategy_id: "strategy-1",
      status: "QUEUED",
      error_message: null,
      created_at: "2026-12-16T01:00:00Z",
      started_at: null,
      completed_at: null,
      updated_at: "2026-12-16T01:00:00Z",
    };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) =>
      init?.method === "POST"
        ? jsonResponse(created, 201)
        : jsonResponse(history),
    );
    const { client } = renderSection("APPROVED");
    const invalidate = vi.spyOn(client, "invalidateQueries");

    fireEvent.click(
      await screen.findByRole("button", { name: "Create another Run" }),
    );

    await waitFor(() =>
      expect(invalidate).toHaveBeenCalledWith(
        expect.objectContaining({
          queryKey: [
            "contact-discovery-runs",
            "eng-1",
            "run-1",
            "strategy-1",
            "history",
          ],
        }),
      ),
    );
    expect(invalidate).not.toHaveBeenCalledWith(
      expect.objectContaining({
        queryKey: ["contact-discovery-runs", "eng-1", "run-1", "strategy-1"],
      }),
    );
  });
});
