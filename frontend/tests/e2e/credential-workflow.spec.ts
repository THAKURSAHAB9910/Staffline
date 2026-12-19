import { expect, test } from "@playwright/test";
import path from "node:path";
import fs from "node:fs";
import os from "node:os";

test("staff submits credential with evidence and manager reviews and verifies it", async ({
  page,
}) => {
  const tempFile = path.join(os.tmpdir(), "staffline-e2e-acls.txt");
  fs.writeFileSync(tempFile, "SYNTHETIC E2E ACLS EVIDENCE", "utf-8");

  // 1. Staff logs in
  await page.goto("/login");
  await page.getByLabel("Work Email").fill("nurse.ed1@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff\/\d+/);
  await expect(page.getByText("Credential Readiness Overview")).toBeVisible();
  await expect(page.getByText("ACTION REQUIRED")).toBeVisible();

  // 2. Staff submits ACLS credential with evidence
  await page.getByLabel("Credential Type").selectOption({ label: "Advanced Cardiac Life Support (ACLS) (ACLS_CERT)" });
  await page.getByLabel("Issue Date").fill("2026-12-01");
  await page.getByLabel("Source Document (PDF, PNG, JPG, TXT)").setInputFiles(tempFile);
  await page.getByLabel("Notes").fill("E2E verification submission");
  await page.getByRole("button", { name: "Submit Credential" }).click();

  await expect(page.getByText("Credential submitted for review.")).toBeVisible();
  await expect(page.getByText("E2E verification submission")).toBeVisible();

  // 3. Sign out and sign in as ED Manager
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.getByLabel("Work Email").fill("manager.ed@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff/);
  await page.getByRole("link", { name: "Review Queue" }).click();
  await expect(page).toHaveURL(/\/reviews/);

  // 4. Manager begins review and verifies the ACLS submission
  const aclsCard = page
    .locator("div.p-5")
    .filter({ hasText: "Advanced Cardiac Life Support (ACLS)" })
    .filter({ hasText: "Synthetic Nurse One (Demo)" })
    .first();
  await expect(aclsCard).toBeVisible();

  await aclsCard.getByRole("button", { name: "Begin Review" }).click();
  await expect(aclsCard.getByText("UNDER REVIEW")).toBeVisible();

  await aclsCard.getByRole("button", { name: "Verify" }).click();
  await expect(aclsCard).toHaveCount(0);

  // 5. Verify audit trail records the verification
  await page.getByRole("link", { name: "Audit Trail" }).click();
  await expect(page).toHaveURL(/\/audit/);
  await expect(page.getByText("CREDENTIAL_VERIFIED").first()).toBeVisible();
});
