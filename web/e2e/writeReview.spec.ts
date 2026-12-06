import { expect, test } from "@playwright/test";

test("a visitor writes a Review of a Place they added, and sees it published once checked", async ({ page }) => {
  test.setTimeout(60_000); // the worker runs the Automated Check in the background
  const tag = Date.now();
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("Reviewer");
  await page.getByLabel("Email").fill(`review-${tag}@example.com`);
  await page.getByLabel("Password").fill("supersecret");
  await page.getByRole("button", { name: "Sign up" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  await page.getByRole("link", { name: "Add a Place" }).click();
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await page.getByRole("region", { name: "Map of Places" }).click({ position: { x: 200, y: 150 } });
  await page.getByRole("button", { name: "Confirm pin" }).click();
  const place = `Karura Forest ${tag}`;
  await page.getByLabel("Name").fill(place);
  await page.getByLabel("Place Kind").selectOption("Park/Reserve");
  await page.getByRole("button", { name: "Add Place" }).click();
  await expect(page.getByRole("heading", { name: place })).toBeVisible();

  await page.getByRole("link", { name: "Write a Review" }).click();
  await page.getByRole("radiogroup", { name: "Safety" }).getByRole("radio", { name: "4" }).check();
  await page.getByRole("radiogroup", { name: "Food" }).getByRole("radio", { name: "3" }).check();
  await page.getByLabel("Tourism Type").selectOption("Nature");
  await page.getByLabel("Day you visited").fill("2026-11-20");
  await page.getByLabel("Your Review").fill("Shady trails, rangers at the gate");
  await page.getByRole("button", { name: "Post Review" }).click();

  // Text goes through the Automated Check first: only its author sees it until the worker's (fake) check
  // approves it, which may already have happened, so its status isn't asserted here.
  const reviews = page.getByRole("list", { name: "Reviews" });
  await expect(reviews.getByText("Shady trails, rangers at the gate")).toBeVisible();

  await page.getByRole("link", { name: "My Reviews" }).click();
  const mine = page.getByRole("list", { name: "My Reviews" });
  await expect(mine.getByRole("link", { name: place })).toBeVisible();
  await expect(async () => {
    await page.reload();
    await expect(mine.getByText("Helpful 0 · Not helpful 0")).toBeVisible({ timeout: 1_000 }); // shown once Approved
  }).toPass({ timeout: 30_000 });
  await expect(mine.getByText("Pending: only you can see it")).toBeHidden();
});
