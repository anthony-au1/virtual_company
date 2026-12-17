import { cleanup, render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { afterEach, describe, expect, it, vi } from "vitest";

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

  it("renders the three workflow links with consistent labels and icons", () => {
    renderShell();
    const primaryNav = screen.getByRole("navigation", { name: "Primary" });
    expect(
      within(primaryNav)
        .getAllByRole("listitem")
        .map((item) => item.querySelector("a")?.textContent?.trim()),
    ).toEqual(["Research", "Exploration", "Engagement"]);
    expect(within(primaryNav).getByRole("link", { name: "Research" })).toHaveAttribute("href", "/research");
    expect(within(primaryNav).getByRole("link", { name: "Exploration" })).toHaveAttribute("href", "/explorations");
    expect(within(primaryNav).getByRole("link", { name: "Engagement" })).toHaveAttribute("href", "/engagements");
    expect(screen.getByRole("heading", { name: "Foundation content" })).toBeInTheDocument();
    expect(screen.queryByText("Research campaigns and qualification runs.")).not.toBeInTheDocument();
  });

  it("keeps navigation accessible without availability results or tooltips", () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new Error("offline"));
    renderShell();
    for (const [label, href] of [
      ["Research", "/research"],
      ["Exploration", "/explorations"],
      ["Engagement", "/engagements"],
    ]) {
      const link = screen.getByRole("link", { name: label });
      expect(link).toHaveAttribute("href", href);
      expect(link).not.toHaveAttribute("title");
    }
  });

  it.each([
    ["/research/campaigns/one", "Research"],
    ["/explorations/one", "Exploration"],
    ["/engagements/one", "Engagement"],
  ])("marks %s under %s as active", (path, label) => {
    pathname.value = path;
    renderShell();
    expect(screen.getByRole("link", { name: label })).toHaveAttribute("aria-current", "page");
  });
});
