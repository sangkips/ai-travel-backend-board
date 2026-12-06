import { act, screen, within } from "@testing-library/react";
import { maps } from "@/test/fakeMaplibre";
import { HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderApp } from "@/test/renderApp";
import { api, server } from "@/test/server";

const me = { id: "u1", name: "Amina Otieno", role: "TOURIST", isModerator: false };
const CAMP = "00000000-0000-4000-8000-0000000000a1";
const MARKET = "00000000-0000-4000-8000-0000000000a2";
const review = {
  id: "r1",
  placeId: CAMP,
  placeName: "Buffalo Camp",
  safetyScore: 4,
  text: "Quiet at night",
  visitedOn: "2026-11-20",
  moderationStatus: "APPROVED",
  moderationReason: null,
  upvoteCount: 0,
  downvoteCount: 0,
  photos: [],
};
const myPlace = { id: MARKET, name: "City Market", kind: "MARKET", safetyLabel: "CAUTION" };
const notification = {
  id: "n1",
  kind: "REVIEW_ON_YOUR_PLACE",
  reason: null,
  placeId: MARKET,
  placeName: "City Market",
  reviewerRole: "DRIVER",
  isRead: false,
  createdAt: "2026-11-21T10:00:00Z",
};

function signedIn() {
  localStorage.setItem("safetrail.token", "token-1");
  server.use(
    api.query("Me", () => HttpResponse.json({ data: { me } })),
    api.query("MyReviews", () => HttpResponse.json({ data: { myReviews: [review] } })),
    api.query("MyPlaces", () => HttpResponse.json({ data: { myPlaces: [myPlace] } })),
    api.query("Notifications", () => HttpResponse.json({ data: { notifications: [notification] } })),
  );
}

describe("Your activity", () => {
  it("shows your notifications, Reviews and Places together, from the Main navigation", async () => {
    signedIn();
    const { user } = renderApp("/");

    await user.click(
      await within(screen.getByRole("navigation", { name: "Main" })).findByRole("link", { name: "Activity" }),
    );

    expect(await screen.findByRole("heading", { name: "Your activity" })).toBeInTheDocument();
    const tabs = screen.getByRole("navigation", { name: "Activity" });
    expect(
      within(tabs)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["All", "Reviews", "Places", "Notifications"]);
    expect(within(tabs).getByRole("link", { name: "All" })).toHaveAttribute("aria-current", "page");
    expect(within(await screen.findByRole("list", { name: "Notifications" })).getByText(/reviewed/)).toHaveTextContent(
      "A Driver reviewed City Market",
    );
    expect(
      within(await screen.findByRole("list", { name: "My Reviews" })).getByText("Quiet at night"),
    ).toBeInTheDocument();
    const places = await screen.findByRole("list", { name: "My Places" });
    expect(within(places).getByRole("link", { name: /City Market/ })).toHaveAttribute("href", `/places/${MARKET}`);
    expect(within(places).getByText("Caution")).toBeInTheDocument();
  });

  // Regression guard (mutation-verified): built with the page.
  it("shows one list per tab, and the header's Notifications link opens theirs", async () => {
    signedIn();
    const { user, router } = renderApp("/");

    await user.click(await screen.findByRole("link", { name: "Notifications (1 unread)" }));

    expect(await screen.findByRole("list", { name: "Notifications" })).toBeInTheDocument();
    expect(router.state.location.search).toBe("?tab=notifications");
    expect(screen.queryByRole("list", { name: "My Reviews" })).not.toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "My Places" })).not.toBeInTheDocument();

    await user.click(
      within(screen.getByRole("navigation", { name: "Activity" })).getByRole("link", { name: "Places" }),
    );

    expect(await screen.findByRole("list", { name: "My Places" })).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Notifications" })).not.toBeInTheDocument();
  });

  // Regression guard (mutation-verified): built with the page.
  it("opens the old My Reviews and Notifications links on their tabs", async () => {
    signedIn();
    const { router } = renderApp("/my-reviews");

    expect(await screen.findByRole("list", { name: "My Reviews" })).toBeInTheDocument();
    expect(router.state.location.pathname + router.state.location.search).toBe("/activity?tab=reviews");
    expect(screen.queryByRole("list", { name: "Notifications" })).not.toBeInTheDocument();
  });

  it("doesn't show your Places from before you added one while they load again", async () => {
    signedIn();
    let asked = 0;
    server.use(
      api.query("MyPlaces", async () => {
        asked += 1;
        if (asked > 1) await new Promise(() => {}); // the reload is still on its way
        return HttpResponse.json({ data: { myPlaces: [myPlace] } });
      }),
      api.query("SuggestedParentPlaces", () => HttpResponse.json({ data: { suggestedParentPlaces: [] } })),
      api.query("PossibleDuplicates", () => HttpResponse.json({ data: { possibleDuplicates: [] } })),
      api.mutation("CreatePlace", () => HttpResponse.json({ data: { createPlace: { id: CAMP } } })),
      api.query("Place", () => HttpResponse.json({ data: { place: null } })),
    );
    const { user, router } = renderApp("/activity?tab=places");
    expect(
      await within(await screen.findByRole("list", { name: "My Places" })).findByText("City Market"),
    ).toBeInTheDocument();

    await act(() => router.navigate("/places/new"));
    await screen.findByRole("region", { name: "Map of Places" });
    act(() => maps.at(-1)!.clickAt(-1.289, 36.816));
    await user.click(screen.getByRole("button", { name: "Confirm pin" }));
    await user.type(await screen.findByLabelText("Name"), "Uhuru Park");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Attraction");
    await user.click(screen.getByRole("button", { name: "Add Place" }));
    await expect.poll(() => router.state.location.pathname).toBe(`/places/${CAMP}`);
    await act(() => router.navigate("/activity?tab=places"));

    const places = await screen.findByRole("list", { name: "My Places" });
    await expect.poll(() => asked).toBe(2);
    expect(within(places).queryByText("City Market")).not.toBeInTheDocument();
  });
});
