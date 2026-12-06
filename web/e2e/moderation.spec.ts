import { expect, test } from "@playwright/test";
import { grantModerator, signUp } from "./helpers";

test("three Reports take a Review down, a Moderator rejects it, and its author is told why", async ({ browser }) => {
  test.setTimeout(90_000); // the worker approves the Review in the background
  const tag = Date.now();

  const author = await signUp(browser, "Author", `author-${tag}@example.com`);
  await author.getByRole("link", { name: "Add a Place" }).click();
  await expect(author.locator(".maplibregl-canvas")).toBeVisible();
  await author.getByRole("region", { name: "Map of Places" }).click({ position: { x: 200, y: 150 } });
  await author.getByRole("button", { name: "Confirm pin" }).click();
  const place = `Hell's Gate ${tag}`;
  await author.getByLabel("Name").fill(place);
  await author.getByLabel("Place Kind").selectOption("Park/Reserve");
  await author.getByRole("button", { name: "Add Place" }).click();
  await expect(author.getByRole("heading", { name: place })).toBeVisible();
  const placeUrl = author.url();

  await author.getByRole("link", { name: "Write a Review" }).click();
  await author.getByRole("radiogroup", { name: "Safety" }).getByRole("radio", { name: "4" }).check();
  await author.getByLabel("Tourism Type").selectOption("Adventure");
  const text = `Call me for a cheap tour ${tag}`;
  await author.getByLabel("Your Review").fill(text);
  await author.getByRole("button", { name: "Post Review" }).click();
  await expect(author.getByRole("heading", { name: place, exact: true })).toBeVisible();

  // The worker's (fake) Automated Check approves it: it's public, and others can Report it.
  const authorsReviews = author.getByRole("list", { name: "Reviews" });
  await expect(async () => {
    await author.reload();
    await expect(authorsReviews.getByText(text)).toBeVisible({ timeout: 1_000 });
    await expect(authorsReviews.getByText("Pending: only you can see it")).toBeHidden({ timeout: 1_000 });
  }).toPass({ timeout: 30_000 });

  for (const n of [1, 2, 3]) {
    const reporter = await signUp(browser, `Reporter ${n}`, `reporter-${n}-${tag}@example.com`);
    await reporter.goto(placeUrl);
    const reviews = reporter.getByRole("list", { name: "Reviews" });
    await expect(reviews.getByText(text)).toBeVisible();
    await reviews.getByRole("link", { name: "Report" }).click();
    await reporter.getByRole("radio", { name: /Spam/ }).check();
    await reporter.getByRole("button", { name: "Send Report" }).click();
    await expect(reporter.getByRole("status")).toHaveText("Report sent. Thanks for telling us.");
    await reporter.getByRole("link", { name: `Back to ${place}` }).click();
    await expect(reporter.getByRole("heading", { name: place })).toBeVisible();
    if (n === 3) await expect(reviews.getByText(text)).toBeHidden(); // the third Report took it down
  }

  // The third Report hid it: other visitors no longer see it; its author sees it waiting for a Moderator.
  const moderatorEmail = `moderator-${tag}@example.com`;
  const moderator = await signUp(browser, "Moderator", moderatorEmail);
  await moderator.goto(placeUrl);
  await expect(moderator.getByRole("heading", { name: place })).toBeVisible();
  await expect(moderator.getByText("No Reviews yet.")).toBeVisible(); // its Reviews have loaded, without it
  await expect(moderator.getByText(text)).toBeHidden();
  await author.reload();
  await expect(authorsReviews.getByText("Waiting for a Moderator: only you can see it")).toBeVisible();

  grantModerator(moderatorEmail);
  await moderator.reload(); // loads `me` again, now a Moderator
  await moderator.getByRole("link", { name: "Moderation" }).click();
  const queued = moderator.getByRole("list", { name: "Reviews that Need Review" }).getByRole("listitem").filter({
    hasText: text,
  });
  await expect(queued).toContainText("Reported 3 times: Spam (3)");
  await queued.getByLabel("Reason, for the author").fill("Touting for business");
  await queued.getByRole("button", { name: "Reject" }).click();
  await expect(queued).toBeHidden();

  await author.reload();
  await expect(authorsReviews.getByText("Rejected: Touting for business")).toBeVisible();
  await author.getByRole("link", { name: /Notifications/ }).click();
  await expect(author.getByText(`Your Review of ${place} was Rejected: Touting for business`)).toBeVisible();
});
