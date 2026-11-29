import { expect, type Page } from "@playwright/test";

// Credentials shared by the Docker stack and the CI/fresh path.
export const ADMIN_EMAIL = "owner@example.com";
export const ADMIN_PASSWORD = "SuperSecurePassword!2026";

/**
 * A unique, timestamped label so repeated runs never collide on titles and no
 * assertion has to depend on prompt ordering or pre-existing seed data.
 */
export function uniqueLabel(prefix: string): string {
  const stamp = new Date()
    .toISOString()
    .replace(/[-:.TZ]/g, "")
    .slice(0, 14);
  const rand = Math.floor(Math.random() * 10_000)
    .toString()
    .padStart(4, "0");
  return `${prefix} ${stamp}-${rand}`;
}

/**
 * The session/CSRF cookies from the first successful sign-in in this worker.
 * Reusing them keeps the suite under the app's login rate limit; a stale cache
 * simply falls back to the login form below.
 */
let cachedStorageState: any = null;

/**
 * Idempotent entry into the workspace: runs the first-run setup wizard when the
 * vault is empty, otherwise signs in with the same credentials. Safe to call on
 * a fresh stack (setup) and on an already-initialised stack (login).
 */
export async function signInOrSetup(page: Page): Promise<void> {
  const banner = page.getByRole("banner");
  const email = page.getByPlaceholder("admin@example.com");

  if (cachedStorageState) {
    await page.context().addCookies(cachedStorageState.cookies);
    await page.goto("/");
    const signedIn = await banner
      .waitFor({ state: "visible", timeout: 10_000 })
      .then(() => true)
      .catch(() => false);
    if (signedIn) {
      await expect(page.getByPlaceholder(/Search prompts/)).toBeVisible();
      return;
    }
  } else {
    await page.goto("/");
  }

  // No valid session: wait through the "Initializing..." state for the form.
  await expect(email).toBeVisible({ timeout: 20_000 });
  await email.fill(ADMIN_EMAIL);
  await page.getByPlaceholder("Minimum 8 characters").fill(ADMIN_PASSWORD);

  const setupButton = page.getByRole("button", {
    name: "Initialize Vault & Create Admin",
  });
  if (await setupButton.isVisible().catch(() => false)) {
    await setupButton.click();
  } else {
    await page.getByRole("button", { name: "Sign In" }).click();
  }

  await expect(banner).toBeVisible({ timeout: 20_000 });
  await expect(page.getByPlaceholder(/Search prompts/)).toBeVisible();
  cachedStorageState = await page.context().storageState();
}

/**
 * Calls the app's own JSON API from the authenticated browser context. Reads the
 * CSRF cookie the login/setup response set and replays it as X-CSRF-Token so the
 * request mirrors what `apiFetch` does in the product.
 */
export async function api<T = any>(
  page: Page,
  path: string,
  init: { method?: string; data?: unknown } = {}
): Promise<T> {
  const origin = new URL(page.url()).origin;
  const cookies = await page.context().cookies();
  const csrf = cookies.find((c) => c.name === "pv_csrf")?.value ?? "";
  const method = init.method ?? "GET";
  const headers: Record<string, string> = { "X-CSRF-Token": csrf };
  if (init.data !== undefined) headers["Content-Type"] = "application/json";

  const res = await page.request.fetch(origin + path, {
    method,
    headers,
    data: init.data,
  });
  if (!res.ok()) {
    throw new Error(`${method} ${path} failed: ${res.status()} ${await res.text()}`);
  }
  return (await res.json()) as T;
}

export async function createPrompt(
  page: Page,
  opts: {
    title: string;
    body?: string;
    summary?: string;
    rating?: number;
    works_best_on?: string;
    tags?: string[];
  }
): Promise<any> {
  return api(page, "/api/prompts", {
    method: "POST",
    data: {
      title: opts.title,
      body: opts.body ?? `Plain fixture body for "${opts.title}".`,
      summary: opts.summary ?? "Fixture prompt used by the Playwright suite.",
      status: "active",
      rating: opts.rating ?? 0,
      works_best_on: opts.works_best_on ?? "any",
      tags: opts.tags ?? ["e2e"],
    },
  });
}

/** Best-effort permanent cleanup; never fails a test that already asserted. */
export async function deletePrompt(page: Page, id: string): Promise<void> {
  try {
    await api(page, `/api/prompts/${id}?permanent=true`, { method: "DELETE" });
  } catch {
    // Disposable test data: a failed cleanup must not mask the real assertions.
  }
}

/** Navigate via the visible sidebar/drawer navigation button. */
export async function gotoNav(page: Page, name: RegExp | string): Promise<void> {
  await page.getByRole("button", { name }).first().click();
}

/**
 * Asserts the document does not scroll horizontally. `+1` tolerates sub-pixel
 * rounding between scrollWidth and clientWidth.
 */
export async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const m = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
    bodyScrollWidth: document.body.scrollWidth,
  }));
  expect(
    m.scrollWidth,
    `document scrollWidth ${m.scrollWidth} must fit clientWidth ${m.clientWidth}`
  ).toBeLessThanOrEqual(m.clientWidth + 1);
  expect(
    m.bodyScrollWidth,
    `body scrollWidth ${m.bodyScrollWidth} must fit clientWidth ${m.clientWidth}`
  ).toBeLessThanOrEqual(m.clientWidth + 1);
}
