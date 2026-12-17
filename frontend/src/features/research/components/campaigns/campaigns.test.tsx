import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CampaignDetailsPage } from "@/features/research/components/campaigns/campaign-details-page";
import { CampaignFormPage } from "@/features/research/components/campaigns/campaign-form-page";
import { CampaignsPage } from "@/features/research/components/campaigns/campaigns-page";
import type { Campaign } from "@/features/research/api/campaigns";
import { ApiError } from "@/lib/api/client";
import { campaignsQueryKey } from "@/features/research/query-keys";
import { formatDate } from "@/lib/format-date";
import type { ResearchRunListItem } from "@/features/research/api/research";

const { mockPush } = vi.hoisted(() => ({ mockPush: vi.fn() }));

vi.mock("next/navigation", () => ({
  usePathname: () => "/research",
  useRouter: () => ({ push: mockPush }),
}));

vi.mock("@/features/research/api/campaigns", () => ({
  listCampaigns: vi.fn(),
  getCampaign: vi.fn(),
  createCampaign: vi.fn(),
  deleteCampaign: vi.fn(),
}));

vi.mock("@/features/research/api/research", async (importOriginal) => {
  const actual =
    await importOriginal<typeof import("@/features/research/api/research")>();
  return { ...actual, listResearchRuns: vi.fn(), startResearch: vi.fn() };
});

import {
  createCampaign,
  deleteCampaign,
  getCampaign,
  listCampaigns,
} from "@/features/research/api/campaigns";
import {
  listResearchRuns,
  startResearch,
} from "@/features/research/api/research";

const mockListCampaigns = vi.mocked(listCampaigns);
const mockGetCampaign = vi.mocked(getCampaign);
const mockCreateCampaign = vi.mocked(createCampaign);
const mockDeleteCampaign = vi.mocked(deleteCampaign);
const mockListRuns = vi.mocked(listResearchRuns);
const mockStartResearch = vi.mocked(startResearch);

function renderWithQuery(ui: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return {
    client,
    ...render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>),
  };
}

function campaign(
  id: string,
  name: string,
  overrides: Partial<Campaign> = {},
): Campaign {
  return {
    id,
    name,
    description: "Find Australian fintech companies.",
    target_market: "Australia",
    industry: "Fin tech",
    keywords: ["Java", "cloud migration", "process automation", "omnichannel"],
    company_size: {
      min: 500,
      max: 5000,
    },
    target_count: 5,
    max_companies_to_research: 10,
    created_at: "2026-10-05T00:00:00Z",
    updated_at: "2026-10-05T00:00:00Z",
    sealed_at: null,
    ...overrides,
  };
}

function run(
  runId: string,
  campaignId: string,
  status: string = "COMPLETED",
  overrides: Partial<ResearchRunListItem> = {},
): ResearchRunListItem {
  return {
    run_id: runId,
    status,
    created_at: "2026-10-05T01:00:00Z",
    started_at: "2026-10-05T01:00:00Z",
    completed_at: "2026-10-05T01:10:00Z",
    ...overrides,
    campaign: {
      id: campaignId,
      name: "Fintech",
      target_count: 5,
      max_companies_to_research: 10,
      ...overrides.campaign,
    },
    summary: {
      researched: 2,
      qualified: 1,
      not_qualified: 1,
      insufficient_evidence: 0,
      ...overrides.summary,
    },
  };
}

beforeEach(() => {
  vi.resetAllMocks();
  mockListRuns.mockResolvedValue([]);
});
afterEach(() => cleanup());

describe("CampaignsPage", () => {
  it("renders multiple campaigns and opens their explicit campaign IDs", async () => {
    mockListCampaigns.mockResolvedValue([
      campaign("campaign-a", "Australian Fintech"),
      campaign("campaign-b", "AI Companies"),
    ]);
    renderWithQuery(<CampaignsPage />);

    expect(await screen.findByText("Australian Fintech")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Open Australian Fintech" }),
    ).toHaveAttribute("href", "/research/campaigns/campaign-a");
    expect(
      screen.getByRole("link", { name: "Open AI Companies" }),
    ).toHaveAttribute("href", "/research/campaigns/campaign-b");
    expect(
      screen.getByRole("link", { name: "Create Campaign" }),
    ).toHaveAttribute("href", "/research/campaigns/new");
    expect(screen.getByRole("heading", { name: "Research Campaigns" })).toBeInTheDocument();
    expect(screen.getByText("Discover and qualify companies in your target market.")).toBeInTheDocument();
    expect(
      screen.getByRole("navigation", { name: "Research sections" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Campaigns" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("link", { name: "All Runs" })).toHaveAttribute(
      "href",
      "/research/runs",
    );
    expect(
      screen.getByRole("button", { name: "Delete Campaign campaign-a" }),
    ).toHaveClass("text-destructive");
  });

  it("shows Campaign configuration and separate latest Run activity", async () => {
    mockListCampaigns.mockResolvedValue([
      campaign("campaign-a", "Australian Fintech"),
    ]);
    mockListRuns.mockResolvedValue([
      run("run-old", "campaign-a", "COMPLETED", {
        started_at: "2026-10-05T01:00:00Z",
        created_at: "2026-10-05T01:00:00Z",
      }),
      run("run-new", "campaign-a", "FAILED", {
        started_at: "2026-10-06T01:00:00Z",
        created_at: "2026-10-06T01:00:00Z",
        summary: {
          researched: 4,
          qualified: 2,
          not_qualified: 1,
          insufficient_evidence: 1,
        },
      }),
    ]);

    renderWithQuery(<CampaignsPage />);
    const row = await screen.findByRole("row", { name: /Australian Fintech/ });

    expect(
      within(row).getByText("Find Australian fintech companies."),
    ).toBeInTheDocument();
    expect(within(row).getByText("Australia")).toBeInTheDocument();
    expect(within(row).getByText("Fin tech")).toBeInTheDocument();
    expect(within(row).getByText("5 qualified target")).toBeInTheDocument();
    expect(within(row).getByText("Up to 10 researched")).toBeInTheDocument();
    expect(within(row).queryByText("DRAFT")).not.toBeInTheDocument();
    expect(within(row).getByText("FAILED")).toBeInTheDocument();
    expect(within(row).getByText("2 runs")).toBeInTheDocument();
    expect(
      within(row).getByText(formatDate("2026-10-06T01:00:00Z")),
    ).toBeInTheDocument();
    expect(within(row).queryByText("campaign-a")).not.toBeInTheDocument();
    expect(
      within(row).getByRole("button", { name: "Delete Campaign campaign-a" }),
    ).toBeDisabled();
  });

  it("keeps Campaigns visible and does not claim there are no Runs while activity loads", async () => {
    mockListCampaigns.mockResolvedValue([
      campaign("campaign-a", "Australian Fintech"),
    ]);
    mockListRuns.mockReturnValue(new Promise(() => undefined));

    renderWithQuery(<CampaignsPage />);

    const row = await screen.findByRole("row", { name: /Australian Fintech/ });
    expect(row).toHaveTextContent("Loading activity…");
    expect(row).not.toHaveTextContent("No runs yet");
    expect(
      screen.getByRole("heading", { name: "Research Campaigns" }),
    ).toBeInTheDocument();
  });

  it("keeps Campaigns usable and offers retry when Run summaries fail", async () => {
    mockListCampaigns.mockResolvedValue([
      campaign("campaign-a", "Australian Fintech"),
    ]);
    mockListRuns.mockRejectedValue(new Error("Run service unavailable"));

    renderWithQuery(<CampaignsPage />);

    expect(await screen.findByText("Australian Fintech")).toBeInTheDocument();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Campaigns are still available",
    );
    expect(screen.getByText("Activity unavailable")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Retry activity" }),
    ).toBeInTheDocument();
  });

  it("requires confirmation and cancellation sends no delete request", async () => {
    mockListCampaigns.mockResolvedValue([campaign("campaign-a", "Fintech")]);
    renderWithQuery(<CampaignsPage />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Delete Campaign campaign-a",
      }),
    );
    expect(screen.getByRole("alertdialog")).toHaveTextContent(
      "Delete Campaign?",
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(mockDeleteCampaign).not.toHaveBeenCalled();
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("deletes the selected campaign and refreshes the list after success", async () => {
    mockListCampaigns
      .mockResolvedValueOnce([campaign("campaign-a", "Fintech")])
      .mockResolvedValueOnce([]);
    mockDeleteCampaign.mockResolvedValue(undefined);
    const { client } = renderWithQuery(<CampaignsPage />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Delete Campaign campaign-a",
      }),
    );
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Delete Campaign",
      }),
    );

    await waitFor(() =>
      expect(mockDeleteCampaign).toHaveBeenCalledWith("campaign-a"),
    );
    await waitFor(() =>
      expect(client.getQueryData(campaignsQueryKey)).toEqual([]),
    );
    expect(await screen.findByText("No Research Campaigns yet")).toBeInTheDocument();
    expect(screen.getByText("Create your first Campaign to start researching companies.")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Create Campaign" })).toHaveLength(1);
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("disables confirmation while deletion is pending", async () => {
    mockListCampaigns.mockResolvedValue([campaign("campaign-a", "Fintech")]);
    let finishDelete!: () => void;
    mockDeleteCampaign.mockReturnValue(
      new Promise((resolve) => {
        finishDelete = () => resolve(undefined);
      }),
    );
    renderWithQuery(<CampaignsPage />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Delete Campaign campaign-a",
      }),
    );
    const confirmButton = within(screen.getByRole("alertdialog")).getByRole(
      "button",
      { name: "Delete Campaign" },
    );
    fireEvent.click(confirmButton);
    await waitFor(() => expect(confirmButton).toBeDisabled());
    fireEvent.click(confirmButton);
    expect(mockDeleteCampaign).toHaveBeenCalledTimes(1);
    finishDelete();
  });

  it("preserves the campaign and shows the lifecycle message on conflict", async () => {
    mockListCampaigns.mockResolvedValue([campaign("campaign-a", "Fintech")]);
    mockDeleteCampaign.mockRejectedValue(
      new ApiError("Conflict", 409, { detail: "internal detail" }),
    );
    renderWithQuery(<CampaignsPage />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Delete Campaign campaign-a",
      }),
    );
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Delete Campaign",
      }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This Campaign cannot be deleted because it has already been used for research.",
    );
    expect(screen.getByText("Fintech")).toBeInTheDocument();
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("keeps the Campaign row and shows a safe message on server failure", async () => {
    mockListCampaigns.mockResolvedValue([campaign("campaign-a", "Fintech")]);
    mockDeleteCampaign.mockRejectedValue(
      new ApiError("Provider detail", 503, { detail: "internal" }),
    );
    renderWithQuery(<CampaignsPage />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Delete Campaign campaign-a",
      }),
    );
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Delete Campaign",
      }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Campaign could not be deleted. Please try again.",
    );
    expect(screen.getByText("Fintech")).toBeInTheDocument();
  });

  it("shows loading, empty, and error states", async () => {
    let resolveCampaigns!: (items: Campaign[]) => void;
    mockListCampaigns.mockReturnValue(
      new Promise((resolve) => {
        resolveCampaigns = resolve;
      }),
    );
    const view = renderWithQuery(<CampaignsPage />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading campaigns");
    resolveCampaigns([]);
    expect(await screen.findByText("No Research Campaigns yet")).toBeInTheDocument();
    view.unmount();

    mockListCampaigns.mockRejectedValueOnce(
      new Error("Campaign service unavailable"),
    );
    renderWithQuery(<CampaignsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Campaign service unavailable",
    );
  });
});

describe("CampaignFormPage", () => {
  it("explains how industry, keywords, and all criteria affect qualification", () => {
    renderWithQuery(<CampaignFormPage />);

    expect(
      screen.getByText(/All configured criteria are required/),
    ).toHaveTextContent(
      "A company is Qualified only when every criterion matches. Missing evidence is inconclusive.",
    );
    expect(
      screen.getByText(/Describe the business category or market segment/),
    ).toHaveTextContent(
      "Qualification checks evidence of the company's actual products, services, and business activities.",
    );
    expect(
      screen.getByText(/Each keyword is evaluated separately/),
    ).toHaveTextContent(
      "A company must have supporting evidence for every configured keyword to qualify.",
    );
  });

  it("validates campaign fields and accepts keywords from one list", async () => {
    mockCreateCampaign.mockResolvedValue(campaign("created", "Campaign"));
    renderWithQuery(<CampaignFormPage />);

    fireEvent.change(document.getElementById("target-count")!, {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Campaign" }));
    expect(
      await screen.findByText("Enter a campaign name."),
    ).toBeInTheDocument();

    fireEvent.change(document.getElementById("target-count")!, {
      target: { value: "5" },
    });

    fireEvent.change(screen.getByRole("textbox", { name: /Campaign name/ }), {
      target: { value: "Fintech" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Add keywords" }), {
      target: { value: "Java" },
    });
    fireEvent.keyDown(screen.getByRole("textbox", { name: "Add keywords" }), {
      key: "Enter",
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Add keywords" }), {
      target: { value: " java " },
    });
    fireEvent.keyDown(screen.getByRole("textbox", { name: "Add keywords" }), {
      key: "Enter",
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Campaign" }));

    await waitFor(() => expect(mockCreateCampaign).toHaveBeenCalled());
  });

  it("submits backend-shaped criteria and navigates using the returned campaign ID", async () => {
    mockCreateCampaign.mockResolvedValue(
      campaign("campaign-created", "Fintech Java"),
    );
    renderWithQuery(<CampaignFormPage />);

    fireEvent.change(screen.getByLabelText("Campaign name"), {
      target: { value: "Fintech Java" },
    });
    fireEvent.change(screen.getByLabelText("Target company count"), {
      target: { value: "7" },
    });
    fireEvent.change(screen.getByLabelText("Target market"), {
      target: { value: "Australia" },
    });
    fireEvent.change(screen.getByLabelText("Industry"), {
      target: { value: "Fin tech" },
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Add keywords" }), {
      target: { value: "Java" },
    });
    fireEvent.keyDown(screen.getByRole("textbox", { name: "Add keywords" }), {
      key: "Enter",
    });
    fireEvent.change(screen.getByRole("textbox", { name: "Add keywords" }), {
      target: { value: "Kafka" },
    });
    fireEvent.keyDown(screen.getByRole("textbox", { name: "Add keywords" }), {
      key: "Enter",
    });
    fireEvent.change(screen.getByLabelText("Minimum employees"), {
      target: { value: "500" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Create Campaign" }));

    await waitFor(() =>
      expect(mockCreateCampaign.mock.calls[0]?.[0]).toEqual({
        name: "Fintech Java",
        description: "",
        target_count: 7,
        max_companies_to_research: 15,
        target_market: "Australia",
        industry: "Fin tech",
        keywords: ["Java", "Kafka"],
        company_size: { min: 500 },
      }),
    );
    await waitFor(() =>
      expect(mockPush).toHaveBeenCalledWith("/research/campaigns/campaign-created"),
    );
  });

  it("shows backend validation details", async () => {
    mockCreateCampaign.mockRejectedValueOnce(
      new ApiError("Request failed", 422, {
        detail: [
          {
            loc: ["body", "keywords", 1],
            msg: "Duplicate keyword",
          },
        ],
      }),
    );
    renderWithQuery(<CampaignFormPage />);
    fireEvent.change(screen.getByLabelText("Campaign name"), {
      target: { value: "Valid campaign" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Campaign" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "keywords → 1: Duplicate keyword",
    );
  });
});

describe("CampaignDetailsPage", () => {
  it("shows persisted criteria and only history for this campaign", async () => {
    mockGetCampaign.mockResolvedValue(
      campaign("campaign-a", "Australian Fintech"),
    );
    mockListRuns.mockResolvedValue([
      run("run-a1", "campaign-a", "COMPLETED", {
        started_at: "2026-10-05T01:00:00Z",
        created_at: "2026-10-05T01:00:00Z",
        completed_at: "2026-10-05T01:10:00Z",
        summary: {
          researched: 2,
          qualified: 1,
          not_qualified: 1,
          insufficient_evidence: 0,
        },
      }),
      run("run-a2", "campaign-a", "RUNNING", {
        started_at: "2026-10-06T01:00:00Z",
        created_at: "2026-10-06T01:00:00Z",
        completed_at: null,
        summary: {
          researched: 3,
          qualified: 1,
          not_qualified: 1,
          insufficient_evidence: 1,
        },
      }),
      run("run-b1", "campaign-b"),
    ]);
    renderWithQuery(<CampaignDetailsPage campaignId="campaign-a" />);

    expect(
      await screen.findByRole("heading", { name: "Australian Fintech" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("campaign-a")).not.toBeInTheDocument();
    expect(screen.getByText("Australia")).toBeInTheDocument();
    expect(screen.getByText("Java")).toBeInTheDocument();
    expect(screen.getByText("≥ 500 employees")).toBeInTheDocument();
    expect(screen.getByText("≤ 5000 employees")).toBeInTheDocument();
    expect(screen.queryByText("run-a1")).not.toBeInTheDocument();
    expect(screen.queryByText("run-a2")).not.toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Open active Run" }),
    ).toHaveAttribute("href", "/research/run-a2");
    expect(
      screen.getByRole("button", { name: "Research in progress" }),
    ).toBeDisabled();
    const historyRows = screen.getAllByRole("row");
    expect(historyRows).toHaveLength(3);
    expect(historyRows[1]).toHaveTextContent("Oct 6");
    expect(historyRows[1]).toHaveTextContent("3 researched");
    expect(historyRows[1]).toHaveTextContent("1 qualified");
    expect(historyRows[1]).toHaveTextContent("In progress");
    expect(historyRows[2]).toHaveTextContent("Oct 5");
    expect(historyRows[2]).toHaveTextContent("10m 0s");
    expect(
      within(historyRows[1]).getByRole("link", {
        name: `View results for Research Run started ${formatDate("2026-10-06T01:00:00Z")}`,
      }),
    ).toHaveAttribute("href", "/research/run-a2");
    expect(screen.getByRole("link", { name: "Edit Campaign" })).toHaveAttribute(
      "href",
      "/research/campaigns/campaign-a/edit",
    );
    expect(
      within(historyRows[2]).getByRole("link", {
        name: `View results for Research Run started ${formatDate("2026-10-05T01:00:00Z")}`,
      }),
    ).toHaveAttribute("href", "/research/run-a1");
    expect(
      screen.getByRole("button", { name: "Delete run run-a1" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Delete run run-a2" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Delete Campaign campaign-a" }),
    ).toBeDisabled();
  });

  it("opens the selected Run when its history row is clicked", async () => {
    mockGetCampaign.mockResolvedValue(campaign("campaign-a", "Fintech"));
    mockListRuns.mockResolvedValue([
      run("run-new", "campaign-a", "COMPLETED", {
        started_at: "2026-10-06T01:00:00Z",
        created_at: "2026-10-06T01:00:00Z",
      }),
      run("run-old", "campaign-a", "COMPLETED", {
        started_at: "2026-10-05T01:00:00Z",
        created_at: "2026-10-05T01:00:00Z",
      }),
    ]);
    renderWithQuery(<CampaignDetailsPage campaignId="campaign-a" />);

    const rows = await screen.findAllByRole("row");
    fireEvent.click(within(rows[1]!).getByText("2 researched"));

    expect(mockPush).toHaveBeenCalledWith("/research/run-new");
    expect(
      within(rows[1]!).getByRole("link", {
        name: `View results for Research Run started ${formatDate("2026-10-06T01:00:00Z")}`,
      }),
    ).toHaveAttribute("href", "/research/run-new");
    expect(
      within(rows[2]!).getByRole("link", {
        name: `View results for Research Run started ${formatDate("2026-10-05T01:00:00Z")}`,
      }),
    ).toHaveAttribute("href", "/research/run-old");
  });

  it("keeps the visible Results link keyboard focusable and Delete independent", async () => {
    mockGetCampaign.mockResolvedValue(campaign("campaign-a", "Fintech"));
    mockListRuns.mockResolvedValue([run("run-a1", "campaign-a")]);
    renderWithQuery(<CampaignDetailsPage campaignId="campaign-a" />);

    const link = await screen.findByRole("link", {
      name: `View results for Research Run started ${formatDate("2026-10-05T01:00:00Z")}`,
    });
    link.focus();
    expect(link).toHaveFocus();
    expect(link).toHaveAttribute("href", "/research/run-a1");

    fireEvent.click(screen.getByRole("button", { name: "Delete run run-a1" }));
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("shows the empty Run History state", async () => {
    mockGetCampaign.mockResolvedValue(campaign("campaign-a", "Fintech"));
    mockListRuns.mockResolvedValue([]);
    renderWithQuery(<CampaignDetailsPage campaignId="campaign-a" />);

    expect(await screen.findByText(/No Research Runs yet/)).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /View results/ }),
    ).not.toBeInTheDocument();
  });

  it("requires confirmation and navigates to the list after detail deletion", async () => {
    mockGetCampaign.mockResolvedValue(campaign("campaign-a", "Fintech"));
    mockListRuns.mockResolvedValue([]);
    mockDeleteCampaign.mockResolvedValue(undefined);
    renderWithQuery(<CampaignDetailsPage campaignId="campaign-a" />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Delete Campaign campaign-a",
      }),
    );
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Delete Campaign",
      }),
    );

    await waitFor(() =>
      expect(mockDeleteCampaign).toHaveBeenCalledWith("campaign-a"),
    );
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith("/research"));
  });

  it("keeps Campaign detail visible and reports a lifecycle conflict", async () => {
    mockGetCampaign.mockResolvedValue(campaign("campaign-a", "Fintech"));
    mockListRuns.mockResolvedValue([]);
    mockDeleteCampaign.mockRejectedValue(
      new ApiError("Conflict", 409, { detail: "internal detail" }),
    );
    renderWithQuery(<CampaignDetailsPage campaignId="campaign-a" />);

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Delete Campaign campaign-a",
      }),
    );
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Delete Campaign",
      }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This Campaign cannot be deleted because it has already been used for research.",
    );
    expect(
      screen.getByRole("heading", { name: "Fintech" }),
    ).toBeInTheDocument();
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("hides campaign editing after the campaign is sealed", async () => {
    mockGetCampaign.mockResolvedValue({
      ...campaign("campaign-a", "Australian Fintech"),
      sealed_at: "2026-10-05T01:00:00Z",
    });
    mockListRuns.mockResolvedValue([]);
    renderWithQuery(<CampaignDetailsPage campaignId="campaign-a" />);

    await screen.findByRole("heading", { name: "Australian Fintech" });
    expect(
      screen.queryByRole("link", { name: "Edit Campaign" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText(
        "Research criteria are locked after the first execution.",
      ),
    ).toBeInTheDocument();
  });

  it("keeps the workspace available when Run history fails and blocks unsafe starts", async () => {
    mockGetCampaign.mockResolvedValue(campaign("campaign-a", "Fintech"));
    mockListRuns.mockRejectedValue(new Error("Run service unavailable"));
    renderWithQuery(<CampaignDetailsPage campaignId="campaign-a" />);

    expect(
      await screen.findByRole("heading", { name: "Fintech" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(
      "history could not be loaded",
    );
    expect(
      screen.getByRole("button", { name: "Run status unavailable" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Retry history" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Research configuration" }),
    ).toBeInTheDocument();
  });

  it("prevents a duplicate start after accepting a queued run", async () => {
    mockGetCampaign.mockResolvedValue(
      campaign("campaign-a", "Australian Fintech"),
    );
    mockListRuns.mockResolvedValue([]);
    let finishStart!: (result: {
      research_run_id: string;
      status: string;
    }) => void;
    mockStartResearch.mockReturnValueOnce(
      new Promise((resolve) => {
        finishStart = resolve;
      }),
    );
    renderWithQuery(<CampaignDetailsPage campaignId="campaign-a" />);

    const startButton = await screen.findByRole("button", {
      name: "Start Research",
    });
    fireEvent.click(startButton);
    await waitFor(() => expect(startButton).toBeDisabled());
    fireEvent.click(startButton);
    expect(mockStartResearch).toHaveBeenCalledTimes(1);

    finishStart({
      research_run_id: "run-first",
      status: "QUEUED",
    });
    await waitFor(() =>
      expect(mockPush).toHaveBeenCalledWith("/research/run-first"),
    );
    expect(startButton).toBeDisabled();
    fireEvent.click(startButton);
    expect(mockStartResearch).toHaveBeenCalledTimes(1);
    expect(mockStartResearch).toHaveBeenNthCalledWith(1, "campaign-a");
  });
});
