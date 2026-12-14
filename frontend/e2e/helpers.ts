import { Page } from "@playwright/test";

export const testUser = {
  id: "00000000-0000-4000-8000-000000000001",
  email: "operator@example.test",
  full_name: "UrbanFlow Test Operator",
  role: "operator",
  is_active: true,
  created_at: "2026-12-14T00:00:00Z",
};

export async function mockDashboardApi(page: Page, loginStatus = 200) {
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;

    if (path.endsWith("/auth/login") && request.method() === "POST") {
      if (loginStatus !== 200) {
        await route.fulfill({
          status: loginStatus,
          contentType: "application/json",
          body: JSON.stringify({ detail: "Incorrect email or password" }),
        });
        return;
      }
      await route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          access_token: "e2e-test-token",
          token_type: "bearer",
          expires_in: 1800,
          user: testUser,
        }),
      });
      return;
    }

    if (path.endsWith("/auth/me")) {
      await route.fulfill({ contentType: "application/json", body: JSON.stringify(testUser) });
      return;
    }
    if (path.endsWith("/traffic/summary")) {
      await route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          monitored_segments: 0,
          conditions: { free_flow: 0, moderate: 0, heavy: 0, severe: 0, unknown: 0 },
          segments: [],
        }),
      });
      return;
    }
    if (path.endsWith("/segments/map") || path.endsWith("/incidents/map")) {
      await route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({ type: "FeatureCollection", features: [] }),
      });
      return;
    }
    if (path.endsWith("/traffic/flow-analytics")) {
      await route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          generated_at: "2026-12-14T00:00:00Z",
          total_vehicle_crossings: 0,
          period: { since: "2026-12-13T00:00:00Z", until: "2026-12-14T00:00:00Z", bucket_minutes: 15 },
          timeseries: [], segments: [], direction_totals: {}, anomalies: [],
          data_quality: { buckets_with_data: 0, buckets_without_data: 0, segment_direction_buckets: {}, historical_baseline_days: 28 },
          congestion_assessment: "not_assessed",
          congestion_note: "Test fixture",
        }),
      });
      return;
    }
    if (path.endsWith("/traffic/congestion")) {
      await route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          generated_at: "2026-12-14T00:00:00Z",
          summary: { assessed_segments: 0, insufficient_data: 0, not_calibrated: 0, congested_segments: 0 },
          segments: [],
        }),
      });
      return;
    }
    if (path.endsWith("/traffic/predictions")) {
      await route.fulfill({
        contentType: "application/json",
        body: JSON.stringify({
          generated_at: "2026-12-14T00:00:00Z",
          horizon_minutes: 30,
          predictions: [],
          method: "test fixture",
        }),
      });
      return;
    }

    await route.fulfill({ contentType: "application/json", body: JSON.stringify([]) });
  });
}
