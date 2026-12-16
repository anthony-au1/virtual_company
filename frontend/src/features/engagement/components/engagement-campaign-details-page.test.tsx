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

const { push } = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

import { EngagementCampaignDetailsPage } from "@/features/engagement/components/engagement-campaign-details-page";

const campaign = {
  id: "eng-1",
  name: "Campaign",
  description: "Before edit",
  exploration_id: "exp-1",
  exploration: { id: "exp-1", name: "Exploration" },
  run_count: 0,
  created_at: "2026-12-01T10:00:00Z",
  updated_at: "2026-12-02T10:00:00Z",
};

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <EngagementCampaignDetailsPage campaignId="eng-1" />
    </QueryClientProvider>,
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

describe("Engagement Campaign details", () => {
  it("updates name and description while keeping the source Exploration read-only", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      calls.push({ url, init });
      if (
        url.endsWith("/api/v1/engagements/eng-1") &&
        init?.method === "PATCH"
      ) {
        expect(JSON.parse(String(init.body))).toEqual({
          name: "Updated Campaign",
          description: "Updated description",
        });
        return json({
          ...campaign,
          name: "Updated Campaign",
          description: "Updated description",
        });
      }
      if (url.endsWith("/api/v1/engagements/eng-1")) return json(campaign);
      if (url.includes("/api/v1/engagements/eng-1/runs?"))
        return json({ items: [], total: 0, limit: 25, offset: 0 });
      throw new Error(`Unexpected request ${url}`);
    });
    renderPage();
    await screen.findByRole("heading", { name: "Campaign" });
    expect(screen.getByRole("link", { name: "Exploration" })).toHaveAttribute(
      "href",
      "/explorations/exp-1",
    );
    fireEvent.click(screen.getByRole("button", { name: "Edit Campaign" }));
    fireEvent.change(screen.getByLabelText("Campaign name"), {
      target: { value: "Updated Campaign" },
    });
    fireEvent.change(screen.getByLabelText("Description"), {
      target: { value: "Updated description" },
    });
    expect(
      screen.getByText("The associated Exploration Campaign is read-only."),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() =>
      expect(
        screen.getByRole("heading", { name: "Updated Campaign" }),
      ).toBeInTheDocument(),
    );
    expect(calls.some((call) => call.init?.method === "PATCH")).toBe(true);
  });

  it("confirms guarded deletion and shows server conflicts without duplicate requests", async () => {
    let deleteCalls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (
        url.endsWith("/api/v1/engagements/eng-1") &&
        init?.method === "DELETE"
      ) {
        deleteCalls += 1;
        return json(
          { detail: "Engagement Campaign cannot be deleted while Runs exist" },
          409,
        );
      }
      if (url.endsWith("/api/v1/engagements/eng-1")) return json(campaign);
      if (url.includes("/api/v1/engagements/eng-1/runs?"))
        return json({ items: [], total: 0, limit: 25, offset: 0 });
      throw new Error(`Unexpected request ${url}`);
    });
    renderPage();
    await screen.findByRole("heading", { name: "Campaign" });
    fireEvent.click(screen.getByRole("button", { name: "Delete Campaign" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent(
      "Campaigns containing Engagement Runs cannot be deleted",
    );
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Delete Campaign",
      }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "cannot be deleted while Runs exist",
    );
    expect(deleteCalls).toBe(1);
    expect(push).not.toHaveBeenCalled();
  });
});
