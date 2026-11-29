import { test, expect } from "@playwright/test";
import {
  api,
  createPrompt,
  deletePrompt,
  expectNoHorizontalOverflow,
  gotoNav,
  signInOrSetup,
  uniqueLabel,
} from "./helpers";

/** Open a prompt by its unique title from the middle list pane. */
async function openPromptFromList(page: any, title: string): Promise<void> {
  const listTitle = page.getByRole("heading", { name: title, exact: true, level: 4 });
  const row = page
    .locator("div.divide-y > div")
    .filter({ has: listTitle })
    .first();
  await expect(row).toBeVisible();
  await listTitle.click();
  await expect(
    page.getByRole("heading", { name: title, exact: true, level: 2 })
  ).toBeVisible();
}

test.describe("Selection resets (AC6)", () => {
  test("nav change clears the selected prompt and shows the 'Select a prompt' empty state", async ({
    page,
  }) => {
    await signInOrSetup(page);
    const title = uniqueLabel("Nav Reset Fixture");
    const prompt = await createPrompt(page, { title, rating: 5 });

    try {
      await gotoNav(page, /All Prompts/);
      await openPromptFromList(page, title);
      await expect(page.getByRole("heading", { name: title, level: 2 })).toBeVisible();

      // Changing nav must clear the selection...
      await gotoNav(page, /Favorites/);

      // ...and the detail pane must show the designed empty state, not stale content.
      await expect(
        page.getByRole("heading", { name: "Select a prompt", exact: true })
      ).toBeVisible();
      await expect(page.getByRole("heading", { name: title, level: 2 })).toHaveCount(0);
    } finally {
      await deletePrompt(page, prompt.id);
    }
  });
});

test.describe("Ratings (AC10)", () => {
  test("4 stars updates the detail to 4/5 and the list row to 4", async ({ page }) => {
    await signInOrSetup(page);
    const title = uniqueLabel("Rating Fixture");
    const prompt = await createPrompt(page, { title, works_best_on: "claude" });

    try {
      await gotoNav(page, /All Prompts/);
      await openPromptFromList(page, title);

      await expect(page.getByText("Not rated", { exact: true })).toBeVisible();
      await page.getByRole("button", { name: "Rate 4 of 5" }).click();

      // Detail reflects the new rating...
      await expect(page.getByText("4/5", { exact: true })).toBeVisible();
      await expect(page.getByRole("button", { name: "Rate 4 of 5" })).toHaveAttribute(
        "aria-pressed",
        "true"
      );
      await expect(page.getByRole("button", { name: "Rate 5 of 5" })).toHaveAttribute(
        "aria-pressed",
        "false"
      );

      // ...the list row reflects it too...
      const row = page
        .locator("div.divide-y > div")
        .filter({ has: page.getByRole("heading", { name: title, exact: true, level: 4 }) })
        .first();
      await expect(row.getByText("4", { exact: true })).toBeVisible();

      // ...and the PATCH persisted server-side.
      const persisted = await api(page, `/api/prompts/${prompt.id}`);
      expect(persisted.rating).toBe(4);
    } finally {
      await deletePrompt(page, prompt.id);
    }
  });
});

test.describe("Chains (AC5)", () => {
  test("create a 2-step chain with a handoff note, then run/copy it", async ({ page }) => {
    await signInOrSetup(page);
    const stamp = uniqueLabel("Chain Fixture");
    const title1 = `${stamp} Alpha`;
    const title2 = `${stamp} Beta`;
    const handoff1 = `Pass the ${stamp} draft from step one into step two.`;
    const handoff2 = "Use the polished output as the final deliverable.";
    const chainName = uniqueLabel("E2E Chain");

    const p1 = await createPrompt(page, { title: title1, body: "First step body." });
    const p2 = await createPrompt(page, { title: title2, body: "Second step body." });
    // These prompts are referenced by a chain (no delete endpoint for chains),
    // so leave them in place; the DB is disposable and titles are unique.

    await gotoNav(page, /Lego Brick Chains/);
    await page.getByRole("button", { name: "New Chain", exact: true }).click();
    await expect(page.getByRole("heading", { name: "New Chain", exact: true })).toBeVisible();

    await page.getByPlaceholder("e.g. SEO article pipeline").fill(chainName);
    await page
      .getByPlaceholder("What this chain produces, and how the steps connect.")
      .fill("Fixture chain for the Playwright suite.");

    const step1 = page.getByLabel("Prompt for step 1");
    const step2 = page.getByLabel("Prompt for step 2");
    // The modal fetches the library asynchronously; wait for our options.
    await expect(step1.locator(`option[value="${p1.id}"]`)).toHaveCount(1);
    await expect(step2.locator(`option[value="${p2.id}"]`)).toHaveCount(1);

    await step1.selectOption(p1.id);
    await page.getByPlaceholder(/Handoff note/).nth(0).fill(handoff1);
    await step2.selectOption(p2.id);
    await page.getByPlaceholder(/Handoff note/).nth(1).fill(handoff2);

    await page.getByRole("button", { name: "Create Chain", exact: true }).click();
    await expect(page.getByText(new RegExp(`Chain "${chainName}" created`))).toBeVisible({
      timeout: 15_000,
    });

    // The new chain renders with both ordered steps and both handoff notes.
    const card = page
      .locator("div.rounded-xl.border")
      .filter({ has: page.getByRole("heading", { name: chainName, exact: true }) })
      .first();
    await expect(card).toBeVisible();
    await expect(card.getByText("Step 1", { exact: true })).toBeVisible();
    await expect(card.getByText("Step 2", { exact: true })).toBeVisible();
    await expect(card.getByText(title1, { exact: true })).toBeVisible();
    await expect(card.getByText(title2, { exact: true })).toBeVisible();
    await expect(card.getByText(`Handoff: ${handoff1}`, { exact: true })).toBeVisible();
    await expect(card.getByText(`Handoff: ${handoff2}`, { exact: true })).toBeVisible();

    // Run it once: "Copy Entire Chain" calls POST /api/chains/{id}/copy and writes
    // the combined steps to the clipboard.
    const copyResponse = page.waitForResponse(
      (r) =>
        r.request().method() === "POST" &&
        /\/api\/chains\/[^/]+\/copy$/.test(new URL(r.url()).pathname)
    );
    await card.getByRole("button", { name: /Copy Entire Chain/ }).click();

    const resp = await copyResponse;
    expect(resp.ok()).toBeTruthy();
    const payload = await resp.json();
    expect(payload.step_count).toBe(2);
    expect(payload.text).toContain(title1);
    expect(payload.text).toContain(title2);
    expect(payload.text).toContain(handoff1);

    await expect(
      page.getByText(new RegExp(`Copied all 2 steps of "${chainName}"`))
    ).toBeVisible();
    await expect
      .poll(async () => page.evaluate(() => navigator.clipboard.readText()), {
        timeout: 5_000,
      })
      .toContain(title1);
  });
});

test.describe("Settings (AC9)", () => {
  test("Local Only is a role=switch that toggles aria-checked, and restores its original state", async ({
    page,
  }) => {
    await signInOrSetup(page);
    await gotoNav(page, /Providers & Security/);
    await expect(
      page.getByRole("heading", { name: "Providers & Security", exact: true })
    ).toBeVisible();

    const localOnly = page.getByRole("switch", { name: "Local Only Mode" });
    await expect(localOnly).toBeVisible();

    const original = (await localOnly.getAttribute("aria-checked")) === "true";
    const flipped = !original;

    try {
      await localOnly.click();
      await expect(localOnly).toHaveAttribute("aria-checked", String(flipped), {
        timeout: 10_000,
      });
    } finally {
      // Always leave the vault's global setting exactly as it was found.
      const current = (await localOnly.getAttribute("aria-checked")) === "true";
      if (current !== original) {
        await localOnly.click();
        await expect(localOnly).toHaveAttribute("aria-checked", String(original), {
          timeout: 10_000,
        });
      }
    }
  });
});

test.describe("PWA (AC4)", () => {
  test("manifest resolves, /sw.js serves, and navigator.serviceWorker.ready resolves", async ({
    page,
  }) => {
    await page.goto("/");
    const origin = new URL(page.url()).origin;

    // The manifest link is present and resolves to a valid, installable manifest.
    const manifestHref = await page.locator('link[rel="manifest"]').getAttribute("href");
    expect(manifestHref).toBe("/manifest.json");

    const manifestRes = await page.request.get(origin + manifestHref);
    expect(manifestRes.status()).toBe(200);
    const manifest: any = await manifestRes.json();
    expect(manifest.id).toBe("/");
    expect(manifest.scope).toBe("/");
    expect(manifest.start_url).toBe("/");
    const sizes = manifest.icons.map((i: any) => i.sizes);
    expect(sizes).toContain("192x192");
    expect(sizes).toContain("512x512");
    expect(
      manifest.icons.some((i: any) => i.purpose === "maskable" && i.sizes === "512x512")
    ).toBe(true);

    // The network-only service worker script is served from the app origin.
    const swRes = await page.request.get(origin + "/sw.js");
    expect(swRes.status()).toBe(200);

    // Registration runs on window load. `--ignore-certificate-errors` (set on the
    // launch options) is required so the worker can install against the local
    // Caddy cert. We assert readiness, not an install prompt.
    const ready = await page.evaluate(async () => {
      if (!("serviceWorker" in navigator)) {
        return { ok: false, reason: "unsupported" };
      }
      return await Promise.race([
        navigator.serviceWorker.ready.then((reg) => ({
          ok: true,
          state: reg.active?.state ?? null,
          scriptURL: reg.active?.scriptURL ?? null,
        })),
        new Promise((resolve) =>
          setTimeout(() => resolve({ ok: false, reason: "timeout" }), 15_000)
        ) as Promise<{ ok: boolean; reason: string }>,
      ]);
    });

    expect(ready.ok, `service worker not ready: ${JSON.stringify(ready)}`).toBe(true);
    expect((ready as any).state).toBe("activated");
    expect((ready as any).scriptURL).toContain("/sw.js");
  });
});

test.describe("Mobile 390x844 (AC1)", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("no horizontal overflow; drawer opens, closes, and closes on nav selection", async ({
    page,
  }) => {
    await signInOrSetup(page);
    const title = uniqueLabel("Mobile Drawer Fixture");
    const prompt = await createPrompt(page, { title });
    const backdrop = page.locator('div.fixed.inset-0[aria-hidden="true"]');
    const aside = page.locator("aside");

    try {
      await expectNoHorizontalOverflow(page);

      await page.getByRole("button", { name: "Open navigation" }).click();
      await expect(backdrop).toBeVisible();
      await expect
        .poll(async () => (await aside.boundingBox())?.x ?? -1)
        .toBeGreaterThanOrEqual(0);

      // Close with the X, and confirm the drawer is moved off-screen.
      await page.getByRole("button", { name: "Close navigation" }).click();
      await expect(backdrop).toHaveCount(0);
      await expect
        .poll(async () => (await aside.boundingBox())?.x ?? 0)
        .toBeLessThan(0);

      // Re-open and close by choosing a nav item.
      await page.getByRole("button", { name: "Open navigation" }).click();
      await expect(backdrop).toBeVisible();
      await page.getByRole("button", { name: /All Prompts/ }).click();
      await expect(backdrop).toHaveCount(0);
      await expect
        .poll(async () => (await aside.boundingBox())?.x ?? 0)
        .toBeLessThan(0);

      // The list rendered after the nav selection includes the fixture.
      await expect(
        page.getByRole("heading", { name: title, exact: true, level: 4 })
      ).toBeVisible();
      await expectNoHorizontalOverflow(page);
    } finally {
      await deletePrompt(page, prompt.id);
    }
  });

  test("prompt list -> detail -> back returns to the list", async ({ page }) => {
    await signInOrSetup(page);
    const title = uniqueLabel("Mobile Pane Fixture");
    const prompt = await createPrompt(page, { title });

    try {
      await page.getByRole("button", { name: "Open navigation" }).click();
      await page.getByRole("button", { name: /All Prompts/ }).click();

      const listTitle = page.getByRole("heading", { name: title, exact: true, level: 4 });
      const detailTitle = page.getByRole("heading", { name: title, exact: true, level: 2 });

      // List pane first; the detail pane is not exposed while nothing is selected.
      await expect(listTitle).toBeVisible();
      await expect(detailTitle).toHaveCount(0);
      await expectNoHorizontalOverflow(page);

      // Select -> detail becomes the full-width pane with a visible back button.
      await listTitle.click();
      await expect(detailTitle).toBeVisible();
      await expect(listTitle).toHaveCount(0);
      await expect(page.getByRole("button", { name: /Back to list/ })).toBeVisible();
      await expectNoHorizontalOverflow(page);

      // Back -> list returns.
      await page.getByRole("button", { name: /Back to list/ }).click();
      await expect(listTitle).toBeVisible();
      await expect(detailTitle).toHaveCount(0);
    } finally {
      await deletePrompt(page, prompt.id);
    }
  });
});
