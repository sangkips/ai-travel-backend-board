import { expect, test } from "@playwright/test";
import { signUp } from "./helpers";

test("a Discoverer with the app open is told live when their Place gets a new Review", async ({ browser }) => {
  test.setTimeout(60_000); // the worker approves the Review in the background
  const tag = Date.now();
  const discoverer = await signUp(browser, "Discoverer", `discoverer-${tag}@example.com`);

  // Live events aren't replayed (Valkey pub/sub), so wait for the subscription before anyone reviews.
  const subscribed = new Promise<void>((resolve) => {
    discoverer.on("websocket", (socket) =>
      socket.on("framesent", ({ payload }) => {
        if (String(payload).includes('"type":"subscribe"') && String(payload).includes("ReviewAddedToMyPlace")) {
          resolve();
        }
      }),
    );
  });

  await discoverer.reload(); // signed in already subscribed: connect again, now that the frames are watched
  await expect(discoverer.getByRole("button", { name: "Sign out" })).toBeVisible();
  await subscribed;

  await discoverer.getByRole("link", { name: "Add a Place" }).click();
  await expect(discoverer.locator(".maplibregl-canvas")).toBeVisible();
  await discoverer.getByRole("region", { name: "Map of Places" }).click({ position: { x: 250, y: 120 } });
  await discoverer.getByRole("button", { name: "Confirm pin" }).click();
  const place = `Arboretum ${tag}`;
  await discoverer.getByLabel("Name").fill(place);
  await discoverer.getByLabel("Place Kind").selectOption("Park/Reserve");
  await discoverer.getByRole("button", { name: "Add Place" }).click();
  await expect(discoverer.getByRole("heading", { name: place })).toBeVisible();
  const placeUrl = discoverer.url();

  const reviewer = await signUp(browser, "Reviewer", `live-reviewer-${tag}@example.com`);
  await reviewer.goto(`${placeUrl}/review`);
  await reviewer.getByRole("radiogroup", { name: "Safety" }).getByRole("radio", { name: "5" }).check();
  await reviewer.getByLabel("Tourism Type").selectOption("Nature");
  await reviewer.getByLabel("Your Review").fill("Quiet paths and friendly guards");
  await reviewer.getByRole("button", { name: "Post Review" }).click();
  await expect(reviewer.getByRole("heading", { name: place, exact: true })).toBeVisible();

  // The worker's (fake) Automated Check approves it, and the Discoverer hears about it without reloading.
  const notice = discoverer.getByRole("status").filter({ hasText: "New Review of" });
  await expect(notice).toContainText(`New Review of ${place}`, { timeout: 30_000 });
  await expect(discoverer.getByRole("link", { name: /Notifications \(1 unread\)/ })).toBeVisible();
});
