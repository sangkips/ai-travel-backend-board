import { expect, test } from "@playwright/test";
import { grantModerator, signUp } from "./helpers";

test("a Moderator draws a Boundary on the map, and a Place added inside it is offered that Parent", async ({
  browser,
}) => {
  const tag = Date.now();
  const email = `boundary-moderator-${tag}@example.com`;
  const page = await signUp(browser, "Boundary Moderator", email);
  grantModerator(email);
  await page.reload(); // loads `me` again, now a Moderator

  // A large Place, dropped at a spot of its own on the map.
  await page.getByRole("link", { name: "Add a Place" }).click();
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  const addMap = page.getByRole("region", { name: "Map of Places" });
  await addMap.click({ position: { x: 320, y: 220 } });
  await page.getByRole("button", { name: "Confirm pin" }).click();
  const reserve = `Oloolua Forest ${tag}`;
  await page.getByLabel("Name").fill(reserve);
  await page.getByLabel("Place Kind").selectOption("Park/Reserve");
  await page.getByRole("button", { name: "Add Place" }).click();
  await expect(page.getByRole("heading", { name: reserve })).toBeVisible();

  // Its Boundary: a square of corners clicked around it (the editor's map is centred on the Place).
  await page.getByRole("region", { name: "Place tools" }).getByRole("link", { name: "Draw Boundary" }).click();
  await expect(page.getByRole("heading", { name: `Boundary of ${reserve}` })).toBeVisible();
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  const map = page.getByRole("region", { name: "Map of Places" });
  const box = (await map.boundingBox())!;
  const [cx, cy] = [box.width / 2, box.height / 2];
  for (const [dx, dy] of [
    [-80, -80],
    [80, -80],
    [80, 80],
    [-80, 80],
  ]) {
    await map.click({ position: { x: cx + dx!, y: cy + dy! } });
  }
  await expect(page.getByRole("img", { name: "Corner 4" })).toBeVisible();
  await page.getByRole("img", { name: "Corner 1" }).click(); // checking a corner doesn't add another
  await expect(page.getByRole("list", { name: "Corners" }).getByRole("listitem")).toHaveCount(4);
  await page.getByRole("button", { name: "Save Boundary" }).click();
  await expect(page.getByText("Boundary saved.")).toBeVisible();

  // A Place dropped just beside it is inside the Boundary: the large Place is offered as its Parent.
  await page.goto("/places/new");
  await expect(page.locator(".maplibregl-canvas")).toBeVisible();
  await page.getByRole("region", { name: "Map of Places" }).click({ position: { x: 326, y: 226 } });
  await page.getByRole("button", { name: "Confirm pin" }).click();
  await expect(page.getByRole("radio", { name: `Inside ${reserve}` })).toBeVisible();
});
