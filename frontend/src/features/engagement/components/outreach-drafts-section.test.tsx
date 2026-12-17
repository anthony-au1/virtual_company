import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OutreachDraftsSection } from "@/features/engagement/components/outreach-drafts-section";

const contacts = [
  { id: "contact-1", full_name: "Ada Example" },
  { id: "contact-2", full_name: "Grace Example" },
];
const emptyHistory = { items: [], total: 0, limit: 25, offset: 0 };

function response(payload: unknown) {
  return new Response(JSON.stringify(payload), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
}

function renderSection() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const onSelectionChange = vi.fn();
  const view = render(
    <QueryClientProvider client={client}>
      <OutreachDraftsSection
        campaignId="campaign-1"
        runId="run-1"
        strategyId="strategy-1"
        discoveryRunId="discovery-1"
        contacts={contacts as never}
        selectedContacts={contacts}
        eligible
        onSelectionChange={onSelectionChange}
      />
    </QueryClientProvider>,
  );
  return { client, onSelectionChange, ...view };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Outreach Draft generation and history", () => {
  it("submits the selected payload, shows partial results, refreshes history, and lets users select failed contacts", async () => {
    const generated = {
      contact_discovery_run_id: "discovery-1",
      requested_count: 2,
      successful_count: 1,
      failed_count: 1,
      drafts: [
        {
          id: "draft-1",
          contact_id: "contact-1",
          contact_discovery_run_id: "discovery-1",
          message_type: "INITIAL",
          channel: "EMAIL",
          subject: "Hello",
          body: "Message",
          reason: null,
          created_at: "2026-12-16T01:00:00Z",
          updated_at: "2026-12-16T01:00:00Z",
        },
      ],
      failures: [
        {
          contact_id: "contact-2",
          error_category: "timeout",
          error: "Provider timed out",
        },
      ],
    };
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (input, init) => {
        const url = String(input);
        if (init?.method === "POST") return response(generated);
        if (url.includes("limit=25&offset=25"))
          return response({ ...emptyHistory, total: 30, offset: 25 });
        return response({ ...emptyHistory, total: 30 });
      });
    const { client, onSelectionChange } = renderSection();
    const invalidate = vi.spyOn(client, "invalidateQueries");

    fireEvent.change(screen.getByLabelText("Channel"), {
      target: { value: "LINKEDIN" },
    });
    fireEvent.change(screen.getByLabelText("Message type"), {
      target: { value: "FOLLOW_UP" },
    });
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate Outreach (2)" }),
    );

    expect(
      await screen.findByText("Requested 2; generated 1; failed 1."),
    ).toBeInTheDocument();
    expect(screen.getByText(/Provider timed out/)).toBeInTheDocument();
    const post = fetchSpy.mock.calls.find(
      ([, init]) => init?.method === "POST",
    );
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({
      contact_ids: ["contact-1", "contact-2"],
      channel: "LINKEDIN",
      message_type: "FOLLOW_UP",
    });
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
    fireEvent.click(
      screen.getByRole("button", {
        name: "Select failed contacts for another generation",
      }),
    );
    expect(onSelectionChange).toHaveBeenCalledWith(["contact-2"]);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() =>
      expect(fetchSpy).toHaveBeenCalledWith(
        expect.stringContaining("outreach-drafts?limit=25&offset=25"),
        expect.anything(),
      ),
    );
  });

  it("keeps history available when generation is ineligible", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(response(emptyHistory));
    render(
      <QueryClientProvider
        client={
          new QueryClient({ defaultOptions: { queries: { retry: false } } })
        }
      >
        <OutreachDraftsSection
          campaignId="campaign-1"
          runId="run-1"
          strategyId="strategy-1"
          discoveryRunId="discovery-1"
          contacts={contacts as never}
          selectedContacts={[]}
          eligible={false}
          onSelectionChange={vi.fn()}
        />
      </QueryClientProvider>,
    );
    expect(
      await screen.findByText(/No Outreach Drafts have been saved/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Existing Draft history remains available/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Generate Outreach/ }),
    ).not.toBeInTheDocument();
  });

  it("does not automatically retry an ambiguous network failure and refreshes persisted history", async () => {
    let rejectRequest: ((reason: Error) => void) | undefined;
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation((_input, init) => {
        if (init?.method === "POST") {
          return new Promise<Response>((_resolve, reject) => {
            rejectRequest = reject;
          });
        }
        return Promise.resolve(response(emptyHistory));
      });
    const { client, onSelectionChange } = renderSection();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    const button = await screen.findByRole("button", {
      name: "Generate Outreach (2)",
    });
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(() => expect(button).toBeDisabled());
    expect(
      fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(1);

    rejectRequest?.(new TypeError("Request timed out"));
    expect(
      await screen.findByText(
        /Inspect the history before starting another generation/,
      ),
    ).toBeInTheDocument();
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
    expect(onSelectionChange).not.toHaveBeenCalled();
  });

  it("shows configured batch validation and preserves the contact selection", async () => {
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (_input, init) => {
        if (init?.method === "POST")
          return new Response(
            JSON.stringify({
              detail: "Contact selection exceeds the configured batch limit",
            }),
            { status: 422, headers: { "content-type": "application/json" } },
          );
        return response(emptyHistory);
      });
    const { client, onSelectionChange } = renderSection();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    fireEvent.click(
      await screen.findByRole("button", { name: "Generate Outreach (2)" }),
    );

    expect(
      await screen.findByText(/Generation was rejected/),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Contact selection exceeds the configured batch limit"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Generate Outreach (2)" }),
    ).toBeEnabled();
    expect(onSelectionChange).not.toHaveBeenCalled();
    expect(invalidate).not.toHaveBeenCalled();
    expect(
      fetchSpy.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(1);
  });
});
