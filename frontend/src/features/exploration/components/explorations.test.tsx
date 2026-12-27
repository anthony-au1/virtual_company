import {
  QueryClient,
  QueryClientProvider,
  QueryObserver,
} from "@tanstack/react-query";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  ExplorationDetailsPage,
  explorationRunsPollingInterval,
} from "@/features/exploration/components/exploration-details-page";
import { ExplorationFormPage } from "@/features/exploration/components/exploration-form-page";
import { ExplorationsPage } from "@/features/exploration/components/explorations-page";
import type {
  Exploration,
  ExplorationPage,
  ExplorationObligation,
  ExplorationRunSummary,
} from "@/features/exploration/api/explorations";
import { ApiError } from "@/lib/api/client";
import {
  explorationRunsQueryKey,
  explorationsQueryKey,
} from "@/features/exploration/query-keys";

const { mockPush } = vi.hoisted(() => ({ mockPush: vi.fn() }));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mockPush }),
}));

vi.mock("@/features/exploration/api/explorations", () => ({
  listExplorations: vi.fn(),
  getExploration: vi.fn(),
  createExploration: vi.fn(),
  updateExploration: vi.fn(),
  deleteExploration: vi.fn(),
  listExplorationObligations: vi.fn(),
  listExplorationRuns: vi.fn(),
}));

import {
  createExploration,
  deleteExploration,
  getExploration,
  listExplorationObligations,
  listExplorationRuns,
  listExplorations,
  updateExploration,
} from "@/features/exploration/api/explorations";

const mockList = vi.mocked(listExplorations);
const mockGet = vi.mocked(getExploration);
const mockCreate = vi.mocked(createExploration);
const mockUpdate = vi.mocked(updateExploration);
const mockDelete = vi.mocked(deleteExploration);
const mockObligations = vi.mocked(listExplorationObligations);
const mockRuns = vi.mocked(listExplorationRuns);

function renderWithQuery(ui: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return {
    client,
    ...render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>),
  };
}

function exploration(
  id = "exploration-1",
  context = "Assess market entry for a payments consultancy",
  max = 10,
  name = `Exploration ${id}`,
): Exploration {
  return {
    id,
    name,
    business_context: context,
    max_obligations: max,
    created_at: "2026-10-05T00:00:00Z",
    updated_at: "2026-10-06T00:00:00Z",
  };
}

function obligation(description: string): ExplorationObligation {
  return {
    id: `obligation-${description}`,
    exploration_id: "exploration-1",
    description,
    created_at: "2026-10-06T00:00:00Z",
  };
}

function explorationPage(items: Exploration[]): ExplorationPage {
  return { items, total: items.length, limit: 50, offset: 0 };
}

function runPage(
  items: ExplorationRunSummary[],
  total = items.length,
): ExplorationPage<ExplorationRunSummary> {
  return { items, total, limit: 50, offset: 0 };
}

beforeEach(() => {
  vi.clearAllMocks();
  mockRuns.mockResolvedValue(runPage([]));
  vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(
      JSON.stringify({ research: true, exploration: true, engagement: false }),
      { status: 200, headers: { "content-type": "application/json" } },
    ),
  );
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("ExplorationsPage", () => {
  it("lists Explorations and links to their detail and create routes", async () => {
    mockList.mockResolvedValue(
      explorationPage([
        exploration(
          "e1",
          "Find payment companies in Australia",
          10,
          "Australia market scan",
        ),
        exploration(
          "e2",
          "Understand regulation in New Zealand",
          4,
          "New Zealand regulations",
        ),
      ]),
    );
    renderWithQuery(<ExplorationsPage />);

    expect(
      await screen.findByText("Find payment companies in Australia"),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Exploration Campaigns" })).toBeInTheDocument();
    expect(screen.getByText("Investigate qualified companies and identify business opportunities.")).toBeInTheDocument();
    expect(
      screen.getByText("Understand regulation in New Zealand"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Create Campaign" }),
    ).toHaveAttribute("href", "/explorations/new");
    expect(
      screen.getByRole("link", {
        name: "Open Exploration Australia market scan",
      }),
    ).toHaveAttribute("href", "/explorations/e1");
    expect(
      within(
        screen.getByRole("row", { name: /Find payment companies/ }),
      ).getByRole("button", { name: "Delete Exploration" }),
    ).toBeInTheDocument();
    expect(
      within(
        screen.getByRole("row", { name: /Understand regulation/ }),
      ).getByRole("link", {
        name: "Open Exploration New Zealand regulations",
      }),
    ).toHaveAttribute("href", "/explorations/e2");
    expect(
      within(
        screen.getByRole("row", { name: /Understand regulation/ }),
      ).getByRole("button", { name: "Delete Exploration" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("columnheader", { name: "Status" }),
    ).not.toBeInTheDocument();
  });

  it("keeps historical Campaign links while disabling creation without eligibility", async () => {
    mockList.mockResolvedValue(explorationPage([exploration("history")]));
    vi.mocked(globalThis.fetch).mockResolvedValueOnce(
      new Response(
        JSON.stringify({ research: true, exploration: false, engagement: false }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    );
    renderWithQuery(<ExplorationsPage />);

    expect(await screen.findByRole("link", { name: "Open Exploration Exploration history" }))
      .toHaveAttribute("href", "/explorations/history");
    expect(screen.getByRole("button", { name: "Create Campaign" })).toBeDisabled();
    expect(screen.getByText("Complete a Research Run with at least one qualified company to create an Exploration Campaign.")).toBeInTheDocument();
  });

  it("disables creation while availability is loading and restores it after retry", async () => {
    mockList.mockResolvedValue(explorationPage([]));
    vi.mocked(globalThis.fetch)
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ research: true, exploration: true, engagement: false }),
          { status: 200, headers: { "content-type": "application/json" } },
        ),
      );
    renderWithQuery(<ExplorationsPage />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Unable to check Campaign creation availability. Please try again.",
    );
    expect(screen.getByRole("button", { name: "Create Campaign" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: "Create Campaign" })).toHaveAttribute(
      "href",
      "/explorations/new",
    );
  });

  it("shows the loading message and keeps Campaign creation disabled", async () => {
    mockList.mockResolvedValue(explorationPage([]));
    let resolveAvailability!: (response: Response) => void;
    vi.mocked(globalThis.fetch).mockImplementationOnce(
      () => new Promise((resolve) => (resolveAvailability = resolve)),
    );
    renderWithQuery(<ExplorationsPage />);
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Checking Campaign creation availability...",
    );
    expect(screen.getByRole("button", { name: "Create Campaign" })).toBeDisabled();
    resolveAvailability(
      new Response(
        JSON.stringify({ research: true, exploration: true, engagement: false }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    );
    expect(await screen.findByRole("link", { name: "Create Campaign" })).toBeInTheDocument();
  });

  it("confirms row deletion, prevents duplicate submits, and refreshes the list", async () => {
    const first = exploration(
      "e1",
      "Find payment companies in Australia",
      10,
      "Australia market scan",
    );
    const second = exploration(
      "e2",
      "Understand regulation in New Zealand",
      4,
      "New Zealand regulations",
    );
    mockList
      .mockResolvedValueOnce(explorationPage([first, second]))
      .mockResolvedValueOnce(explorationPage([second]));
    let resolveDelete!: () => void;
    mockDelete.mockReturnValue(
      new Promise<void>((resolve) => {
        resolveDelete = resolve;
      }),
    );
    const { client } = renderWithQuery(<ExplorationsPage />);

    const row = await screen.findByRole("row", {
      name: /Find payment companies in Australia/,
    });
    expect(
      within(row).getByRole("link", {
        name: "Open Exploration Australia market scan",
      }),
    ).toHaveAttribute("href", "/explorations/e1");
    fireEvent.click(
      within(row).getByRole("button", { name: "Delete Exploration" }),
    );
    expect(screen.getByRole("alertdialog")).toHaveTextContent(
      "permanently delete this Exploration and its generated research obligations",
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(mockDelete).not.toHaveBeenCalled();

    fireEvent.click(
      within(row).getByRole("button", { name: "Delete Exploration" }),
    );
    const confirm = within(screen.getByRole("alertdialog")).getByRole(
      "button",
      {
        name: "Delete Exploration",
      },
    );
    fireEvent.click(confirm);
    await waitFor(() => expect(confirm).toBeDisabled());
    fireEvent.click(confirm);
    expect(mockDelete).toHaveBeenCalledTimes(1);
    expect(mockDelete).toHaveBeenCalledWith("e1");
    expect(mockPush).not.toHaveBeenCalled();
    expect(
      client.getQueryData<ExplorationPage>(explorationsQueryKey)?.items,
    ).toHaveLength(2);

    resolveDelete();
    await waitFor(() =>
      expect(
        screen.queryByRole("row", { name: /Find payment companies/ }),
      ).not.toBeInTheDocument(),
    );
    expect(
      screen.getByRole("row", { name: /Understand regulation/ }),
    ).toBeInTheDocument();
    expect(mockList).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("keeps the row and shows the lifecycle message when deletion returns 409", async () => {
    mockList.mockResolvedValue(
      explorationPage([
        exploration("e1", "Find payment companies in Australia"),
      ]),
    );
    mockDelete.mockRejectedValue(
      new ApiError("conflict", 409, { detail: "internal lifecycle detail" }),
    );
    renderWithQuery(<ExplorationsPage />);

    const row = await screen.findByRole("row", {
      name: /Find payment companies in Australia/,
    });
    fireEvent.click(
      within(row).getByRole("button", { name: "Delete Exploration" }),
    );
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Delete Exploration",
      }),
    );

    expect(
      await screen.findByText(
        "This Exploration cannot be deleted because it has already been run.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("row", { name: /Find payment companies/ }),
    ).toBeInTheDocument();
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("keeps the row and shows a safe error for other delete failures", async () => {
    mockList.mockResolvedValue(
      explorationPage([
        exploration("e1", "Find payment companies in Australia"),
      ]),
    );
    mockDelete.mockRejectedValue(new ApiError("internal detail", 500, {}));
    renderWithQuery(<ExplorationsPage />);

    const row = await screen.findByRole("row", {
      name: /Find payment companies in Australia/,
    });
    fireEvent.click(
      within(row).getByRole("button", { name: "Delete Exploration" }),
    );
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Delete Exploration",
      }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Exploration could not be deleted. Please try again.",
    );
    expect(
      screen.getByRole("row", { name: /Find payment companies/ }),
    ).toBeInTheDocument();
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("shows loading, empty, and error states", async () => {
    let resolve!: (items: ExplorationPage) => void;
    mockList.mockReturnValue(new Promise((done) => (resolve = done)));
    const view = renderWithQuery(<ExplorationsPage />);
    expect(screen.getByText("Loading Explorations…")).toHaveAttribute(
      "role",
      "status",
    );
    resolve(explorationPage([]));
    expect(await screen.findByText("No Exploration Campaigns yet")).toBeInTheDocument();
    expect(screen.getByText("Your Exploration Campaigns will appear here.")).toBeInTheDocument();
    view.unmount();

    mockList.mockRejectedValueOnce(new Error("Could not connect"));
    renderWithQuery(<ExplorationsPage />);
    expect(await screen.findByText("Could not connect")).toBeInTheDocument();
  });
});

describe("ExplorationFormPage create", () => {
  it("shows the fields and defaults maximum obligations to 10", () => {
    renderWithQuery(<ExplorationFormPage />);
    expect(screen.getByLabelText("Exploration Name")).toHaveValue("");
    expect(screen.getByLabelText("Business context").tagName).toBe("TEXTAREA");
    expect(screen.getByText(/business goal or question/)).toBeInTheDocument();
    expect(
      screen.getByText(/broader question their investigation can help answer/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Maximum obligations")).toHaveValue(10);
    expect(
      screen.getByText(/This is a ceiling, not an exact count/),
    ).toBeInTheDocument();
  });

  it("validates the obligation range and submits the payload", async () => {
    mockCreate.mockResolvedValue(exploration("created"));
    renderWithQuery(<ExplorationFormPage />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Create Exploration" })).toBeEnabled(),
    );
    fireEvent.change(screen.getByLabelText("Maximum obligations"), {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Exploration" }));
    expect(
      await screen.findByText("Maximum obligations must be at least 1."),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Maximum obligations"), {
      target: { value: "21" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Exploration" }));
    expect(
      await screen.findByText("Maximum obligations cannot exceed 20."),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Maximum obligations"), {
      target: { value: "20" },
    });
    fireEvent.change(screen.getByLabelText("Business context"), {
      target: { value: "  Investigate the proposed market entry.  " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Exploration" }));
    expect(
      await screen.findByText("Enter an Exploration name."),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Exploration Name"), {
      target: { value: "x".repeat(256) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Exploration" }));
    expect(
      await screen.findByText("Exploration name cannot exceed 255 characters."),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Exploration Name"), {
      target: { value: "  Payments market entry  " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Exploration" }));

    await waitFor(() =>
      expect(mockCreate).toHaveBeenCalledWith({
        name: "Payments market entry",
        business_context: "Investigate the proposed market entry.",
        max_obligations: 20,
      }),
    );
    await waitFor(() =>
      expect(mockPush).toHaveBeenCalledWith("/explorations/created"),
    );
  });

  it("disables submit while creation and synchronous generation are pending", async () => {
    let resolve!: (value: Exploration) => void;
    mockCreate.mockReturnValue(new Promise((done) => (resolve = done)));
    renderWithQuery(<ExplorationFormPage />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Create Exploration" })).toBeEnabled(),
    );
    fireEvent.change(screen.getByLabelText("Exploration Name"), {
      target: { value: "Market entry" },
    });
    fireEvent.change(screen.getByLabelText("Business context"), {
      target: { value: "Investigate market entry" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Exploration" }));
    expect(
      await screen.findByRole("button", {
        name: "Creating Exploration and generating obligations…",
      }),
    ).toBeDisabled();
    resolve(exploration("created"));
  });

  it("shows a safe generation failure for HTTP 503", async () => {
    mockCreate.mockRejectedValue(
      new ApiError("provider technical detail", 503, {
        detail: "Obligation generation failed",
      }),
    );
    renderWithQuery(<ExplorationFormPage />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Create Exploration" })).toBeEnabled(),
    );
    fireEvent.change(screen.getByLabelText("Exploration Name"), {
      target: { value: "Market entry" },
    });
    fireEvent.change(screen.getByLabelText("Business context"), {
      target: { value: "Investigate market entry" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Exploration" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(
      "We couldn't generate research obligations for this Exploration. Please try again.",
    );
    expect(alert).not.toHaveTextContent("provider technical detail");
    expect(mockPush).not.toHaveBeenCalled();
  });

  it("blocks direct creation when eligibility is false and preserves history access", async () => {
    vi.mocked(globalThis.fetch).mockResolvedValueOnce(
      new Response(
        JSON.stringify({ research: true, exploration: false, engagement: false }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    );
    renderWithQuery(<ExplorationFormPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Complete a Research Run with at least one qualified company",
    );
    expect(screen.getByRole("button", { name: "Create Exploration" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Create Exploration" }));
    expect(mockCreate).not.toHaveBeenCalled();
  });

  it("blocks submission while eligibility is loading or unavailable", async () => {
    let resolveAvailability!: (response: Response) => void;
    vi.mocked(globalThis.fetch).mockImplementationOnce(
      () => new Promise((resolve) => (resolveAvailability = resolve)),
    );
    renderWithQuery(<ExplorationFormPage />);
    expect(screen.getByRole("status")).toHaveTextContent("Checking Research eligibility");
    expect(screen.getByRole("button", { name: "Create Exploration" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Create Exploration" }));
    expect(mockCreate).not.toHaveBeenCalled();
    resolveAvailability(new Response("offline", { status: 503 }));
    expect(await screen.findByText(/Creation availability could not be checked/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create Exploration" })).toBeDisabled();
    expect(mockCreate).not.toHaveBeenCalled();
  });

  it("shows backend eligibility rejection and preserves entered values", async () => {
    mockCreate.mockRejectedValue(
      new ApiError("ineligible", 422, { detail: "Research eligibility changed" }),
    );
    renderWithQuery(<ExplorationFormPage />);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Create Exploration" })).toBeEnabled(),
    );
    fireEvent.change(screen.getByLabelText("Exploration Name"), {
      target: { value: "Saved market review" },
    });
    fireEvent.change(screen.getByLabelText("Business context"), {
      target: { value: "Review the target market" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Create Exploration" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Research eligibility changed before this Exploration could be created",
    );
    expect(screen.getByLabelText("Exploration Name")).toHaveValue("Saved market review");
    expect(screen.getByLabelText("Business context")).toHaveValue("Review the target market");
    expect(mockPush).not.toHaveBeenCalled();
  });
});

describe("ExplorationDetailsPage", () => {
  it("shows Exploration information and read-only generated obligations", async () => {
    mockGet.mockResolvedValue(exploration());
    mockObligations.mockResolvedValue([
      obligation("Determine which licences apply."),
      obligation("Assess market demand."),
    ]);
    renderWithQuery(<ExplorationDetailsPage explorationId="exploration-1" />);

    expect(
      await screen.findByRole("heading", {
        name: "Exploration exploration-1",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("Business context")).toBeInTheDocument();
    expect(
      screen.getByText("Assess market entry for a payments consultancy"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Maximum obligations").nextSibling,
    ).toHaveTextContent("10");
    expect(
      screen.getByText("Determine which licences apply."),
    ).toBeInTheDocument();
    expect(screen.getByText("Assess market demand.")).toBeInTheDocument();
    expect(screen.getByText("2 generated")).toBeInTheDocument();
    expect(
      await screen.findByRole("link", { name: "Edit Exploration" }),
    ).toHaveAttribute("href", "/explorations/exploration-1/edit");
    expect(
      screen.getByRole("link", { name: "New Exploration Run" }),
    ).toHaveAttribute("href", "/explorations/exploration-1/runs/new");
    expect(
      await screen.findByText(/No Exploration Runs yet/),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /add obligation/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /edit obligation/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /delete obligation/i }),
    ).not.toBeInTheDocument();
  });

  it("lists run provenance and disables editing after a run exists", async () => {
    const runs: ExplorationRunSummary[] = [
      {
        id: "exploration-run-1",
        exploration_id: "exploration-1",
        research_run_id: "research-run-1",
        status: "RUNNING",
        created_at: "2026-10-10T09:00:00Z",
        started_at: "2026-10-10T10:00:00Z",
        completed_at: null,
        campaign_name: "Payments research",
        selected_company_count: 2,
      },
    ];
    mockGet.mockResolvedValue(exploration());
    mockObligations.mockResolvedValue([]);
    mockRuns.mockResolvedValue(runPage(runs));

    renderWithQuery(<ExplorationDetailsPage explorationId="exploration-1" />);

    expect(
      await screen.findByText("Research Run from Payments research"),
    ).toBeInTheDocument();
    expect(screen.getByText("2 selected companies")).toBeInTheDocument();
    expect(screen.getByText("RUNNING")).toBeInTheDocument();
    expect(screen.getByText("Run 1")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Edit Exploration" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("link", { name: "New Exploration Run" }),
    ).toBeInTheDocument();
  });

  it("polls only while a displayed run is queued or running", () => {
    const run = (
      status: ExplorationRunSummary["status"],
    ): ExplorationRunSummary => ({
      id: `run-${status}`,
      exploration_id: "exploration-1",
      research_run_id: "research-run-1",
      status,
      created_at: "2026-10-10T09:00:00Z",
      started_at: "2026-10-10T10:00:00Z",
      completed_at: null,
      campaign_name: "Payments research",
      selected_company_count: 1,
    });

    expect(explorationRunsPollingInterval(undefined)).toBe(false);
    expect(explorationRunsPollingInterval([run("READY")])).toBe(false);
    expect(explorationRunsPollingInterval([run("QUEUED")])).toBe(2_500);
    expect(explorationRunsPollingInterval([run("RUNNING")])).toBe(2_500);
    expect(explorationRunsPollingInterval([run("COMPLETED")])).toBe(false);
    expect(explorationRunsPollingInterval([run("PARTIAL")])).toBe(false);
    expect(explorationRunsPollingInterval([run("FAILED")])).toBe(false);
    expect(explorationRunsPollingInterval([run("CANCELLED")])).toBe(false);
    expect(
      explorationRunsPollingInterval([run("COMPLETED"), run("RUNNING")]),
    ).toBe(2_500);
  });

  it("updates an active Run status in the Definition list without a manual refresh", async () => {
    const run = (
      status: ExplorationRunSummary["status"],
    ): ExplorationRunSummary => ({
      id: "exploration-run-1",
      exploration_id: "exploration-1",
      research_run_id: "research-run-1",
      status,
      created_at: "2026-10-10T09:00:00Z",
      started_at: "2026-10-10T10:00:00Z",
      completed_at: status === "COMPLETED" ? "2026-10-10T10:10:00Z" : null,
      campaign_name: "Payments research",
      selected_company_count: 1,
    });
    mockGet.mockResolvedValue(exploration());
    mockObligations.mockResolvedValue([]);
    mockRuns
      .mockResolvedValueOnce(runPage([run("RUNNING")]))
      .mockResolvedValue(runPage([run("COMPLETED")]));

    renderWithQuery(<ExplorationDetailsPage explorationId="exploration-1" />);

    expect(await screen.findByText("RUNNING")).toBeInTheDocument();
    expect(
      await screen.findByText("COMPLETED", {}, { timeout: 5_000 }),
    ).toBeInTheDocument();
    expect(mockRuns).toHaveBeenCalledTimes(2);
  });

  it("continues polling after a transient failure, then stops at a terminal state", async () => {
    vi.useFakeTimers();
    const run = (
      status: ExplorationRunSummary["status"],
    ): ExplorationRunSummary => ({
      id: "exploration-run-1",
      exploration_id: "exploration-1",
      research_run_id: "research-run-1",
      status,
      created_at: "2026-10-10T09:00:00Z",
      started_at: "2026-10-10T10:00:00Z",
      completed_at: status === "COMPLETED" ? "2026-10-10T10:10:00Z" : null,
      campaign_name: "Payments research",
      selected_company_count: 1,
    });
    mockRuns
      .mockResolvedValueOnce(runPage([run("RUNNING")]))
      .mockRejectedValueOnce(new Error("Temporary list failure"))
      .mockResolvedValue(runPage([run("COMPLETED")]));
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const observer = new QueryObserver(client, {
      queryKey: explorationRunsQueryKey("exploration-1", 0),
      queryFn: () => mockRuns("exploration-1", { limit: 50, offset: 0 }),
      refetchInterval: (query) =>
        explorationRunsPollingInterval(query.state.data?.items),
    });
    const unsubscribe = observer.subscribe(() => undefined);
    await observer.refetch();
    expect(mockRuns).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(2_500);
    expect(mockRuns).toHaveBeenCalledTimes(2);
    expect(observer.getCurrentResult().data?.items[0].status).toBe("RUNNING");

    await vi.advanceTimersByTimeAsync(2_500);
    expect(mockRuns).toHaveBeenCalledTimes(3);
    expect(observer.getCurrentResult().data?.items[0].status).toBe("COMPLETED");

    await vi.advanceTimersByTimeAsync(5_000);
    expect(mockRuns).toHaveBeenCalledTimes(3);
    unsubscribe();
    client.clear();
  });

  it("stops the active list timer when the Definition page unmounts", async () => {
    vi.useFakeTimers();
    mockRuns.mockResolvedValue(
      runPage([
        {
          id: "exploration-run-1",
          exploration_id: "exploration-1",
          research_run_id: "research-run-1",
          status: "RUNNING",
          created_at: "2026-10-10T09:00:00Z",
          started_at: "2026-10-10T10:00:00Z",
          completed_at: null,
          campaign_name: "Payments research",
          selected_company_count: 1,
        },
      ]),
    );
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const observer = new QueryObserver(client, {
      queryKey: explorationRunsQueryKey("exploration-1", 0),
      queryFn: () => mockRuns("exploration-1", { limit: 50, offset: 0 }),
      refetchInterval: (query) =>
        explorationRunsPollingInterval(query.state.data?.items),
    });
    const unsubscribe = observer.subscribe(() => undefined);
    await observer.refetch();
    expect(mockRuns).toHaveBeenCalledTimes(1);

    unsubscribe();
    await vi.advanceTimersByTimeAsync(5_000);
    expect(mockRuns).toHaveBeenCalledTimes(1);
    client.clear();
  });

  it("numbers the full chronological history while displaying newest first", async () => {
    const run = (id: string, date: string): ExplorationRunSummary => ({
      id,
      exploration_id: "exploration-1",
      research_run_id: `research-${id}`,
      status: "COMPLETED",
      created_at: date,
      started_at: date,
      completed_at: date,
      campaign_name: id,
      selected_company_count: 1,
    });
    mockGet.mockResolvedValue(exploration());
    mockObligations.mockResolvedValue([]);
    mockRuns.mockResolvedValue(
      runPage(
        [
          run("run-3", "2026-10-12T00:00:00Z"),
          run("run-2", "2026-10-11T00:00:00Z"),
        ],
        3,
      ),
    );

    const { client } = renderWithQuery(
      <ExplorationDetailsPage explorationId="exploration-1" />,
    );

    const newest = await screen.findByRole("link", {
      name: "View Results for Run 3 from run-3",
    });
    const earlier = screen.getByRole("link", {
      name: "View Results for Run 2 from run-2",
    });
    expect(newest).toHaveAttribute("href", "/explorations/exploration-1/runs/run-3");
    expect(earlier).toHaveAttribute("href", "/explorations/exploration-1/runs/run-2");

    client.setQueryData(
      explorationRunsQueryKey("exploration-1", 0),
      runPage(
        [
          run("run-4", "2026-10-13T00:00:00Z"),
          run("run-3", "2026-10-12T00:00:00Z"),
          run("run-2", "2026-10-11T00:00:00Z"),
        ],
        4,
      ),
    );

    expect(
      await screen.findByRole("link", { name: "View Results for Run 4 from run-4" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View Results for Run 3 from run-3" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View Results for Run 2 from run-2" })).toBeInTheDocument();
  });

  it("provides one full-row View Results link for every Run status", async () => {
    const statuses = [
      "READY",
      "QUEUED",
      "RUNNING",
      "COMPLETED",
      "PARTIAL",
      "FAILED",
      "CANCELLED",
    ] as const;
    mockGet.mockResolvedValue(exploration());
    mockObligations.mockResolvedValue([]);
    mockRuns.mockResolvedValue(
      runPage(
        statuses.toReversed().map((status, index) => {
          const runNumber = statuses.length - index;
          return {
            id: `exploration-run-${runNumber}`,
            exploration_id: "exploration-1",
            research_run_id: `research-run-${runNumber}`,
            status,
            created_at: `2026-10-10T09:00:0${runNumber}Z`,
            started_at: `2026-10-10T10:0${runNumber}:00Z`,
            completed_at:
              status === "COMPLETED" ? "2026-10-10T10:10:00Z" : null,
            campaign_name: `Research campaign ${runNumber}`,
            selected_company_count: runNumber,
          };
        }),
      ),
    );

    renderWithQuery(<ExplorationDetailsPage explorationId="exploration-1" />);

    for (const [index, status] of statuses.toReversed().entries()) {
      const runNumber = statuses.length - index;
      const link = await screen.findByRole("link", {
        name: `View Results for Run ${runNumber} from Research campaign ${runNumber}`,
      });
      const row = link.closest("li");
      expect(link).toHaveAttribute(
        "href",
        `/explorations/exploration-1/runs/exploration-run-${runNumber}`,
      );
      expect(within(link).getByText(`Run ${runNumber}`)).toBeInTheDocument();
      expect(within(link).getByText("View Results")).toBeInTheDocument();
      expect(
        within(link).getByText(`Research Run ${`research-run-${runNumber}`}`),
      ).toBeInTheDocument();
      expect(within(link).getByText(status)).toBeInTheDocument();
      expect(
        within(link).getByText(
          `${runNumber} selected ${runNumber === 1 ? "company" : "companies"}`,
        ),
      ).toBeInTheDocument();
      expect(within(link).getByText(/Created|Started/)).toBeInTheDocument();
      expect(row).not.toBeNull();
      expect(within(row as HTMLElement).getAllByRole("link")).toHaveLength(1);
    }
  });

  it("treats zero generated obligations as a valid empty state", async () => {
    mockGet.mockResolvedValue(exploration());
    mockObligations.mockResolvedValue([]);
    renderWithQuery(<ExplorationDetailsPage explorationId="exploration-1" />);

    expect(
      await screen.findByText(
        /This is valid when investigating selected companies cannot meaningfully support the goal/,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("0 generated")).toBeInTheDocument();
  });

  it("requires confirmation and navigates only after successful deletion", async () => {
    mockGet.mockResolvedValue(exploration());
    mockObligations.mockResolvedValue([]);
    const { client } = renderWithQuery(
      <ExplorationDetailsPage explorationId="exploration-1" />,
    );
    mockDelete.mockResolvedValue(undefined);

    await screen.findByRole("heading", {
      name: "Exploration exploration-1",
    });
    fireEvent.click(screen.getByRole("button", { name: "Delete Exploration" }));
    expect(screen.getByRole("alertdialog")).toHaveTextContent(
      "permanently delete this Exploration and its generated research obligations",
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(mockDelete).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Delete Exploration" }));
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Delete Exploration",
      }),
    );
    await waitFor(() =>
      expect(mockDelete).toHaveBeenCalledWith("exploration-1"),
    );
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith("/explorations"));
    expect(client.getQueryData(["explorations"])).toBeUndefined();
  });

  it("keeps the detail page and shows the lifecycle conflict on 409", async () => {
    mockGet.mockResolvedValue(exploration());
    mockObligations.mockResolvedValue([]);
    mockDelete.mockRejectedValue(
      new ApiError("conflict", 409, { detail: "internal lifecycle detail" }),
    );
    renderWithQuery(<ExplorationDetailsPage explorationId="exploration-1" />);

    await screen.findByRole("heading", {
      name: "Exploration exploration-1",
    });
    fireEvent.click(screen.getByRole("button", { name: "Delete Exploration" }));
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Delete Exploration",
      }),
    );
    expect(
      await screen.findByText(
        "This Exploration cannot be deleted because it has already been run.",
      ),
    ).toBeInTheDocument();
    expect(mockPush).not.toHaveBeenCalled();
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
  });

  it("disables confirmation while pending and refreshes the list after success", async () => {
    mockGet.mockResolvedValue(exploration());
    mockObligations.mockResolvedValue([]);
    let resolveDelete!: () => void;
    mockDelete.mockReturnValue(
      new Promise<void>((resolve) => {
        resolveDelete = resolve;
      }),
    );
    const { client } = renderWithQuery(
      <ExplorationDetailsPage explorationId="exploration-1" />,
    );
    client.setQueryData(["explorations"], [exploration()]);
    const invalidate = vi.spyOn(client, "invalidateQueries");

    await screen.findByRole("heading", {
      name: "Exploration exploration-1",
    });
    fireEvent.click(screen.getByRole("button", { name: "Delete Exploration" }));
    const confirm = within(screen.getByRole("alertdialog")).getByRole(
      "button",
      {
        name: "Delete Exploration",
      },
    );
    fireEvent.click(confirm);
    await waitFor(() => expect(confirm).toBeDisabled());
    expect(mockPush).not.toHaveBeenCalled();
    expect(client.getQueryData(["explorations"])).toHaveLength(1);

    resolveDelete();
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith("/explorations"));
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["explorations"] });
  });

  it("keeps detail visible and reports a safe message for other delete failures", async () => {
    mockGet.mockResolvedValue(exploration());
    mockObligations.mockResolvedValue([]);
    mockDelete.mockRejectedValue(new ApiError("failed", 500, {}));
    renderWithQuery(<ExplorationDetailsPage explorationId="exploration-1" />);

    await screen.findByRole("heading", {
      name: "Exploration exploration-1",
    });
    fireEvent.click(screen.getByRole("button", { name: "Delete Exploration" }));
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Delete Exploration",
      }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Exploration could not be deleted. Please try again.",
    );
    expect(mockPush).not.toHaveBeenCalled();
  });
});

describe("ExplorationFormPage update", () => {
  it("PATCHes changed inputs and invalidates obligations after success", async () => {
    mockGet.mockResolvedValue(exploration());
    mockUpdate.mockResolvedValue(
      exploration("exploration-1", "Updated context", 12),
    );
    const { client } = renderWithQuery(
      <ExplorationFormPage explorationId="exploration-1" />,
    );
    const obligationsKey = [
      "exploration-obligations",
      "exploration-1",
    ] as const;
    client.setQueryData(obligationsKey, [obligation("Old question")]);

    expect(await screen.findByLabelText("Business context")).toHaveValue(
      "Assess market entry for a payments consultancy",
    );
    fireEvent.change(screen.getByLabelText("Exploration Name"), {
      target: { value: "Updated name" },
    });
    fireEvent.change(screen.getByLabelText("Business context"), {
      target: { value: "Updated context" },
    });
    fireEvent.change(screen.getByLabelText("Maximum obligations"), {
      target: { value: "12" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() =>
      expect(mockUpdate).toHaveBeenCalledWith("exploration-1", {
        name: "Updated name",
        business_context: "Updated context",
        max_obligations: 12,
      }),
    );
    await waitFor(() =>
      expect(mockPush).toHaveBeenCalledWith("/explorations/exploration-1"),
    );
    expect(client.getQueryState(obligationsKey)?.isInvalidated).toBe(true);
  });

  it("handles HTTP 409 without losing current form values", async () => {
    mockGet.mockResolvedValue(exploration());
    mockUpdate.mockRejectedValue(
      new ApiError("conflict", 409, { detail: "conflict" }),
    );
    renderWithQuery(<ExplorationFormPage explorationId="exploration-1" />);

    const context = await screen.findByLabelText("Business context");
    fireEvent.change(context, { target: { value: "Attempted change" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This Exploration can no longer be changed because it has already been run.",
    );
    expect(context).toHaveValue("Attempted change");
  });

  it("submits a name-only edit without changing Business Context", async () => {
    mockGet.mockResolvedValue(exploration());
    renderWithQuery(<ExplorationFormPage explorationId="exploration-1" />);

    fireEvent.change(await screen.findByLabelText("Exploration Name"), {
      target: { value: "Updated name" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() =>
      expect(mockUpdate).toHaveBeenCalledWith("exploration-1", {
        name: "Updated name",
        business_context: "Assess market entry for a payments consultancy",
        max_obligations: 10,
      }),
    );
  });

  it("keeps prior form values and shows safe error when regeneration fails", async () => {
    mockGet.mockResolvedValue(exploration());
    mockUpdate.mockRejectedValue(
      new ApiError("provider details", 503, {
        detail: "Obligation generation failed",
      }),
    );
    renderWithQuery(<ExplorationFormPage explorationId="exploration-1" />);

    const context = await screen.findByLabelText("Business context");
    fireEvent.change(context, { target: { value: "New context" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(
      "We couldn't generate research obligations",
    );
    expect(alert).not.toHaveTextContent("provider details");
    expect(context).toHaveValue("New context");
    expect(mockPush).not.toHaveBeenCalled();
  });
});
