import { expect, test } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

test("admin registers and uploads policy version, staff searches and receives grounded citation", async ({
  page,
}) => {
  const policyFile = path.join(os.tmpdir(), "staffline-e2e-policy.txt");
  fs.writeFileSync(
    policyFile,
    "# Section 1: Isolation Gown Protocol\nAll clinical staff entering airborne isolation rooms must wear fit-tested N95 respirators and fluid-resistant gowns.\n",
    "utf-8"
  );

  // 1. Admin signs in and registers a new policy + uploads a version
  await page.goto("/login");
  await page.getByLabel("Work Email").fill("admin@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff/);
  await page.getByRole("link", { name: "Policies" }).click();
  await expect(page).toHaveURL(/\/policies/);

  await page.getByRole("button", { name: "Register Policy" }).click();
  await page.getByLabel("Policy Code").fill("POL-E2E-N95");
  await page.getByLabel("Title").fill("Airborne Isolation N95 Policy");
  await page.getByLabel("Category").fill("Infection Control");
  await page.getByLabel("Description").fill("E2E test policy for airborne isolation.");
  await page.getByRole("button", { name: "Save Policy" }).click();

  await expect(page.getByText("Policy document registered.")).toBeVisible();

  const policyCard = page
    .locator("div.p-5")
    .filter({ hasText: "POL-E2E-N95" })
    .first();
  await expect(policyCard).toBeVisible();
  await policyCard.locator('input[type="file"]').setInputFiles(policyFile);

  await expect(page.getByText(/Uploaded version v1 \(READY/)).toBeVisible();

  // 2. Sign out and sign in as Staff
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.getByLabel("Work Email").fill("nurse.ed1@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff\/\d+/);
  await page.getByRole("link", { name: "Policies" }).click();
  await expect(page).toHaveURL(/\/policies/);

  // 3. Staff searches policy and receives grounded answer + citation
  await page
    .getByPlaceholder(/When should healthcare staff/i)
    .fill("What respirator is required for airborne isolation rooms?");
  await page.getByRole("button", { name: "Search Policies" }).click();

  await expect(page.getByText("ANSWERED")).toBeVisible();
  await expect(page.getByText("Mode: deterministic_grounded")).toBeVisible();
  await expect(page.getByText(/POL-E2E-N95 — Airborne Isolation N95 Policy/)).toBeVisible();

  // 4. Staff does NOT see admin controls or manager-only policy
  await expect(page.getByRole("button", { name: "Register Policy" })).toHaveCount(0);
  await expect(page.getByText("POL-MGR-AUDIT-SOP")).toHaveCount(0);

  // 5. Unsupported question yields INSUFFICIENT EVIDENCE state
  await page
    .getByPlaceholder(/When should healthcare staff/i)
    .fill("What is the reimbursement rate for helicopter fuel?");
  await page.getByRole("button", { name: "Search Policies" }).click();
  await expect(page.getByText("INSUFFICIENT EVIDENCE")).toBeVisible();
});
