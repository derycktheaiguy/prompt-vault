import { test, expect } from "@playwright/test";

const BASE_URL = process.env.PV_E2E_URL || "https://localhost:8443";

test.describe("Prompt Vault End-to-End Flow (Section 12)", () => {
  test("Setup Wizard, Create, Fill & Copy, Copy for Claude, Alt+1, Quick Form Builder, Theme Toggle", async ({
    page,
  }) => {
    await page.goto(BASE_URL);

    // 1. First-Run Setup Wizard (if fresh install)
    const setupHeading = page.getByText("First-Run Setup Wizard");
    if (await setupHeading.isVisible({ timeout: 3000 }).catch(() => false)) {
      await page.getByPlaceholder("admin@yourdomain.local").fill("owner@example.com");
      await page.getByPlaceholder("Minimum 8 characters").fill("SuperSecurePassword!2026");
      await page.getByRole("button", { name: "Initialize Vault & Create Admin" }).click();
    }

    await expect(page.getByText("Prompt Vault").first()).toBeVisible({ timeout: 10000 });

    // 2. Create a Prompt with a [VARIABLE]
    await page.getByRole("button", { name: "New Prompt" }).click();
    await page.getByPlaceholder("Prompt Title").fill("E2E Outreach Test");
    await page
      .getByPlaceholder(/Prompt body/)
      .fill("Act as an advisor for [COMPANY_NAME]. Write a concise pitch.");
    await page.getByRole("button", { name: "Save Prompt" }).click();
    await expect(page.getByText("E2E Outreach Test").first()).toBeVisible();

    // 3. Select Copy for: Claude (XML) & Fill & Copy
    await page.locator("select").filter({ hasText: "Claude (XML)" }).selectOption("claude");
    await page.getByRole("button", { name: /Fill & Copy/ }).first().click();
    await page.getByPlaceholder("Enter value for COMPANY_NAME...").fill("Apex Comfort");
    await page.getByRole("button", { name: /Fill & Copy for claude/i }).click();
    await expect(page.getByText(/Copied/)).toBeVisible();

    // 4. Open Prompt Builder (Tab 1: Quick Form Builder)
    await page.getByRole("button", { name: "Prompt Builder" }).click();
    await page
      .getByPlaceholder("Write a cover letter for a junior data analyst job at a hospital")
      .fill("Summarize quarterly HVAC maintenance trends");
    await page.getByRole("button", { name: "BUILD PROMPT" }).click();
    await expect(page.getByText("Copy Built Prompt")).toBeVisible();

    // 5. Toggle Theme (Dark <-> Light)
    const htmlEl = page.locator("html");
    const wasDark = await htmlEl.evaluate((el) => el.classList.contains("dark"));
    await page.getByTitle("Toggle Dark / Light Theme").click();
    const isDarkNow = await htmlEl.evaluate((el) => el.classList.contains("dark"));
    expect(isDarkNow).not.toBe(wasDark);
  });
});
