import { type Browser, expect, type Page } from "@playwright/test";
import { execSync } from "node:child_process";
import path from "node:path";

/** A new visitor, signed up in their own browser context. */
export async function signUp(browser: Browser, name: string, email: string): Promise<Page> {
  const page = await (await browser.newContext()).newPage();
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("supersecret");
  await page.getByRole("button", { name: "Sign up" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  return page;
}

/**
 * Grant the Moderator permission the way an operator does (`make moderator`: there is no API for it), in the
 * e2e stack's API container. `make web-e2e` passes its compose command as E2E_COMPOSE.
 */
export function grantModerator(email: string) {
  const compose = process.env.E2E_COMPOSE;
  if (!compose) throw new Error("E2E_COMPOSE isn't set: run the browser tests with `make web-e2e`");
  execSync(`${compose} exec -T fastapi uv run python -m src.commands.moderators ${email}`, {
    cwd: path.join(import.meta.dirname, "..", ".."), // the repo root, where the compose files are named from
    stdio: "inherit",
  });
}
