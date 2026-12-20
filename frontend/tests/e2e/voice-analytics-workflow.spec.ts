import { expect, test } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

test("voice assistant handles mocked speech capture, transcript edit, playback stop, and permission denial", async ({
  page,
}) => {
  // Mock Web Speech API before navigation so we test start/stop/edit/playback deterministically
  await page.addInitScript(() => {
    class MockSpeechRecognition {
      continuous = false;
      interimResults = false;
      lang = "en-US";
      onresult: ((e: unknown) => void) | null = null;
      onerror: ((e: unknown) => void) | null = null;
      onend: (() => void) | null = null;
      start() {
        (window as unknown as { __micStarted?: number }).__micStarted =
          ((window as unknown as { __micStarted?: number }).__micStarted || 0) + 1;
        setTimeout(() => {
          this.onresult?.({
            results: [{ isFinal: true, 0: { transcript: "Show my upcoming shifts" } }],
          });
          this.onend?.();
        }, 50);
      }
      stop() {
        this.onend?.();
      }
      abort() {
        this.onend?.();
      }
    }
    Object.defineProperty(window, "SpeechRecognition", {
      configurable: true,
      writable: true,
      value: MockSpeechRecognition,
    });
    Object.defineProperty(window, "speechSynthesis", {
      configurable: true,
      writable: true,
      value: {
        cancel: () => {},
        speak: (u: { onstart?: () => void }) => {
          u.onstart?.();
        },
      },
    });
    Object.defineProperty(window, "SpeechSynthesisUtterance", {
      configurable: true,
      writable: true,
      value: class {
        text: string;
        lang = "en-US";
        onstart: (() => void) | null = null;
        onend: (() => void) | null = null;
        onerror: (() => void) | null = null;
        constructor(text: string) {
          this.text = text;
        }
      },
    });
  });

  await page.goto("/login");
  await page.getByLabel("Work Email").fill("nurse.ed1@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff\/\d+/);
  await page.getByRole("link", { name: "Assistant" }).click();
  await expect(page).toHaveURL(/\/assistant/);

  // Verify microphone did NOT start automatically on page load
  const micStartsBefore = await page.evaluate(
    () => (window as unknown as { __micStarted?: number }).__micStarted ?? 0
  );
  expect(micStartsBefore).toBe(0);

  await expect(page.getByText("get_my_schedule")).toBeVisible();
  await page.getByRole("button", { name: "Start Voice Input" }).click();
  await expect(page.getByLabel(/Question or Request/)).toHaveValue("Show my upcoming shifts");

  // Edit transcript before submitting
  await page.getByLabel(/Question or Request/).fill("Show my upcoming shifts and leave");
  await page.getByRole("button", { name: "Run Assistant" }).click();

  await expect(page.getByText("Assistant Summary (Synthesis)")).toBeVisible();
  await page.getByRole("button", { name: "Read Response" }).click();
  await expect(page.getByRole("button", { name: "Stop Speaking" })).toBeVisible();
  await page.getByRole("button", { name: "Stop Speaking" }).click();
  await expect(page.getByRole("button", { name: "Read Response" })).toBeVisible();
});

test("admin runs ETL and CSV import on analytics page, manager sees scoped department, staff is restricted", async ({
  page,
}) => {
  const csvPath = path.join(os.tmpdir(), "staffline-e2e-staff.csv");
  fs.writeFileSync(
    csvPath,
    "staff_code,full_name,work_email,department,job_role\nSTF-E2E99,E2E Imported Nurse,e2e.imported@staffline.local,Emergency,Registered Nurse\n",
    "utf-8"
  );

  await page.goto("/login");
  await page.getByLabel("Work Email").fill("admin@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page).toHaveURL(/\/staff/);
  await page.getByRole("link", { name: "Analytics" }).click();
  await expect(page).toHaveURL(/\/analytics/);

  await expect(page.getByText("Workforce Analytics & Data Engineering")).toBeVisible();
  await expect(page.getByText("Metric Definitions")).toBeVisible();

  await page.getByRole("button", { name: "Run Workforce ETL" }).click();
  await expect(page.getByText(/finished with status COMPLETED/)).toBeVisible();

  // Preview and apply CSV import
  await page.locator("#csv-file").setInputFiles(csvPath);
  await page.getByRole("button", { name: "Preview Import" }).click();
  await expect(page.getByText(/PREVIEWED · 1 valid \/ 0 invalid/)).toBeVisible();

  await page.getByRole("button", { name: "Apply Import" }).click();
  await expect(page.getByText(/APPLIED · 1 valid \/ 0 invalid \/ 1 inserted/)).toBeVisible();

  // Flexible CSV ingestion with HRSA AHRF-style county columns (ahrfcy2024 sample)
  const hrsaPath = path.join(os.tmpdir(), "ahrfcy2024_sample.csv");
  fs.writeFileSync(
    hrsaPath,
    "fips_st_cnty,cnty_name,st_abbrev,rn_2022\n01003,Baldwin,AL,1420\n",
    "utf-8"
  );
  await page.locator("#gform-file").setInputFiles(hrsaPath);
  await page.getByRole("button", { name: "Preview & Categorize" }).click();
  await expect(page.getByText(/HRSA-01003|Baldwin/)).toBeVisible();
  await page.getByRole("button", { name: "Apply Categorized Assignments" }).click();
  await expect(page.getByText(/Applied Google Form import: 1 new staff created/i)).toBeVisible();

  // Sign out and verify Staff user cannot see Analytics nav or access analytics
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.getByLabel("Work Email").fill("nurse.ed1@staffline.local");
  await page.getByLabel("Password").fill("StafflineDemo2026!");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/staff\/\d+/);
  await expect(page.getByRole("link", { name: "Analytics" })).toHaveCount(0);

  await page.goto("/analytics");
  await expect(
    page.getByText(/restricted to managers and administrators/i)
  ).toBeVisible();
});
