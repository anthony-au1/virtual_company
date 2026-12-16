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

import { NewEngagementRunPage } from "@/features/engagement/components/new-engagement-run-page";

const explorationRun = {
  id: "source-run-1",
  exploration_id: "exp-1",
  research_run_id: "research-run-1",
  status: "COMPLETED",
  created_at: "2026-12-01T10:00:00Z",
  started_at: "2026-12-01T10:00:00Z",
  completed_at: "2026-12-01T10:10:00Z",
  campaign_name: "Source campaign",
  selected_company_count: 1,
};
const company = {
  id: "company-link-1",
  company_id: "company-1",
  name: "Alpine Payments",
  website: "https://alpine.example",
  domain: "alpine.example",
  selectable_hypothesis_count: 1,
};
const hypothesis = {
  id: "hyp-1",
  exploration_company_id: "company-link-1",
  statement: "The company needs payment integration support.",
  created_at: "2026-12-01T10:05:00Z",
  fact_ids: ["fact-1"],
};
const fact = {
  id: "fact-1",
  exploration_company_id: "company-link-1",
  statement: "The company launched a new marketplace.",
  created_at: "2026-12-01T10:04:00Z",
  evidence_ids: ["evidence-1"],
};
const evidence = {
  id: "evidence-1",
  exploration_company_id: "company-link-1",
  exploration_obligation_id: "obligation-1",
  claim: "The marketplace launched in October.",
  supporting_excerpt: "We are pleased to announce the launch this October.",
  source_url: "https://alpine.example/news/launch",
  requested_url: "https://alpine.example/news/launch",
  source_title: "Marketplace launch",
  created_at: "2026-12-01T10:03:00Z",
};

function renderPage() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <NewEngagementRunPage campaignId="eng-1" />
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

function defaultFetch(input: RequestInfo | URL, init?: RequestInit) {
  const url = String(input);
  if (url.endsWith("/api/v1/engagements/eng-1")) {
    return json({
      id: "eng-1",
      name: "Campaign",
      description: null,
      exploration_id: "exp-1",
      exploration: { id: "exp-1", name: "Exploration" },
      run_count: 0,
      created_at: "2026-01-01T00:00:00Z",
      updated_at: "2026-01-01T00:00:00Z",
    });
  }
  if (url.includes("/api/v1/explorations/exp-1/runs?")) {
    return json({ items: [explorationRun], total: 1, limit: 25, offset: 0 });
  }
  if (url.includes("/api/v1/explorations/exp-1/runs/source-run-1/companies?")) {
    return json({ items: [company], total: 1, limit: 25, offset: 0 });
  }
  if (url.endsWith("/companies/company-link-1/hypotheses"))
    return json([hypothesis]);
  if (url.endsWith("/companies/company-link-1/facts")) return json([fact]);
  if (url.endsWith("/companies/company-link-1/evidence"))
    return json([evidence]);
  if (
    url.endsWith("/api/v1/engagements/eng-1/runs") &&
    init?.method === "POST"
  ) {
    expect(JSON.parse(String(init.body))).toEqual({
      targets: [
        { exploration_company_id: "company-link-1", hypothesis_ids: ["hyp-1"] },
      ],
    });
    return json(
      {
        id: "run-1",
        engagement_id: "eng-1",
        max_strategies: 5,
        status: "QUEUED",
        error_message: null,
        created_at: "2026-12-16T10:00:00Z",
        started_at: null,
        completed_at: null,
        updated_at: "2026-12-16T10:00:00Z",
        targets: [{ id: "target-1", exploration_company_id: "company-link-1" }],
      },
      201,
    );
  }
  throw new Error(`Unexpected request ${url}`);
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  push.mockReset();
});

describe("New Engagement Run selection", () => {
  it("loads only dependent selections, presents persisted support, and submits the exact one-target request", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(defaultFetch);
    renderPage();
    const sourceRadio = await screen.findByRole("radio", {
      name: /source-run-1/i,
    });
    fireEvent.click(sourceRadio);
    const companyRadio = await screen.findByRole("radio", {
      name: /Alpine Payments/,
    });
    fireEvent.click(companyRadio);

    expect(
      await screen.findByText("The company needs payment integration support."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("The company launched a new marketplace."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("The marketplace launched in October."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/We are pleased to announce the launch this October\./),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Marketplace launch" }),
    ).toHaveAttribute("href", evidence.source_url);

    fireEvent.click(
      screen.getByRole("checkbox", { name: /Select hypothesis/ }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Generate Strategies" }),
    );
    await waitFor(() =>
      expect(push).toHaveBeenCalledWith("/engagements/eng-1/runs/run-1"),
    );
    expect(
      screen.getByText(
        "Backend Strategy limit defaults are preserved; this request does not override max_strategies.",
      ),
    ).toBeInTheDocument();
  });

  it("clears dependent company and Hypothesis state when the source Run changes", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/engagements/eng-1"))
        return defaultFetch(input, init);
      if (url.includes("/api/v1/explorations/exp-1/runs?")) {
        return json({
          items: [explorationRun, { ...explorationRun, id: "source-run-2" }],
          total: 2,
          limit: 25,
          offset: 0,
        });
      }
      if (url.includes("/runs/source-run-1/companies?"))
        return json({ items: [company], total: 1, limit: 25, offset: 0 });
      if (url.includes("/runs/source-run-2/companies?"))
        return json({
          items: [{ ...company, id: "company-link-2", name: "Second company" }],
          total: 1,
          limit: 25,
          offset: 0,
        });
      if (url.endsWith("/companies/company-link-1/hypotheses"))
        return json([hypothesis]);
      if (url.endsWith("/companies/company-link-1/facts")) return json([fact]);
      if (url.endsWith("/companies/company-link-1/evidence"))
        return json([evidence]);
      if (url.endsWith("/companies/company-link-2/hypotheses"))
        return json([
          {
            ...hypothesis,
            id: "hyp-2",
            exploration_company_id: "company-link-2",
          },
        ]);
      if (url.endsWith("/companies/company-link-2/facts")) return json([]);
      if (url.endsWith("/companies/company-link-2/evidence")) return json([]);
      throw new Error(`Unexpected request ${url}`);
    });
    renderPage();
    fireEvent.click(
      await screen.findByRole("radio", { name: /source-run-1/i }),
    );
    fireEvent.click(
      await screen.findByRole("radio", { name: /Alpine Payments/ }),
    );
    const oldHypothesis = await screen.findByRole("checkbox", {
      name: /payment integration support/,
    });
    fireEvent.click(oldHypothesis);
    fireEvent.click(screen.getByRole("radio", { name: /source-run-2/i }));
    fireEvent.click(
      await screen.findByRole("radio", { name: /Second company/ }),
    );
    const nextHypothesis = await screen.findByRole("checkbox", {
      name: /payment integration support/,
    });
    expect(nextHypothesis).not.toBeChecked();
    expect(
      screen.queryByText("The company launched a new marketplace."),
    ).not.toBeInTheDocument();
  });
});
