import { expect, test } from "@playwright/test";

test("create Campaign, select persisted Exploration support, generate Strategies, and reopen persisted Run", async ({
  page,
}) => {
  const sequence: string[] = [];
  let submittedPayload: unknown;
  const campaign = {
    id: "engagement-1",
    name: "Expansion outreach",
    description: "Reach companies after expansion.",
    exploration_id: "exploration-1",
    exploration: { id: "exploration-1", name: "Expansion readiness" },
    run_count: 1,
    created_at: "2026-12-10T09:00:00Z",
    updated_at: "2026-12-10T09:00:00Z",
  };
  const persistedRun = {
    id: "engagement-run-1",
    engagement_id: "engagement-1",
    engagement_name: campaign.name,
    exploration_id: "exploration-1",
    exploration_name: campaign.exploration.name,
    source_exploration_run_id: "exploration-run-1",
    source_exploration_run_status: "COMPLETED",
    source_exploration_run_started_at: "2026-12-01T10:00:00Z",
    source_exploration_run_completed_at: "2026-12-01T10:20:00Z",
    max_strategies: 5,
    status: "COMPLETED",
    error_message: null,
    created_at: "2026-12-11T10:00:00Z",
    started_at: "2026-12-11T10:01:00Z",
    completed_at: "2026-12-11T10:04:00Z",
    updated_at: "2026-12-11T10:04:00Z",
    selected_hypothesis_count: 1,
    generated_strategy_count: 1,
    targets: [
      {
        id: "target-1",
        exploration_company_id: "exploration-company-1",
        company_id: "company-1",
        company_name: "Alpine Payments",
        hypotheses: [
          {
            id: "hypothesis-1",
            statement: "The company needs payment integration support.",
          },
        ],
      },
    ],
  };

  await page.route("**/api/backend/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (path.endsWith("/workflows/availability")) {
      await route.fulfill({
        json: { research: true, exploration: true, engagement: true },
      });
      return;
    }
    if (
      path === "/api/backend/api/v1/engagements" &&
      request.method() === "GET"
    ) {
      await route.fulfill({
        json: { items: [], total: 0, limit: 25, offset: 0 },
      });
      return;
    }
    if (
      path === "/api/backend/api/v1/engagements" &&
      request.method() === "POST"
    ) {
      sequence.push("campaign-create");
      expect(request.postDataJSON()).toEqual({
        name: "Expansion outreach",
        description: "Reach companies after expansion.",
        exploration_id: "exploration-1",
      });
      await route.fulfill({ status: 201, json: campaign });
      return;
    }
    if (
      path === "/api/backend/api/v1/explorations" &&
      url.searchParams.get("eligible_for_engagement") === "true"
    ) {
      await route.fulfill({
        json: {
          items: [
            {
              id: "exploration-1",
              name: "Expansion readiness",
              business_context:
                "Find companies that need integration after expanding.",
              max_obligations: 5,
              created_at: "2026-12-01T00:00:00Z",
              updated_at: "2026-12-01T00:00:00Z",
            },
          ],
          total: 1,
          limit: 25,
          offset: 0,
        },
      });
      return;
    }
    if (path === "/api/backend/api/v1/engagements/engagement-1") {
      await route.fulfill({ json: campaign });
      return;
    }
    if (
      path === "/api/backend/api/v1/engagements/engagement-1/runs" &&
      request.method() === "GET"
    ) {
      await route.fulfill({
        json: {
          items: [
            {
              ...persistedRun,
              target_companies: [
                {
                  id: "target-1",
                  exploration_company_id: "exploration-company-1",
                  company_id: "company-1",
                  company_name: "Alpine Payments",
                },
              ],
            },
          ],
          total: 1,
          limit: 25,
          offset: 0,
        },
      });
      return;
    }
    if (
      path === "/api/backend/api/v1/engagements/engagement-1/runs" &&
      request.method() === "POST"
    ) {
      sequence.push("run-create");
      submittedPayload = request.postDataJSON();
      await route.fulfill({
        status: 201,
        json: {
          id: persistedRun.id,
          engagement_id: "engagement-1",
          max_strategies: 5,
          status: "QUEUED",
          error_message: null,
          created_at: persistedRun.created_at,
          started_at: null,
          completed_at: null,
          updated_at: persistedRun.created_at,
          targets: [
            { id: "target-1", exploration_company_id: "exploration-company-1" },
          ],
        },
      });
      return;
    }
    if (
      path ===
      "/api/backend/api/v1/engagements/engagement-1/runs/engagement-run-1"
    ) {
      await route.fulfill({ json: persistedRun });
      return;
    }
    if (
      path ===
        "/api/backend/api/v1/engagements/engagement-1/runs/engagement-run-1/strategies" &&
      request.method() === "GET"
    ) {
      await route.fulfill({
        json: [
          {
            id: "strategy-1",
            engagement_target_id: "target-1",
            status: "PROPOSED",
            name: "Marketplace payment integration",
            value_proposition: "Help integrate marketplace payments.",
            outreach_angle: "Use the marketplace launch as context.",
            target_roles: [],
            reasoning: null,
            hypotheses: persistedRun.targets[0].hypotheses,
            created_at: persistedRun.completed_at,
            updated_at: persistedRun.updated_at,
          },
        ],
      });
      return;
    }
    if (path === "/api/backend/api/v1/explorations/exploration-1/runs") {
      await route.fulfill({
        json: {
          items: [
            {
              id: "exploration-run-1",
              exploration_id: "exploration-1",
              research_run_id: "research-run-1",
              status: "COMPLETED",
              created_at: "2026-12-01T09:00:00Z",
              started_at: "2026-12-01T10:00:00Z",
              completed_at: "2026-12-01T10:20:00Z",
              campaign_name: "Research source",
              selected_company_count: 1,
            },
          ],
          total: 1,
          limit: 25,
          offset: 0,
        },
      });
      return;
    }
    if (
      path ===
      "/api/backend/api/v1/explorations/exploration-1/runs/exploration-run-1/companies"
    ) {
      await route.fulfill({
        json: {
          items: [
            {
              id: "exploration-company-1",
              company_id: "company-1",
              name: "Alpine Payments",
              website: "https://alpine.example",
              domain: "alpine.example",
              selectable_hypothesis_count: 1,
            },
          ],
          total: 1,
          limit: 25,
          offset: 0,
        },
      });
      return;
    }
    if (path.endsWith("/companies/exploration-company-1/hypotheses")) {
      await route.fulfill({
        json: [
          {
            id: "hypothesis-1",
            exploration_company_id: "exploration-company-1",
            statement: "The company needs payment integration support.",
            created_at: "2026-12-01T10:10:00Z",
            fact_ids: ["fact-1"],
          },
        ],
      });
      return;
    }
    if (path.endsWith("/companies/exploration-company-1/facts")) {
      await route.fulfill({
        json: [
          {
            id: "fact-1",
            exploration_company_id: "exploration-company-1",
            statement: "The company launched a marketplace.",
            created_at: "2026-12-01T10:05:00Z",
            evidence_ids: ["evidence-1"],
          },
        ],
      });
      return;
    }
    if (path.endsWith("/companies/exploration-company-1/evidence")) {
      await route.fulfill({
        json: [
          {
            id: "evidence-1",
            exploration_company_id: "exploration-company-1",
            exploration_obligation_id: "obligation-1",
            claim: "Marketplace launched this year.",
            supporting_excerpt: "We launched a new marketplace this year.",
            source_url: "https://alpine.example/news",
            requested_url: null,
            source_title: "Launch announcement",
            created_at: "2026-12-01T10:04:00Z",
          },
        ],
      });
      return;
    }
    throw new Error(
      `Unexpected API request: ${request.method()} ${request.url()}`,
    );
  });

  await page.goto("/engagements");
  await page.getByRole("button", { name: "Create Campaign" }).click();
  await page.getByLabel("Campaign name").fill("Expansion outreach");
  await page.getByLabel(/Description/).fill("Reach companies after expansion.");
  await page.getByRole("radio", { name: /Expansion readiness/ }).check();
  await page.getByRole("button", { name: "Create Campaign" }).click();

  await expect(
    page.getByRole("heading", { name: "Expansion outreach" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Create Run" }).click();
  await page.getByRole("radio", { name: /exploration-run-1/ }).check();
  await page.getByRole("radio", { name: /Alpine Payments/ }).check();
  await expect(
    page.getByText("We launched a new marketplace this year."),
  ).toBeVisible();
  await page
    .getByRole("checkbox", {
      name: /The company needs payment integration support/,
    })
    .check();
  await page.getByRole("button", { name: "Generate Strategies" }).click();

  await expect(
    page.getByRole("heading", { name: /^Run engage/ }),
  ).toBeVisible();
  await expect(
    page.getByText("The company needs payment integration support."),
  ).toBeVisible();
  expect(sequence).toEqual(["campaign-create", "run-create"]);
  expect(submittedPayload).toEqual({
    targets: [
      {
        exploration_company_id: "exploration-company-1",
        hypothesis_ids: ["hypothesis-1"],
      },
    ],
  });

  await page.reload();
  await expect(
    page.getByRole("heading", { name: /^Run engage/ }),
  ).toBeVisible();
  await page
    .getByRole("link", { name: "Expansion outreach" })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Engagement Run history" }),
  ).toBeVisible();
  await page
    .getByRole("link", { name: "engageme", exact: true })
    .click();
  await expect(page.getByText("Alpine Payments")).toBeVisible();
  await expect(
    page.getByText("The company needs payment integration support."),
  ).toBeVisible();
  await expect(page.getByText("Marketplace payment integration")).toBeVisible();
  expect(sequence).toEqual(["campaign-create", "run-create"]);
});
