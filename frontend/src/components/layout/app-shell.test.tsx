import { cleanup, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const { pathname } = vi.hoisted(() => ({ pathname: { value: "/" } }));
vi.mock("next/navigation", () => ({
  usePathname: () => pathname.value,
}));

import { AppShell } from "@/components/layout/app-shell";
import { TooltipProvider } from "@/components/ui/tooltip";

describe("AppShell", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  beforeEach(() => {
    pathname.value = "/";
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({ research: true, exploration: true, engagement: true }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    );
  });

  function renderShell() {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={client}>
        <ThemeProvider attribute="class">
          <TooltipProvider>
            <AppShell>
              <h1>Foundation content</h1>
            </AppShell>
          </TooltipProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    );
  }

  it("renders Research, Exploration, and Engagement when backend availability allows them", async () => {
    renderShell();
    expect(screen.getByText("Virtual Consultancy")).toBeInTheDocument();
    const primaryNav = screen.getByRole("navigation", { name: "Primary" });
    expect(primaryNav).toBeInTheDocument();
    await screen.findByRole("link", { name: "Explorations" });
    expect(
      within(primaryNav)
        .getAllByRole("listitem")
        .map((item) =>
          item
            .querySelector("a, span")
            ?.textContent?.replace(/Unavailable:.*/, "")
            .trim(),
        ),
    ).toEqual(["Research", "Explorations", "Engagement"]);
    expect(
      within(primaryNav).getByRole("link", { name: "Research" }),
    ).toHaveAttribute("href", "/research");
    expect(
      screen.queryByRole("link", { name: "Campaigns" }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Explorations" })).toHaveAttribute(
      "href",
      "/explorations",
    );
    expect(screen.getByRole("link", { name: "Engagement" })).toHaveAttribute(
      "href",
      "/engagements",
    );
    expect(
      screen.getByRole("heading", { name: "Foundation content" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Toggle color theme" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Leads")).not.toBeInTheDocument();
  });

  it("keeps workflow navigation unknown while the availability query is pending", async () => {
    let resolveAvailability!: (response: Response) => void;
    vi.spyOn(globalThis, "fetch").mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveAvailability = resolve;
        }),
    );
    renderShell();

    expect(screen.getByText("Explorations")).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    expect(screen.getByText("Explorations")).toHaveAttribute(
      "title",
      "Checking Explorations eligibility…",
    );
    resolveAvailability(
      new Response(
        JSON.stringify({
          research: true,
          exploration: true,
          engagement: false,
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    );

    await screen.findByRole("link", { name: "Explorations" });
    expect(screen.getByRole("link", { name: "Engagement" })).toHaveAttribute(
      "href",
      "/engagements",
    );
    expect(screen.getByRole("link", { name: "Engagement" })).toHaveAttribute(
      "title",
      "Campaign history is available; no eligible Exploration source is currently available.",
    );
  });

  it.each([
    "/research",
    "/research/runs",
    "/research/run-123",
    "/research/campaigns/new",
    "/research/campaigns/campaign-123",
    "/research/campaigns/campaign-123/edit",
  ])(
    "marks Research active at %s without marking Exploration active",
    async (path) => {
      pathname.value = path;
      renderShell();
      const explorationLink = await screen.findByRole("link", {
        name: "Explorations",
      });

      expect(
        within(screen.getByRole("navigation", { name: "Primary" })).getByRole(
          "link",
          { name: "Research" },
        ),
      ).toHaveAttribute("aria-current", "page");
      expect(explorationLink).not.toHaveAttribute("aria-current", "page");
    },
  );

  it("keeps Exploration disabled when no completed Research results are eligible", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          research: true,
          exploration: false,
          engagement: false,
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      ),
    );
    renderShell();
    const exploration = await screen.findByTitle(
      "Complete a Research Run with eligible results to unlock Exploration.",
    );
    expect(exploration).toHaveAttribute("aria-disabled", "true");
    expect(exploration).toHaveAttribute(
      "title",
      "Complete a Research Run with eligible results to unlock Exploration.",
    );
    expect(screen.getByRole("link", { name: "Engagement" })).toHaveAttribute(
      "href",
      "/engagements",
    );
  });

  it("keeps Exploration disabled when the Research availability request fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new Error("offline"));
    renderShell();
    await screen.findByRole("alert");
    const explorations = screen.getByText("Explorations");
    expect(explorations).toHaveAttribute("aria-disabled", "true");
    expect(explorations).toHaveAttribute(
      "title",
      expect.stringContaining("could not be checked"),
    );
    expect(
      screen.getByRole("button", { name: "Try availability check again" }),
    ).toBeInTheDocument();
  });
});
