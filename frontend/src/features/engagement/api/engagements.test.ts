import { afterEach, describe, expect, it, vi } from "vitest";

import * as api from "@/features/engagement/api/engagements";

afterEach(() => vi.restoreAllMocks());

function jsonResponse(payload: unknown) {
  return new Response(JSON.stringify(payload), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
}

describe("Engagement API", () => {
  it("uses Campaign and Run endpoint contracts and preserves the selected target payload", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => jsonResponse({}));
    await api.listEngagementCampaigns({ explorationId: "exploration/1" });
    await api.getEngagementCampaign("campaign/1");
    await api.createEngagementCampaign({
      name: "Pilot",
      exploration_id: "exploration-1",
    });
    await api.updateEngagementCampaign("campaign/1", { description: null });
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await api.deleteEngagementCampaign("campaign/1");
    await api.listEngagementRuns("campaign/1", { limit: 25, offset: 50 });
    await api.getEngagementRun("campaign/1", "run/1");
    await api.createEngagementRun("campaign/1", {
      targets: [
        { exploration_company_id: "company-1", hypothesis_ids: ["hyp-1"] },
      ],
    });
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await api.deleteEngagementRun("campaign/1", "run/1");

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/backend/api/v1/engagements?exploration_id=exploration%2F1",
      "/api/backend/api/v1/engagements/campaign%2F1",
      "/api/backend/api/v1/engagements",
      "/api/backend/api/v1/engagements/campaign%2F1",
      "/api/backend/api/v1/engagements/campaign%2F1",
      "/api/backend/api/v1/engagements/campaign%2F1/runs?limit=25&offset=50",
      "/api/backend/api/v1/engagements/campaign%2F1/runs/run%2F1",
      "/api/backend/api/v1/engagements/campaign%2F1/runs",
      "/api/backend/api/v1/engagements/campaign%2F1/runs/run%2F1",
    ]);
    expect(fetchMock.mock.calls[7]?.[1]).toEqual(
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          targets: [
            { exploration_company_id: "company-1", hypothesis_ids: ["hyp-1"] },
          ],
        }),
      }),
    );
    expect(fetchMock.mock.calls[8]?.[1]?.method).toBe("DELETE");
  });

  it("preserves nested strategy, discovery, contact, and draft resource identifiers", async () => {
    const timeoutSpy = vi.spyOn(AbortSignal, "timeout");
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () =>
        jsonResponse({ items: [], total: 0, limit: 25, offset: 50 }),
      );
    await api.listEngagementStrategies("e", "r");
    await api.getEngagementStrategy("e", "r", "s");
    await api.approveEngagementStrategy("e", "r", "s");
    await api.discardEngagementStrategy("e", "r", "s");
    await api.deleteEngagementStrategy("e", "r", "s");
    await api.createContactDiscoveryRun("e", "r", "s");
    await api.listContactDiscoveryRuns("e", "r", "s", {
      limit: 25,
      offset: 50,
    });
    await api.getContactDiscoveryRun("e", "r", "s", "d");
    await api.executeContactDiscoveryRun("e", "r", "s", "d");
    await api.listDiscoveredContacts("e", "r", "s", "d");
    await api.generateOutreachDrafts("e", "r", "s", "d", {
      contact_ids: ["c"],
      message_type: "INITIAL",
      channel: "EMAIL",
    });
    await api.listOutreachDrafts("e", "r", "s", "d", { limit: 10, offset: 20 });
    await api.getOutreachDraft("e", "r", "s", "d", "draft");
    await api.updateOutreachDraft("e", "r", "s", "d", "draft", {
      body: "Updated",
    });
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await api.deleteOutreachDraft("e", "r", "s", "d", "draft");

    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls[0]).toBe("/api/backend/api/v1/engagements/e/runs/r/strategies");
    expect(urls[5]).toBe(
      "/api/backend/api/v1/engagements/e/runs/r/strategies/s/contact-discovery-runs",
    );
    expect(urls[6]).toMatch(/contact-discovery-runs\?limit=25&offset=50$/);
    expect(urls[9]).toMatch(/contact-discovery-runs\/d\/contacts$/);
    expect(urls[10]).toMatch(
      /contact-discovery-runs\/d\/outreach-drafts\/generate$/,
    );
    expect(urls[11]).toMatch(/outreach-drafts\?limit=10&offset=20$/);
    expect(urls.slice(12)).toEqual([
      "/api/backend/api/v1/engagements/e/runs/r/strategies/s/contact-discovery-runs/d/outreach-drafts/draft",
      "/api/backend/api/v1/engagements/e/runs/r/strategies/s/contact-discovery-runs/d/outreach-drafts/draft",
      "/api/backend/api/v1/engagements/e/runs/r/strategies/s/contact-discovery-runs/d/outreach-drafts/draft",
    ]);
    expect(fetchMock.mock.calls[10]?.[1]?.method).toBe("POST");
    expect(JSON.parse(String(fetchMock.mock.calls[10]?.[1]?.body))).toEqual({
      contact_ids: ["c"],
      message_type: "INITIAL",
      channel: "EMAIL",
    });
    expect(fetchMock.mock.calls[10]?.[1]?.signal).toBeInstanceOf(AbortSignal);
    expect(fetchMock.mock.calls[10]?.[1]?.signal).toMatchObject({
      aborted: false,
    });
    expect(timeoutSpy).toHaveBeenCalledWith(3_600_000);
    expect(fetchMock.mock.calls[14]?.[1]?.method).toBe("DELETE");
  });

  it("uses the persisted Contact Discovery lifecycle endpoints", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockImplementation(async () => jsonResponse({}));
    await api.createContactDiscoveryRun("e", "r", "s");
    await api.listContactDiscoveryRuns("e", "r", "s", {
      limit: 25,
      offset: 25,
    });
    await api.getContactDiscoveryRun("e", "r", "s", "d");
    await api.executeContactDiscoveryRun("e", "r", "s", "d");
    await api.listDiscoveredContacts("e", "r", "s", "d");

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/backend/api/v1/engagements/e/runs/r/strategies/s/contact-discovery-runs",
      "/api/backend/api/v1/engagements/e/runs/r/strategies/s/contact-discovery-runs?limit=25&offset=25",
      "/api/backend/api/v1/engagements/e/runs/r/strategies/s/contact-discovery-runs/d",
      "/api/backend/api/v1/engagements/e/runs/r/strategies/s/contact-discovery-runs/d/execute",
      "/api/backend/api/v1/engagements/e/runs/r/strategies/s/contact-discovery-runs/d/contacts",
    ]);
    expect(fetchMock.mock.calls[0]?.[1]).toEqual(
      expect.objectContaining({ method: "POST", body: undefined }),
    );
    expect(fetchMock.mock.calls[3]?.[1]?.method).toBe("POST");
  });

  it("returns the full partial-success generation response and propagates HTTP errors", async () => {
    const generation = {
      contact_discovery_run_id: "d",
      requested_count: 2,
      successful_count: 1,
      failed_count: 1,
      drafts: [{ id: "draft-1" }],
      failures: [
        { contact_id: "c2", error_category: "timeout", error: "Timed out" },
      ],
    };
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse(generation))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Conflict" }), {
          status: 409,
          headers: { "content-type": "application/json" },
        }),
      );
    await expect(
      api.generateOutreachDrafts("e", "r", "s", "d", {
        contact_ids: ["c1", "c2"],
        message_type: "FOLLOW_UP",
        channel: "LINKEDIN",
      }),
    ).resolves.toMatchObject({
      successful_count: 1,
      failed_count: 1,
      failures: generation.failures,
    });
    await expect(api.getEngagementCampaign("missing")).rejects.toMatchObject({
      status: 409,
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
