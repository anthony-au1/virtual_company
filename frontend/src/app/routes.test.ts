import { beforeEach, describe, expect, it, vi } from "vitest";

const { mockRedirect } = vi.hoisted(() => ({ mockRedirect: vi.fn() }));

vi.mock("next/navigation", () => ({ redirect: mockRedirect }));

import Home from "@/app/page";

describe("root route redirect", () => {
  beforeEach(() => mockRedirect.mockClear());

  it("redirects the root route to the Research landing page", () => {
    Home();
    expect(mockRedirect).toHaveBeenCalledWith("/research");
  });

});
