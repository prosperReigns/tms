import { expect, test } from "@playwright/test";
import { mockDashboardApi, testUser } from "./helpers";

test("staff can enter credentials and sign in", async ({ page }) => {
  await mockDashboardApi(page);
  await page.goto("/");

  await page.getByRole("button", { name: "Staff sign in" }).first().click();
  await expect(page.getByRole("heading", { name: "Staff sign in" })).toBeVisible();

  await page.getByLabel("Email address").fill(testUser.email);
  await page.getByLabel("Password").fill("Test-password-Only-123!");
  await expect(page.getByLabel("Email address")).toHaveValue(testUser.email);
  await expect(page.getByLabel("Password")).toHaveValue("Test-password-Only-123!");

  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Signed in successfully.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Staff sign in" })).toHaveCount(0);
  await expect(page.evaluate(() => sessionStorage.getItem("urbanflow_token"))).resolves.toBe("e2e-test-token");
});

test("staff login displays an authentication error for invalid credentials", async ({ page }) => {
  await mockDashboardApi(page, 401);
  await page.goto("/");

  await page.getByRole("button", { name: "Staff sign in" }).first().click();
  await page.getByLabel("Email address").fill("unknown@example.test");
  await page.getByLabel("Password").fill("wrong-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByText("Incorrect email or password")).toBeVisible();
  await expect(page.evaluate(() => sessionStorage.getItem("urbanflow_token"))).resolves.toBeNull();
});
