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

import { OutreachDraftDetailsPage } from "@/features/engagement/components/outreach-draft-details-page";

const navigation = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => navigation }));

const draft = {
  id: "draft-1",
  contact_id: "contact-1",
  contact_discovery_run_id: "discovery-1",
  message_type: "INITIAL",
  channel: "EMAIL",
  subject: "Hello Ada",
  body: "Persisted message",
  reason: "A reason for this message",
  created_at: "2026-12-16T01:00:00Z",
  updated_at: "2026-12-16T01:00:00Z",
};
const contact = {
  id: "contact-1",
  full_name: "Ada Example",
  discovery_run_id: "discovery-1",
  job_title: null,
  company_name: null,
  email: null,
  linkedin_url: null,
  source_urls: [],
  discovery_reason: null,
  verification_status: "VERIFIED",
  created_at: draft.created_at,
  updated_at: draft.updated_at,
};
const run = {
  id: "run-1",
  engagement_id: "campaign-1",
  engagement_name: "Campaign",
  max_strategies: 5,
  status: "COMPLETED",
  error_message: null,
  created_at: draft.created_at,
  started_at: null,
  completed_at: null,
  updated_at: draft.updated_at,
  exploration_id: "exploration-1",
  exploration_name: "Exploration",
  source_exploration_run_id: "source-1",
  source_exploration_run_status: "COMPLETED",
  source_exploration_run_started_at: draft.created_at,
  source_exploration_run_completed_at: null,
  selected_hypothesis_count: 1,
  generated_strategy_count: 1,
  targets: [],
};
const strategy = {
  id: "strategy-1",
  engagement_target_id: "target-1",
  status: "APPROVED",
  name: "Strategy",
  value_proposition: "Value",
  outreach_angle: "Angle",
  target_roles: [],
  reasoning: null,
  hypotheses: [],
  created_at: draft.created_at,
  updated_at: draft.updated_at,
};
function response(payload: unknown, status = 200) {
  return new Response(status === 204 ? null : JSON.stringify(payload), {
    status,
    headers: { "content-type": "application/json" },
  });
}
function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <OutreachDraftDetailsPage
          campaignId="campaign-1"
          runId="run-1"
          strategyId="strategy-1"
          discoveryRunId="discovery-1"
          draftId="draft-1"
        />
      </QueryClientProvider>,
    ),
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  Reflect.deleteProperty(navigator, "clipboard");
  navigation.push.mockReset();
});

describe("Persisted Outreach Draft details", () => {
  it("saves editable content, copies only message content, and confirms deletion", async () => {
    let current = draft;
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        if (init?.method === "PATCH") {
          const payload = JSON.parse(String(init.body));
          current = {
            ...current,
            ...payload,
            updated_at: "2026-12-16T02:00:00Z",
          };
          return response(current);
        }
        if (init?.method === "DELETE") return response(undefined, 204);
        if (url.endsWith("/contacts")) return response([contact]);
        if (url.endsWith("/outreach-drafts?limit=25&offset=0"))
          return response({ items: [current], total: 1, limit: 25, offset: 0 });
        if (url.endsWith("/outreach-drafts/draft-1")) return response(current);
        if (url.endsWith("/strategies/strategy-1")) return response(strategy);
        return response(run);
      });
    const { client } = renderPage();
    const invalidate = vi.spyOn(client, "invalidateQueries");

    expect(await screen.findByText("Ada Example")).toBeInTheDocument();
    expect(screen.getByText("A reason for this message")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Subject"), {
      target: { value: "Updated subject" },
    });
    fireEvent.change(screen.getByLabelText("Message body"), {
      target: { value: "Updated body" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
    await waitFor(() =>
      expect(
        fetchSpy.mock.calls.some(([, init]) => init?.method === "PATCH"),
      ).toBe(true),
    );
    expect(
      JSON.parse(
        String(
          fetchSpy.mock.calls.find(([, init]) => init?.method === "PATCH")?.[1]
            ?.body,
        ),
      ),
    ).toEqual({ subject: "Updated subject", body: "Updated body" });
    await waitFor(() =>
      expect(invalidate).toHaveBeenCalledWith(
        expect.objectContaining({
          queryKey: [
            "outreach-drafts",
            "campaign-1",
            "run-1",
            "strategy-1",
            "discovery-1",
          ],
        }),
      ),
    );

    fireEvent.click(screen.getByRole("button", { name: "Copy Subject" }));
    await waitFor(() =>
      expect(writeText).toHaveBeenCalledWith("Updated subject"),
    );
    fireEvent.click(screen.getByRole("button", { name: "Copy Message Body" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("Updated body"));
    expect(screen.getByText("Message body copied.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Delete Draft" }));
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Delete Draft" }),
    );
    await waitFor(() =>
      expect(navigation.push).toHaveBeenCalledWith(
        "/engagements/campaign-1/runs/run-1/strategies/strategy-1/contact-discovery-runs/discovery-1",
      ),
    );
    expect(
      fetchSpy.mock.calls.some(([, init]) => init?.method === "DELETE"),
    ).toBe(true);
  });

  it("enforces LinkedIn subject omission and keeps failed edits in the form", async () => {
    const linkedInDraft = { ...draft, channel: "LINKEDIN", subject: null };
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        if (init?.method === "PATCH")
          return response({ detail: "Body is invalid" }, 422);
        if (url.endsWith("/contacts")) return response([contact]);
        if (url.includes("/outreach-drafts?"))
          return response({ items: [], total: 0, limit: 25, offset: 0 });
        if (url.endsWith("/outreach-drafts/draft-1"))
          return response(linkedInDraft);
        if (url.endsWith("/strategies/strategy-1")) return response(strategy);
        return response(run);
      });
    renderPage();

    expect(
      await screen.findByText("Not used for LinkedIn Drafts."),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Subject")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Message body"), {
      target: { value: "Unsaved changes" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Changes" }));
    expect(await screen.findByText("Body is invalid")).toBeInTheDocument();
    expect(screen.getByLabelText("Message body")).toHaveValue(
      "Unsaved changes",
    );
    expect(
      JSON.parse(
        String(
          fetchSpy.mock.calls.find(([, init]) => init?.method === "PATCH")?.[1]
            ?.body,
        ),
      ),
    ).toEqual({ subject: null, body: "Unsaved changes" });
  });

  it("reports clipboard and deletion failures without navigating away", async () => {
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: {
        writeText: vi.fn().mockRejectedValue(new Error("permission denied")),
      },
    });
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (init?.method === "DELETE")
        return response({ detail: "Draft cannot be deleted" }, 409);
      if (url.endsWith("/contacts")) return response([contact]);
      if (url.includes("/outreach-drafts?"))
        return response({ items: [], total: 0, limit: 25, offset: 0 });
      if (url.endsWith("/outreach-drafts/draft-1")) return response(draft);
      if (url.endsWith("/strategies/strategy-1")) return response(strategy);
      return response(run);
    });
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "Copy Subject" }),
    );
    expect(
      await screen.findByText(/Could not copy subject/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Delete Draft" }));
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Delete Draft" }),
    );
    expect(
      await screen.findByText("Draft cannot be deleted"),
    ).toBeInTheDocument();
    expect(navigation.push).not.toHaveBeenCalled();
  });
});
