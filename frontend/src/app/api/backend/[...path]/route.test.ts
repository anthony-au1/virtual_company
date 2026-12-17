import { afterEach, describe, expect, it, vi } from "vitest";

import { GET } from "@/app/api/backend/[...path]/route";

const backendPath = [
  "api",
  "v1",
  "engagements",
  "engagement-1",
  "runs",
  "run-1",
  "strategies",
  "strategy-1",
  "contact-discovery-runs",
  "discovery-1",
  "execute",
];

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
});

describe("backend proxy response headers", () => {
  it("rewrites relative Location values to the same-origin API proxy", async () => {
    vi.stubEnv("BACKEND_API_URL", "http://backend.internal:8000");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response("{}", {
          status: 202,
          headers: {
            "content-type": "application/json",
            "x-request-id": "request-1",
            location: "./",
            "cache-control": "private",
          },
        }),
      ),
    );

    const response = await GET(
      new Request(
        "http://localhost:3000/api/backend/api/v1/engagements/engagement-1/runs/run-1/strategies/strategy-1/contact-discovery-runs/discovery-1/execute",
      ),
      { params: Promise.resolve({ path: backendPath }) },
    );

    expect(response.status).toBe(202);
    expect(response.headers.get("location")).toBe(
      "/api/backend/api/v1/engagements/engagement-1/runs/run-1/strategies/strategy-1/contact-discovery-runs/discovery-1/",
    );
    expect(response.headers.get("content-type")).toBe("application/json");
    expect(response.headers.get("x-request-id")).toBe("request-1");
    expect(response.headers.has("cache-control")).toBe(false);
    expect(response.headers.get("location")).not.toContain("backend.internal");
  });

  it("rewrites absolute backend Location values without exposing the backend address", async () => {
    vi.stubEnv("BACKEND_API_URL", "http://backend.internal:8000");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(null, {
          status: 202,
          headers: {
            location:
              "http://backend.internal:8000/api/v1/engagements/engagement-1/runs/run-1?view=full",
          },
        }),
      ),
    );

    const response = await GET(
      new Request(
        "http://localhost:3000/api/backend/api/v1/engagements/engagement-1/runs/run-1/strategies/strategy-1/contact-discovery-runs/discovery-1/execute",
      ),
      { params: Promise.resolve({ path: backendPath }) },
    );

    expect(response.headers.get("location")).toBe(
      "/api/backend/api/v1/engagements/engagement-1/runs/run-1?view=full",
    );
    expect(response.headers.get("location")).not.toContain("backend.internal");
  });

  it("does not expose an absolute Location on an unrelated origin", async () => {
    vi.stubEnv("BACKEND_API_URL", "http://backend.internal:8000");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(null, {
          status: 202,
          headers: { location: "http://other.internal:8000/private/resource" },
        }),
      ),
    );

    const response = await GET(
      new Request(
        "http://localhost:3000/api/backend/api/v1/engagements/engagement-1/runs/run-1/strategies/strategy-1/contact-discovery-runs/discovery-1/execute",
      ),
      { params: Promise.resolve({ path: backendPath }) },
    );

    expect(response.headers.has("location")).toBe(false);
  });
});
