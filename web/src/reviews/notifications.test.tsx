import { screen, within } from "@testing-library/react";
import { HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderApp } from "@/test/renderApp";
import { api, server } from "@/test/server";

const me = { id: "u1", name: "Amina Otieno", role: "TOURIST", isModerator: false };
const CAMP = "00000000-0000-4000-8000-0000000000a1";
const MARKET = "00000000-0000-4000-8000-0000000000a2";
const notice = (id: string, more: object) => ({
  __typename: "GQLNotification",
  id,
  kind: "REVIEW_ON_YOUR_PLACE",
  reason: null,
  placeId: CAMP,
  placeName: "Buffalo Camp",
  reviewerRole: null,
  isRead: false,
  createdAt: "2026-12-01T09:00:00Z",
  ...more,
});
const notifications = [
  notice("n1", { reviewerRole: "TOUR_GUIDE" }),
  notice("n2", {
    kind: "REVIEW_REJECTED",
    reason: "Contains a phone number",
    placeId: MARKET,
    placeName: "City Market",
  }),
  notice("n3", { kind: "PHOTO_REJECTED", reason: "Shows a face", isRead: true }),
];

function signedIn() {
  localStorage.setItem("safetrail.token", "token-1");
  server.use(
    api.query("Me", () => HttpResponse.json({ data: { me } })),
    api.query("Notifications", () => HttpResponse.json({ data: { notifications } })),
  );
}

describe("notifications", () => {
  it("lists what happened to your Reviews and Places, saying why anything was Rejected", async () => {
    signedIn();
    renderApp("/notifications");

    const list = await screen.findByRole("list", { name: "Notifications" });
    const [onYourPlace, rejected, photo] = await within(list).findAllByRole("listitem");
    expect(onYourPlace).toHaveTextContent("A Tour Guide reviewed Buffalo Camp");
    expect(within(onYourPlace!).getByRole("link", { name: "Buffalo Camp" })).toHaveAttribute("href", `/places/${CAMP}`);
    expect(rejected).toHaveTextContent("Your Review of City Market was Rejected: Contains a phone number");
    expect(photo).toHaveTextContent("A Photo on your Review of Buffalo Camp was Rejected: Shows a face");
  });

  it("marks a notification read", async () => {
    signedIn();
    const marked: unknown[] = [];
    server.use(
      api.mutation("MarkNotificationRead", ({ variables }) => {
        marked.push(variables.notificationId);
        return HttpResponse.json({ data: { markNotificationRead: true } });
      }),
    );
    const { user } = renderApp("/notifications");
    const list = await screen.findByRole("list", { name: "Notifications" });
    const [first, , alreadyRead] = await within(list).findAllByRole("listitem");
    expect(within(alreadyRead!).queryByRole("button", { name: "Mark as read" })).not.toBeInTheDocument();

    await user.click(within(first!).getByRole("button", { name: "Mark as read" }));

    await expect.poll(() => within(first!).queryByRole("button", { name: "Mark as read" })).toBeNull();
    expect(marked).toEqual(["n1"]);
  });

  it("counts unread notifications in the header, and counts down as you read them", async () => {
    signedIn();
    server.use(api.mutation("MarkNotificationRead", () => HttpResponse.json({ data: { markNotificationRead: true } })));
    const { user } = renderApp("/");

    await user.click(await screen.findByRole("link", { name: "Notifications (2 unread)" }));
    const list = await screen.findByRole("list", { name: "Notifications" });
    const [first] = await within(list).findAllByRole("listitem");
    await user.click(within(first!).getByRole("button", { name: "Mark as read" }));

    expect(await screen.findByRole("link", { name: "Notifications (1 unread)" })).toHaveAttribute(
      "href",
      "/activity?tab=notifications",
    );
  });

  it("asks a signed-out visitor to sign in first", async () => {
    renderApp("/notifications");

    expect(await screen.findByRole("link", { name: "Sign in to see your activity" })).toHaveAttribute(
      "href",
      "/sign-in",
    );
  });

  it("doesn't ask a visitor with a stored token to sign in while their sign-in can't be checked", async () => {
    localStorage.setItem("safetrail.token", "token-1");
    server.use(api.query("Me", () => HttpResponse.error()));
    renderApp("/notifications");

    await screen.findByRole("status"); // the problem checking sign-in
    expect(screen.queryByRole("link", { name: "Sign in to see your activity" })).not.toBeInTheDocument();
  });

  it("shows what arrived since you last looked when you open it again", async () => {
    signedIn();
    let arrived: object[] = [];
    server.use(api.query("Notifications", () => HttpResponse.json({ data: { notifications: arrived } })));
    const { user } = renderApp("/notifications");
    expect(await screen.findByText("Nothing yet.")).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "SafeTrail" }));

    arrived = [notifications[1]!]; // meanwhile, a Moderator rejected a Review
    await user.click(await screen.findByRole("link", { name: "Notifications" }));

    const list = await screen.findByRole("list", { name: "Notifications" });
    expect(await within(list).findByText(/was Rejected: Contains a phone number/)).toBeInTheDocument();
  });

  it("says a rejection broke the rules when no reason was given", async () => {
    signedIn();
    server.use(
      api.query("Notifications", () =>
        HttpResponse.json({ data: { notifications: [notice("n9", { kind: "PHOTO_REJECTED", reason: null })] } }),
      ),
    );
    renderApp("/notifications");

    const list = await screen.findByRole("list", { name: "Notifications" });
    expect(await within(list).findByText(/was Rejected: it broke the rules/)).toBeInTheDocument();
  });
});
