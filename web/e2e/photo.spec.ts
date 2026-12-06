import { expect, test } from "@playwright/test";
import path from "node:path";

const TRAIL_JPEG = path.join(import.meta.dirname, "fixtures", "trail.jpg");

test("a reviewer's Photo is uploaded to storage, screened by the worker, and published", async ({ page }) => {
  test.setTimeout(60_000); // the worker screens the Photo in the background
  const tag = Date.now();
  await page.goto("/sign-up");
  await page.getByLabel("Name").fill("Photographer");
  await page.getByLabel("Email").fill(`photo-${tag}@example.com`);
  await page.getByLabel("Password").fill("supersecret");
  await page.getByRole("button", { name: "Sign up" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();

  await page.getByRole("link", { name: "Add a Place" }).click();
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await page.getByRole("region", { name: "Map of Places" }).click({ position: { x: 200, y: 150 } });
  await page.getByRole("button", { name: "Confirm pin" }).click();
  const place = `Ngong Hills ${tag}`;
  await page.getByLabel("Name").fill(place);
  await page.getByLabel("Place Kind").selectOption("Viewpoint");
  await page.getByRole("button", { name: "Add Place" }).click();
  await expect(page.getByRole("heading", { name: place })).toBeVisible();

  await page.getByRole("link", { name: "Write a Review" }).click();
  await page.getByRole("radiogroup", { name: "Safety" }).getByRole("radio", { name: "5" }).check();
  await page.getByLabel("Tourism Type").selectOption("Adventure");
  await page.getByLabel("Photos").setInputFiles(TRAIL_JPEG);
  await page.getByRole("button", { name: "Post Review" }).click();
  // Back on the Place's page (not the form, "Review <place>"): every Photo went in.
  await expect(page.getByRole("heading", { name: place, exact: true })).toBeVisible();

  // The worker strips the Photo's metadata, makes a thumbnail, and the (fake) Automated Check approves it.
  await page.getByRole("link", { name: "My Reviews" }).click();
  const photo = page
    .getByRole("list", { name: `Photos of your Review of ${place}` })
    .getByRole("img", { name: `Photo of ${place}` });
  await expect(async () => {
    await page.reload();
    await expect(photo).toBeVisible({ timeout: 1_000 });
  }).toPass({ timeout: 30_000 });
  // Served publicly from storage: the thumbnail really loads.
  await expect.poll(() => photo.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0)).toBe(true);
});
