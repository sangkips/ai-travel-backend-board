import { expect, test } from "@playwright/test";

test("a new visitor signs up, signs out, and signs in again", async ({ page }) => {
  const email = `e2e-${Date.now()}@example.com`;

  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("Amina Otieno");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("I am a").selectOption("Tourist");
  await page.getByLabel("Password").fill("supersecret");
  await page.getByRole("button", { name: "Sign up" }).click();
  await expect(page.getByText("Amina Otieno")).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();

  await page.getByRole("link", { name: "Sign in" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("supersecret");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Amina Otieno")).toBeVisible();
});
