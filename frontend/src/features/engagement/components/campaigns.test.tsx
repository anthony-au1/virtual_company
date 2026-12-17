import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

import { EngagementCampaignFormPage } from "@/features/engagement/components/campaign-form-page";
import { EngagementCampaignsPage } from "@/features/engagement/components/campaigns-page";

const campaign = {
  id: "eng-1",
  name: "Growth outreach",
  description: "Find expansion partners",
  exploration_id: "exp-1",
  exploration: { id: "exp-1", name: "SaaS expansion" },
  run_count: 0,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-02T10:00:00Z",
};

function renderWithQuery(ui: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>{ui}</QueryClientProvider>,
  );
}

function json(body: unknown, status = 200) {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { "content-type": "application/json" },
    }),
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  push.mockReset();
});

describe("Engagement Campaign pages", () => {
  it("uses server pages and links historical Campaign and Exploration records", async () => {
    const calls: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      calls.push(url);
      if (url.endsWith("/api/v1/workflows/availability")) {
        return json({ research: true, exploration: true, engagement: true });
      }
      const offset = new URL(url, "http://localhost").searchParams.get(
        "offset",
      );
      return json({
        items: offset === "25" ? [] : [campaign],
        total: 26,
        limit: 25,
        offset: Number(offset ?? 0),
      });
    });
    renderWithQuery(<EngagementCampaignsPage />);

    expect(
      await screen.findByRole("link", { name: "Growth outreach" }),
    ).toHaveAttribute("href", "/engagements/eng-1");
    expect(screen.getByRole("heading", { name: "Engagement Campaigns" })).toBeInTheDocument();
    expect(screen.getByText("Develop engagement strategies, discover relevant contacts, and prepare personalized outreach.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Create Campaign" })).toHaveAttribute("href", "/engagements/new");
    expect(
      screen.getByRole("link", { name: "SaaS expansion" }),
    ).toHaveAttribute("href", "/explorations/exp-1");
    expect(screen.getByText("Find expansion partners")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByText(
      "No Campaigns on this page. Use Previous to view earlier Campaigns.",
    );
    expect(calls.at(-1)).toContain("offset=25");
    expect(screen.getByText("Showing 26–26 of 26")).toBeInTheDocument();
  });

  it("keeps Campaign history available while current source eligibility is false", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/workflows/availability")) {
        return json({ research: true, exploration: true, engagement: false });
      }
      return json({ items: [campaign], total: 1, limit: 25, offset: 0 });
    });
    renderWithQuery(<EngagementCampaignsPage />);
    expect(
      await screen.findByRole("link", { name: "Growth outreach" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Create Campaign" }),
    ).toBeDisabled();
    expect(
      screen.getByText(
        "Complete an Exploration Run with at least one company containing business hypotheses to create an Engagement Campaign.",
      ),
    ).toBeInTheDocument();
  });

  it("shows the shared empty state without a duplicate creation action", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/workflows/availability")) {
        return json({ research: true, exploration: true, engagement: true });
      }
      return json({ items: [], total: 0, limit: 25, offset: 0 });
    });
    renderWithQuery(<EngagementCampaignsPage />);
    expect(await screen.findByText("No Engagement Campaigns yet")).toBeInTheDocument();
    expect(screen.getByText("Your Engagement Campaigns will appear here.")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Create Campaign" })).toHaveLength(1);
  });

  it("creates from a paginated eligible Exploration and preserves the canonical payload", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      calls.push({ url, init });
      if (url.includes("/api/v1/explorations?")) {
        return json({
          items: [
            {
              id: "exp-1",
              name: "SaaS expansion",
              business_context: "Expansion",
              max_obligations: 5,
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-01T00:00:00Z",
            },
          ],
          total: 1,
          limit: 25,
          offset: 0,
        });
      }
      if (url.endsWith("/api/v1/engagements") && init?.method === "POST") {
        expect(JSON.parse(String(init.body))).toEqual({
          name: "Growth outreach",
          description: "Find expansion partners",
          exploration_id: "exp-1",
        });
        return json(campaign, 201);
      }
      throw new Error(`Unexpected request ${url}`);
    });
    renderWithQuery(<EngagementCampaignFormPage />);

    fireEvent.change(await screen.findByLabelText("Campaign name"), {
      target: { value: "Growth outreach" },
    });
    fireEvent.change(screen.getByLabelText(/Description/), {
      target: { value: "Find expansion partners" },
    });
    fireEvent.click(screen.getByRole("radio", { name: /SaaS expansion/ }));
    fireEvent.click(screen.getByRole("button", { name: "Create Campaign" }));

    await waitFor(() =>
      expect(push).toHaveBeenCalledWith("/engagements/eng-1"),
    );
    expect(calls[0].url).toContain("eligible_for_engagement=true");
    expect(calls[0].url).toContain("limit=25");
  });

  it("distinguishes a server validation error and retains the form values", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.includes("/api/v1/explorations?")) {
        return json({
          items: [
            {
              id: "exp-1",
              name: "SaaS expansion",
              business_context: "Context",
              max_obligations: 3,
              created_at: "2026-01-01T00:00:00Z",
              updated_at: "2026-01-01T00:00:00Z",
            },
          ],
          total: 1,
          limit: 25,
          offset: 0,
        });
      }
      if (init?.method === "POST")
        return json(
          { detail: "Exploration Campaign is not eligible for Engagement" },
          422,
        );
      throw new Error(`Unexpected request ${url}`);
    });
    renderWithQuery(<EngagementCampaignFormPage />);
    const nameInput = await screen.findByLabelText("Campaign name");
    fireEvent.change(nameInput, { target: { value: "Keep this value" } });
    fireEvent.click(screen.getByRole("radio", { name: /SaaS expansion/ }));
    fireEvent.click(screen.getByRole("button", { name: "Create Campaign" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Exploration Campaign is not eligible",
    );
    expect(nameInput).toHaveValue("Keep this value");
    expect(push).not.toHaveBeenCalled();
  });
});
