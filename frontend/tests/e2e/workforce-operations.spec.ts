import { expect, test } from "@playwright/test";

test("workforce scheduling, shift change, leave, timesheet, approvals, and notifications E2E", async ({
  page,
}) => {
  // 1. Staff signs in, checks dashboard & seeded shift, submits timesheet & shift change
  await page.goto("/login");
  await page.getByLabel("Work Email").fill("nurse.ed1@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff\/\d+/);
  await page.getByRole("link", { name: "Dashboard" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByText("My Operational Summary")).toBeVisible();

  // Go to Schedule -> open first shift (prior shift) and submit timesheet
  await page.getByRole("link", { name: "Schedule" }).click();
  await expect(page).toHaveURL(/\/schedule/);
  await page.getByRole("link", { name: "Open" }).first().click();
  await expect(page).toHaveURL(/\/schedule\/\d+/);

  await page.getByRole("button", { name: "Submit Timesheet" }).click();
  await expect(page.getByText("Timesheet submitted for review.")).toBeVisible();

  // Submit shift change request on the same shift
  await page.getByLabel("Reason").fill("E2E shift swap request");
  await page.getByRole("button", { name: "Submit Shift Change" }).click();
  await expect(page.getByText("Shift-change request submitted for manager review.")).toBeVisible();

  // Submit leave request
  await page.getByRole("link", { name: "Leave" }).click();
  await expect(page).toHaveURL(/\/leave/);
  await page.getByLabel("Start Date").fill("2027-02-10");
  await page.getByLabel("End Date").fill("2027-02-11");
  await page.getByLabel("Reason").fill("E2E planned annual leave");
  await page.getByRole("button", { name: "Submit Leave Request" }).click();
  await expect(page.getByText("Leave application submitted for review.")).toBeVisible();

  // 2. Sign out and sign in as ED Manager -> approve in Approvals queue
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.getByLabel("Work Email").fill("manager.ed@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await page.getByRole("link", { name: "Approvals" }).click();
  await expect(page).toHaveURL(/\/approvals/);
  await expect(page.getByText("E2E shift swap request")).toBeVisible();
  await expect(page.getByText("E2E planned annual leave")).toBeVisible();

  // Approve shift change, leave, and timesheet
  const approveButtons = page.getByRole("button", { name: "Approve" });
  const count = await approveButtons.count();
  expect(count).toBeGreaterThanOrEqual(3);
  for (let i = 0; i < count; i++) {
    await page.getByRole("button", { name: "Approve" }).first().click();
  }

  // 3. Sign back in as Staff -> verify notifications reflect actual events
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByLabel("Work Email").fill("nurse.ed1@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await page.getByRole("link", { name: "Notifications" }).click();
  await expect(page).toHaveURL(/\/notifications/);
  await expect(page.getByText(/approved/i).first()).toBeVisible();
});
