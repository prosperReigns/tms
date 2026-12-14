import { expect, test } from "@playwright/test";

test("commuter can enter an origin and destination and request route options", async ({ page }) => {
  await page.route("**/api/v1/routes/plan**", async (route) => {
    await route.fulfill({
      contentType: "application/json",
      body: JSON.stringify({
        generated_at: "2026-12-14T08:00:00Z",
        routing_method: "test fixture",
        limitations: ["Test route data; not live traffic."],
        routes: [{
          rank: 1,
          estimated_minutes: 18,
          distance_km: 7.2,
          segment_count: 1,
          measured_speed_segments: 1,
          fallback_speed_segments: 0,
          data_quality: "good",
          segments: [{
            segment_id: "00000000-0000-4000-8000-000000000010",
            name: "Test Road",
            area: "Ikeja",
            latitude: 6.6018,
            longitude: 3.3515,
            geometry: null,
            geometry_source: "representative_point",
            speed_source: "measured",
            speed_kph: 24,
            incidents: [],
          }],
          warnings: [],
        }],
      }),
    });
  });

  await page.goto("/navigate");
  await page.getByLabel("Starting point").fill("6.6018, 3.3515");
  await page.getByLabel("Destination").fill("6.5244, 3.3792");
  await expect(page.getByLabel("Starting point")).toHaveValue("6.6018, 3.3515");
  await expect(page.getByLabel("Destination")).toHaveValue("6.5244, 3.3792");
  await page.getByRole("button", { name: /Find routes/ }).click();

  await expect(page.getByText("Test Road")).toBeVisible();
  await expect(page.getByText(/18 min/)).toBeVisible();
});
