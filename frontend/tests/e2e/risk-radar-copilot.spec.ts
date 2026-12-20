import { expect, test } from "@playwright/test";

test("manager views Risk Radar on dashboard, Daily Brief in Copilot, and runs What-If simulation", async ({
  page,
}) => {
  await page.goto("/login");
  await page.getByLabel("Work Email").fill("manager.ed@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff/);
  await page.getByRole("link", { name: "Dashboard" }).click();
  await expect(page).toHaveURL(/\/dashboard/);

  await expect(page.getByText(/Workforce Risk Radar & Readiness/)).toBeVisible();
  await page.getByRole("link", { name: /Open Workforce Copilot/i }).click();
  await expect(page).toHaveURL(/\/assistant/);

  await expect(page.getByText("Staffline Workforce Copilot")).toBeVisible();
  await expect(page.getByText(/Daily Workforce Brief/)).toBeVisible();

  await page.getByRole("button", { name: "What requires my attention today?" }).click();
  await page.getByRole("button", { name: "Run Assistant" }).click();
  await expect(page.getByText("run_workforce_risk_radar")).toBeVisible();

  await page.getByRole("link", { name: "Analytics" }).click();
  await expect(page).toHaveURL(/\/analytics/);
  await expect(page.getByText("What-If Workforce Simulator")).toBeVisible();
  await page.getByRole("button", { name: "Run Simulation" }).click();
  await expect(page.getByText(/Before Readiness:/)).toBeVisible();
  await expect(page.getByText(/Projected After:/)).toBeVisible();
});
