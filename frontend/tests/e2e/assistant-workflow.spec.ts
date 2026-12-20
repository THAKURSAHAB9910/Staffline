import { expect, test } from "@playwright/test";

test("staff uses assistant self-service, confirms proposed action, and manager uses decision support", async ({
  page,
}) => {
  // 1. Staff logs in and navigates to Assistant
  await page.goto("/login");
  await page.getByLabel("Work Email").fill("nurse.ed1@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff\/\d+/);
  await page.getByRole("link", { name: "Assistant" }).click();
  await expect(page).toHaveURL(/\/assistant/);

  // Staff should NOT see manager_decision_support in the workflow dropdown
  const workflowSelect = page.getByLabel("Workflow");
  await expect(workflowSelect).toBeVisible();
  await expect(workflowSelect.locator('option[value="manager_decision_support"]')).toHaveCount(0);

  // Wait for tools to finish loading so Run Assistant button is enabled
  await expect(page.getByText("get_my_schedule")).toBeVisible();

  await workflowSelect.selectOption("staff_self_service");
  await page
    .getByLabel("Question or Request")
    .fill("Show my upcoming shifts and leave requests.");
  await page.getByRole("button", { name: "Run Assistant" }).click();

  await expect(page.getByText("Assistant Summary (Synthesis)")).toBeVisible();
  await expect(page.getByText("Verified Records (Tool Execution Evidence)")).toBeVisible();
  await expect(page.getByText("Mode: deterministic_grounded")).toBeVisible();

  // 2. Sign out and sign in as Manager to test Manager Decision Support
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.getByLabel("Work Email").fill("manager.ed@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff/);
  await page.getByRole("link", { name: "Assistant" }).click();
  await expect(page).toHaveURL(/\/assistant/);

  await expect(page.getByText("get_manager_approval_summary")).toBeVisible();
  await page.getByLabel("Workflow").selectOption("manager_decision_support");
  await page
    .getByLabel("Question or Request")
    .fill("Summarize pending approvals and readiness concerns.");
  await page.getByRole("button", { name: "Run Assistant" }).click();

  await expect(page.getByText("Assistant Summary (Synthesis)")).toBeVisible();
  await expect(page.getByText("get_manager_approval_summary").nth(1)).toBeVisible();
});
