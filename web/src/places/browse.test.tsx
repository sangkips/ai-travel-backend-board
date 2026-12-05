import { act, screen, within } from "@testing-library/react";
import { delay, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { maps } from "@/test/fakeMaplibre";
import { api, server } from "@/test/server";
import { renderApp } from "@/test/renderApp";

// Nairobi city centre: where the map opens when the browser can't or won't give a location.
const NAIROBI = { lat: -1.2864, lng: 36.8172 };

export const buffalo = {
  id: "p1",
  name: "Buffalo Camp",
  kind: "CAMP_LODGE",
  lat: -1.29,
  lng: 36.82,
  safetyLabel: "SAFE",
  distanceKm: 0.5,
};
export const market = {
  ...buffalo,
  id: "p2",
  name: "City Market",
  kind: "MARKET",
  safetyLabel: "CAUTION",
  distanceKm: 1.2,
};

describe("the map page", () => {
  it("searches around Nairobi when no location is available, and lists what it finds", async () => {
    const searched: unknown[] = [];
    server.use(
      api.query("NearbyPlaces", ({ variables }) => {
        searched.push({ lat: variables.lat, lng: variables.lng });
        return HttpResponse.json({ data: { nearbyPlaces: [buffalo, market] } });
      }),
    );
    renderApp("/");

    const list = await screen.findByRole("list", { name: "Places nearby" });
    expect(within(list).getByRole("link", { name: /Buffalo Camp/ })).toHaveTextContent("Safe");
    expect(within(list).getByRole("link", { name: /City Market/ })).toHaveTextContent("Caution");
    expect(searched[0]).toEqual(NAIROBI);
  });
});

describe("the map page with your location", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("searches where you are when the browser shares your location", async () => {
    const mara = { latitude: -1.4061, longitude: 35.0089 };
    vi.stubGlobal("navigator", {
      ...navigator,
      geolocation: { getCurrentPosition: (ok: PositionCallback) => ok({ coords: mara } as GeolocationPosition) },
    });
    const searched: unknown[] = [];
    server.use(
      api.query("NearbyPlaces", ({ variables }) => {
        searched.push({ lat: variables.lat, lng: variables.lng });
        return HttpResponse.json({ data: { nearbyPlaces: [buffalo] } });
      }),
    );
    renderApp("/");

    await screen.findByRole("link", { name: /Buffalo Camp/ });
    expect(searched.at(-1)).toEqual({ lat: -1.4061, lng: 35.0089 });
  });
});

describe("a location that arrives late", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("doesn't move the map once you've moved it yourself", async () => {
    let deliver: PositionCallback = () => {};
    vi.stubGlobal("navigator", {
      ...navigator,
      geolocation: { getCurrentPosition: (ok: PositionCallback) => (deliver = ok) }, // permission prompt still open
    });
    renderApp("/");
    await screen.findByRole("region", { name: "Map of Places" });

    act(() => maps[0]!.moveTo(-4.3, 39.58)); // the user pans to Diani
    act(() => deliver({ coords: { latitude: -1.4061, longitude: 35.0089 } } as GeolocationPosition));

    expect(maps[0]!.getCenter()).toEqual({ lat: -4.3, lng: 39.58 });
  });

  it("still moves the map if only the page itself has moved it so far", async () => {
    let deliver: PositionCallback = () => {};
    vi.stubGlobal("navigator", {
      ...navigator,
      geolocation: { getCurrentPosition: (ok: PositionCallback) => (deliver = ok) },
    });
    renderApp("/");
    await screen.findByRole("region", { name: "Map of Places" }); // the page centres it (MapLibre fires "moveend" too)

    act(() => deliver({ coords: { latitude: -1.4061, longitude: 35.0089 } } as GeolocationPosition));

    expect(maps[0]!.getCenter()).toEqual({ lat: -1.4061, lng: 35.0089 });
  });
});

describe("the map's pins", () => {
  it("show each Place and its Safety Label, and open the Place when clicked", async () => {
    server.use(
      api.query("NearbyPlaces", () => HttpResponse.json({ data: { nearbyPlaces: [buffalo, market] } })),
      api.query("Place", () => HttpResponse.json({ data: { place: null } })),
    );
    const { user, router } = renderApp("/");

    const map = await screen.findByRole("region", { name: "Map of Places" });
    const pin = await within(map).findByRole("button", { name: "Buffalo Camp, Safe" });
    expect(within(map).getByRole("button", { name: "City Market, Caution" })).toBeInTheDocument();

    await user.click(pin);

    expect(router.state.location.pathname).toBe("/places/p1");
  });
});

describe("moving the map", () => {
  it("searches the area now in view", async () => {
    const searched: { lat: number; lng: number; radiusKm: number }[] = [];
    server.use(
      api.query("NearbyPlaces", ({ variables }) => {
        searched.push({ lat: variables.lat, lng: variables.lng, radiusKm: variables.radiusKm });
        return HttpResponse.json({ data: { nearbyPlaces: variables.lat === -1 ? [market] : [buffalo] } });
      }),
    );
    renderApp("/");
    await screen.findByRole("link", { name: /Buffalo Camp/ });

    act(() => maps[0]!.moveTo(-1, 36));

    expect(await screen.findByRole("link", { name: /City Market/ })).toBeInTheDocument();
    const last = searched.at(-1)!;
    expect({ lat: last.lat, lng: last.lng }).toEqual({ lat: -1, lng: 36 });
    // The view is 0.1 degrees each way: centre to corner is about 15.7 km near the equator.
    expect(last.radiusKm).toBeCloseTo(15.7, 0);
  });
});

describe("filtering", () => {
  it("by Place Kind searches only those Kinds", async () => {
    const searched: unknown[] = [];
    server.use(
      api.query("NearbyPlaces", ({ variables }) => {
        searched.push(variables.kinds ?? null);
        return HttpResponse.json({ data: { nearbyPlaces: variables.kinds ? [buffalo] : [buffalo, market] } });
      }),
    );
    const { user } = renderApp("/");
    await screen.findByRole("link", { name: /City Market/ });

    await user.click(screen.getByRole("checkbox", { name: "Camp/Lodge" }));

    await screen.findByRole("list", { name: "Places nearby" });
    expect(await screen.findByRole("link", { name: /Buffalo Camp/ })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /City Market/ })).not.toBeInTheDocument();
    expect(searched.at(-1)).toEqual(["CAMP_LODGE"]);
  });

  it("by an Aspect minimum searches with it", async () => {
    const searched: unknown[] = [];
    server.use(
      api.query("NearbyPlaces", ({ variables }) => {
        searched.push(variables.aspectMinimums ?? null);
        return HttpResponse.json({ data: { nearbyPlaces: [buffalo] } });
      }),
    );
    const { user } = renderApp("/");
    await screen.findByRole("link", { name: /Buffalo Camp/ });

    await user.selectOptions(screen.getByLabelText("Food at least"), "4");

    await screen.findByRole("link", { name: /Buffalo Camp/ });
    expect(searched.at(-1)).toEqual([{ aspect: "FOOD", min: 4 }]);
  });
});

describe("the list", () => {
  it("says when nothing is here", async () => {
    renderApp("/"); // the default answer: no Places

    expect(await screen.findByText("No Places here yet. Move the map or change the filters.")).toBeInTheDocument();
  });

  it("says why a search failed", async () => {
    server.use(
      api.query("NearbyPlaces", () => HttpResponse.json({ data: null, errors: [{ message: "Search is down" }] })),
    );
    renderApp("/");

    expect(await screen.findByRole("alert")).toHaveTextContent("Search is down");
  });
});

describe("searching inside a Place", () => {
  it("passes the Place to the search, and can be cleared", async () => {
    const searched: unknown[] = [];
    server.use(
      api.query("InsidePlace", () =>
        HttpResponse.json({
          data: {
            place: { id: "00000000-0000-4000-8000-0000000000b1", name: "Maasai Mara", lat: -1.4061, lng: 35.0089 },
          },
        }),
      ),
      api.query("NearbyPlaces", ({ variables }) => {
        searched.push(variables.insidePlaceId ?? null);
        return HttpResponse.json({ data: { nearbyPlaces: [buffalo] } });
      }),
    );
    const { user } = renderApp("/?inside=00000000-0000-4000-8000-0000000000b1");
    await screen.findByRole("link", { name: /Buffalo Camp/ });
    expect(searched.at(-1)).toBe("00000000-0000-4000-8000-0000000000b1");

    await user.click(screen.getByRole("link", { name: "Search everywhere" }));

    await screen.findByRole("link", { name: /Buffalo Camp/ });
    expect(searched.at(-1)).toBeNull();
  });

  it("centres the map on the Place and names it", async () => {
    const searched: { lat: number; lng: number }[] = [];
    server.use(
      api.query("InsidePlace", () =>
        HttpResponse.json({
          data: {
            place: { id: "00000000-0000-4000-8000-0000000000b1", name: "Maasai Mara", lat: -1.4061, lng: 35.0089 },
          },
        }),
      ),
      api.query("NearbyPlaces", ({ variables }) => {
        searched.push({ lat: variables.lat, lng: variables.lng });
        return HttpResponse.json({ data: { nearbyPlaces: [buffalo] } });
      }),
    );
    renderApp("/?inside=00000000-0000-4000-8000-0000000000b1");

    expect(await screen.findByText(/Searching inside Maasai Mara/)).toBeInTheDocument();
    await screen.findByRole("link", { name: /Buffalo Camp/ });
    expect(searched.at(-1)).toEqual({ lat: -1.4061, lng: 35.0089 });
  });

  it("ignores a malformed Place link and searches everywhere", async () => {
    const searched: unknown[] = [];
    server.use(
      api.query("NearbyPlaces", ({ variables }) => {
        searched.push(variables.insidePlaceId ?? null);
        return variables.insidePlaceId
          ? HttpResponse.json({ data: null, errors: [{ message: "Value cannot represent a UUID" }] })
          : HttpResponse.json({ data: { nearbyPlaces: [buffalo] } });
      }),
    );
    renderApp("/?inside=foo");

    await screen.findByRole("link", { name: /Buffalo Camp/ });
    expect(searched).not.toContain("foo");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("while a new search loads", () => {
  it("keeps showing the last results instead of emptying the map and list", async () => {
    server.use(
      api.query("NearbyPlaces", async ({ variables }) => {
        if (variables.lat === -1) {
          await delay(300);
          return HttpResponse.json({ data: { nearbyPlaces: [market] } });
        }
        return HttpResponse.json({ data: { nearbyPlaces: [buffalo] } });
      }),
    );
    renderApp("/");
    await screen.findByRole("link", { name: /Buffalo Camp/ });

    act(() => maps[0]!.moveTo(-1, 36));

    await delay(50); // the new search is in flight
    expect(screen.getByRole("link", { name: /Buffalo Camp/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Buffalo Camp, Safe" })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: /City Market/ })).toBeInTheDocument();
  });
});

describe("from the map", () => {
  it("you can go to add a Place", async () => {
    renderApp("/");

    expect(await screen.findByRole("link", { name: "Add a Place" })).toHaveAttribute("href", "/places/new");
  });
});
