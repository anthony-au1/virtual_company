import { describe, expect, it } from "vitest";

import { formatDate, formatDuration } from "@/lib/format-date";

describe("timestamp formatting", () => {
  it("formats valid timestamps in the runtime's local timezone", () => {
    const value = "2026-12-16T10:20:00Z";
    expect(formatDate(value)).toBe(new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(value)));
  });

  it.each([null, "not-a-timestamp"]) ("handles missing or invalid timestamps: %s", (value) => {
    expect(formatDate(value)).toBe("—");
  });

  it("calculates completed execution duration without substituting another timestamp", () => {
    expect(formatDuration("2026-12-16T10:00:00Z", "2026-12-16T11:02:03Z")).toBe("1h 2m");
    expect(formatDuration("2026-12-16T10:00:00Z", "2026-12-16T10:01:30Z")).toBe("1m 30s");
  });

  it.each([
    [null, "2026-12-16T10:01:00Z"],
    ["2026-12-16T10:00:00Z", null],
    ["invalid", "2026-12-16T10:01:00Z"],
    ["2026-12-16T10:02:00Z", "2026-12-16T10:01:00Z"],
  ])("omits unavailable or inconsistent duration %s – %s", (start, end) => {
    expect(formatDuration(start, end)).toBeNull();
  });
});
