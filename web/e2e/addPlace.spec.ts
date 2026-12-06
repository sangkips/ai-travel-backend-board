import { expect, test } from "@playwright/test";

test("a signed-in visitor adds a Place by clicking the real map", async ({ page }) => {
  const tag = Date.now();
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("Discoverer");
  await page.getByLabel("Email").fill(`add-${tag}@example.com`);
  await page.getByLabel("Password").fill("supersecret");
  await page.getByRole("button", { name: "Sign up" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  await page.getByRole("link", { name: "Add a Place" }).click();
  const map = page.getByRole("region", { name: "Map of Places" });
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await map.click({ position: { x: 200, y: 150 } }); // drop the pin
  await expect(page.getByRole("img", { name: "New Place pin" })).toBeVisible();
  await page.getByRole("button", { name: "Confirm pin" }).click();

  const name = `Arboretum ${tag}`;
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Place Kind").selectOption("Attraction");
  await page.getByRole("button", { name: "Add Place" }).click();

  await expect(page.getByRole("heading", { name })).toBeVisible();
});
