import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse } from "msw";
import { ws } from "msw/ws";
import { describe, expect, it, vi } from "vitest";
import { renderApp } from "@/test/renderApp";
import { api, server } from "@/test/server";

const PLACE = "00000000-0000-4000-8000-0000000000e1";
const visitor = { id: "u1", name: "Amina Otieno", role: "TOURIST", isModerator: false };
const place = {
  __typename: "GQLPlace",
  id: PLACE,
  name: "Uhuru Park",
  kind: "PARK_RESERVE",
  lat: -1.29,
  lng: 36.82,
  isDiscoveredByMe: false,
  safetyLabel: "SAFE",
  aspects: [],
  coverPhoto: null,
  photos: [],
  parentPlace: null,
  childPlaces: [],
  childSafetySummary: { safe: 0, caution: 0, avoid: 0, unrated: 0 },
};

function signedIn() {
  localStorage.setItem("safetrail.token", "token-1");
  server.use(
    api.query("PlaceName", () =>
      HttpResponse.json({ data: { place: { __typename: "GQLPlace", id: PLACE, name: "Uhuru Park" } } }),
    ),
    api.query("Me", () => HttpResponse.json({ data: { me: visitor } })),
    api.query("Place", () => HttpResponse.json({ data: { place } })),
    api.query("PlaceReviews", () => HttpResponse.json({ data: { placeReviews: [] } })),
  );
}

describe("live Safety Label alerts", () => {
  it("updates an open Place page's Safety Label, and says it changed", async () => {
    signedIn();
    server.use(
      api.subscription("PlaceSecurityAlert", ({ subscription }) => {
        subscription.publish({ data: { placeSecurityAlert: { ...place, safetyLabel: "CAUTION" } } });
      }),
    );
    renderApp(`/places/${PLACE}`);

    expect(await screen.findByRole("status")).toHaveTextContent("Safety Label changed: now Caution");
    expect(screen.queryByText("Safe")).not.toBeInTheDocument();
  });

  // Regression guard (mutation-verified): the WebSocket carries no headers, so the token goes in connection_init.
  it("signs the live connection in with the visitor's token", async () => {
    signedIn();
    const sent: unknown[] = [];
    server.use(
      ws.link("ws://localhost:3000/graphql").addEventListener("connection", ({ client }) => {
        client.addEventListener("message", (event) => sent.push(JSON.parse(String(event.data))));
      }),
      api.subscription("PlaceSecurityAlert", () => {}),
    );
    renderApp(`/places/${PLACE}`);

    await screen.findByRole("heading", { name: "Uhuru Park" });
    await waitFor(() =>
      expect(sent).toContainEqual({ type: "connection_init", payload: { Authorization: "Bearer token-1" } }),
    );
  });

  // Regression guard: subscriptions need sign-in, so a signed-out visitor doesn't open one.
  it("doesn't listen for a signed-out visitor", async () => {
    server.use(
      api.query("Place", () => HttpResponse.json({ data: { place } })),
      api.query("PlaceReviews", () => HttpResponse.json({ data: { placeReviews: [] } })),
    );
    let subscribed = false;
    server.use(
      api.subscription("PlaceSecurityAlert", () => {
        subscribed = true;
      }),
    );
    renderApp(`/places/${PLACE}`);

    await screen.findByText("No Reviews yet.");
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(subscribed).toBe(false);
  });
});

describe("the live connection", () => {
  it("pings the API while idle, so proxies don't close a quiet connection", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      signedIn();
      const sent: { type?: string }[] = [];
      server.use(
        ws.link("ws://localhost:3000/graphql").addEventListener("connection", ({ client }) => {
          client.addEventListener("message", (event) => sent.push(JSON.parse(String(event.data))));
        }),
        api.subscription("PlaceSecurityAlert", () => {}),
      );
      renderApp(`/places/${PLACE}`);
      await waitFor(() => expect(sent.some((m) => m.type === "subscribe")).toBe(true));

      await vi.advanceTimersByTimeAsync(31_000);

      expect(sent.some((m) => m.type === "ping")).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });
  it("keeps trying to reconnect while the API is away, however long it takes", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      signedIn();
      let connections = 0;
      server.use(
        ws.link("ws://localhost:3000/graphql").addEventListener("connection", ({ client }) => {
          connections += 1;
          if (connections <= 6) client.close(1001, "going away"); // a deploy: the API is away for a while
        }),
        api.subscription("PlaceSecurityAlert", ({ subscription }) => {
          if (connections > 6)
            subscription.publish({ data: { placeSecurityAlert: { ...place, safetyLabel: "AVOID" } } });
        }),
      );
      renderApp(`/places/${PLACE}`);
      await screen.findByRole("heading", { name: "Uhuru Park" });

      for (let minute = 0; minute < 10 && connections <= 6; minute++) await vi.advanceTimersByTimeAsync(60_000);
      await vi.advanceTimersByTimeAsync(60_000);

      expect(await screen.findByRole("status")).toHaveTextContent("Safety Label changed: now Avoid");
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("live new Review notices for Discoverers", () => {
  // The event carries only ids: fields that need the database aren't resolved on the long-lived WebSocket.
  it("asks for nothing but ids in the live event", async () => {
    signedIn();
    let query = "";
    server.use(
      api.subscription("ReviewAddedToMyPlace", ({ subscription }) => {
        query = subscription.query;
      }),
    );
    renderApp("/my-reviews");

    await waitFor(() => expect(query).toContain("reviewAddedToMyPlace"));
    expect(query).not.toContain("placeName");
  });

  it("tells a Discoverer, on any page, that their Place has a new Review", async () => {
    signedIn();
    server.use(
      api.subscription("ReviewAddedToMyPlace", ({ subscription }) => {
        subscription.publish({
          data: {
            reviewAddedToMyPlace: { __typename: "GQLReview", id: "r1", placeId: PLACE },
          },
        });
      }),
    );
    renderApp("/my-reviews");

    const notice = await screen.findByRole("status");
    expect(notice).toHaveTextContent("New Review of Uhuru Park");
    expect(within(notice).getByRole("link", { name: "Uhuru Park" })).toHaveAttribute("href", `/places/${PLACE}`);
  });

  it("refreshes the Discoverer's Places on Your activity, whose Safety Label may have changed", async () => {
    signedIn();
    let published = false;
    let publish = () => {};
    server.use(
      api.query("MyReviews", () => HttpResponse.json({ data: { myReviews: [] } })),
      api.query("MyPlaces", () =>
        HttpResponse.json({
          data: {
            myPlaces: [
              {
                __typename: "GQLPlace",
                id: PLACE,
                name: "Uhuru Park",
                kind: "PARK_RESERVE",
                safetyLabel: published ? "AVOID" : "CAUTION",
              },
            ],
          },
        }),
      ),
      api.subscription("ReviewAddedToMyPlace", ({ subscription }) => {
        publish = () => {
          published = true;
          subscription.publish({
            data: { reviewAddedToMyPlace: { __typename: "GQLReview", id: "r1", placeId: PLACE } },
          });
        };
      }),
    );
    renderApp("/activity?tab=places");
    const places = await screen.findByRole("list", { name: "My Places" });
    expect(await within(places).findByText("Caution")).toBeInTheDocument();

    await new Promise((resolve) => setTimeout(resolve, 100)); // subscribed
    publish();

    expect(
      await within(await screen.findByRole("list", { name: "My Places" })).findByText("Avoid"),
    ).toBeInTheDocument();
  });

  it("refreshes the unread count in the header when a new Review comes in", async () => {
    signedIn();
    let notifications: object[] = [];
    server.use(
      api.query("Notifications", () => HttpResponse.json({ data: { notifications } })),
      api.subscription("ReviewAddedToMyPlace", ({ subscription }) => {
        setTimeout(() => {
          // Approving the Review also notified the Discoverer.
          notifications = [
            {
              __typename: "GQLNotification",
              id: "n1",
              kind: "REVIEW_ON_YOUR_PLACE",
              reason: null,
              placeId: PLACE,
              placeName: "Uhuru Park",
              reviewerRole: "TOURIST",
              isRead: false,
              createdAt: "2026-12-06T10:00:00Z",
            },
          ];
          subscription.publish({
            data: {
              reviewAddedToMyPlace: { __typename: "GQLReview", id: "r1", placeId: PLACE },
            },
          });
        }, 50);
      }),
    );
    renderApp("/my-reviews");
    await screen.findByRole("link", { name: "Notifications" });

    expect(await screen.findByRole("link", { name: "Notifications (1 unread)" })).toBeInTheDocument();
  });

  it("goes away when dismissed", async () => {
    signedIn();
    server.use(
      api.subscription("ReviewAddedToMyPlace", ({ subscription }) => {
        subscription.publish({
          data: {
            reviewAddedToMyPlace: { __typename: "GQLReview", id: "r1", placeId: PLACE },
          },
        });
      }),
    );
    const { user } = renderApp("/my-reviews");
    const notice = await screen.findByRole("status");

    await user.click(within(notice).getByRole("button", { name: "Dismiss" }));

    expect(screen.queryByText(/New Review of/)).not.toBeInTheDocument();
  });

  it("refreshes the map's Places too, since the new Review can change a Safety Label", async () => {
    signedIn();
    let searches = 0;
    let publish: (() => void) | undefined;
    server.use(
      api.query("NearbyPlaces", () => {
        searches += 1;
        return HttpResponse.json({ data: { nearbyPlaces: [] } });
      }),
      api.subscription("ReviewAddedToMyPlace", ({ subscription }) => {
        publish = () =>
          subscription.publish({
            data: { reviewAddedToMyPlace: { __typename: "GQLReview", id: "r1", placeId: PLACE } },
          });
      }),
    );
    renderApp("/");
    await waitFor(() => expect(searches).toBeGreaterThan(0));
    await waitFor(() => expect(publish).toBeDefined());
    await new Promise((resolve) => setTimeout(resolve, 300)); // the map's first searches are done
    const before = searches;

    publish!();

    await screen.findByText(/New Review of/);
    await waitFor(() => expect(searches).toBeGreaterThan(before));
  });
});
