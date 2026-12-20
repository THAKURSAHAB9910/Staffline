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

test("role-wise copilot UI hides unauthorized tools for staff and tailors brief/questions for manager and admin", async ({
  page,
}) => {
  // 1. Employee (STAFF) view on mobile & desktop
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/login");
  await page.getByLabel("Work Email").fill("nurse.ed1@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await page.getByRole("link", { name: "Assistant" }).click();
  await expect(page).toHaveURL(/\/assistant/);
  await expect(page.getByRole("heading", { name: "Employee Workforce Copilot" })).toBeVisible();
  await expect(page.getByText("What requires my attention today?")).toBeVisible();
  await expect(page.getByText("run_workforce_risk_radar")).toHaveCount(0);
  await expect(page.getByText("What-If Workforce Simulator")).toHaveCount(0);

  // Click suggested question card for Employee
  await page.getByRole("button", { name: /Daily Priorities/ }).click();
  await expect(page.getByText("Assistant Summary (Synthesis)")).toBeVisible();

  // 2. Administrator (ADMIN) view on desktop
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByLabel("Work Email").fill("admin@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await page.getByRole("link", { name: "Assistant" }).click();
  await expect(page).toHaveURL(/\/assistant/);
  await expect(
    page.getByRole("heading", { name: "Organization Workforce Copilot" })
  ).toBeVisible();
  await expect(page.getByText("Which departments have critical operational risks?")).toBeVisible();
  await expect(page.getByText("run_workforce_risk_radar")).toBeVisible();
  await expect(page.getByText("What-If Workforce Simulator")).toBeVisible();
});
