import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const { pathname } = vi.hoisted(() => ({ pathname: { value: "/research" } }));

vi.mock("next/navigation", () => ({
  usePathname: () => pathname.value,
}));

import { ResearchSectionNav } from "@/features/research/components/research-section-nav";

describe("ResearchSectionNav", () => {
  afterEach(() => cleanup());

  it.each([
    "/research/campaigns/new",
    "/research/campaigns/campaign-1",
    "/research/campaigns/campaign-1/edit",
  ])("keeps Campaigns selected at %s", (path) => {
    pathname.value = path;
    render(<ResearchSectionNav />);

    expect(screen.getByRole("link", { name: "Campaigns" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("link", { name: "All Runs" })).not.toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it.each(["/research/runs", "/research/runs/run-1", "/research/run-1"])(
    "keeps All Runs selected at %s",
    (path) => {
      pathname.value = path;
      render(<ResearchSectionNav />);

      expect(screen.getByRole("link", { name: "All Runs" })).toHaveAttribute(
        "aria-current",
        "page",
      );
      expect(
        screen.getByRole("link", { name: "Campaigns" }),
      ).not.toHaveAttribute("aria-current", "page");
    },
  );
});
