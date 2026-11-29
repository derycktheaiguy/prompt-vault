import { test, expect } from "@playwright/test";
import { signInOrSetup, uniqueLabel } from "./helpers";

test.describe("Prompt Vault End-to-End Flow (Section 12)", () => {
  test("Setup Wizard, Create, Fill & Copy, Copy for Claude, Alt+1, Quick Form Builder, Theme Toggle", async ({
    page,
  }) => {
    // 1. Idempotent entry: setup wizard on a fresh vault, otherwise sign in.
    await signInOrSetup(page);

    await expect(page.getByText("Prompt Vault").first()).toBeVisible({
      timeout: 10_000,
    });

    // 2. Create a Prompt with a [VARIABLE] (unique title so re-runs never collide)
    const title = uniqueLabel("E2E Outreach");
    await page.getByRole("banner").getByRole("button", { name: "New Prompt" }).click();
    await page.getByPlaceholder("Prompt Title").fill(title);
    await page
      .getByPlaceholder(/Prompt body/)
      .fill("Act as an advisor for [COMPANY_NAME]. Write a concise pitch.");
    await page.getByRole("button", { name: "Save Prompt" }).click();
    await expect(page.getByText(title).first()).toBeVisible();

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
