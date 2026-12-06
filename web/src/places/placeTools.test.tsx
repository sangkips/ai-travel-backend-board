import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { maps } from "@/test/fakeMaplibre";
import { renderApp } from "@/test/renderApp";
import { api, server } from "@/test/server";

const PLACE = "00000000-0000-4000-8000-0000000000b1";
const moderator = { id: "m1", name: "Wanjiru Mod", role: "TOURIST", isModerator: true };

const reserve = { __typename: "GQLPlace", id: PLACE, name: "Nairobi National Park", lat: -1.37, lng: 36.85 };

function signedInAs(user: object, boundary: { lat: number; lng: number }[] | null = null) {
  localStorage.setItem("safetrail.token", "token-1");
  server.use(
    api.query("Me", () => HttpResponse.json({ data: { me: user } })),
    api.query("PlaceBoundary", () => HttpResponse.json({ data: { place: { ...reserve, boundary } } })),
  );
}

describe("the Boundary editor", () => {
  it("lets a Moderator draw a Place's Boundary by clicking its corners, and save it", async () => {
    signedInAs(moderator);
    const saved: unknown[] = [];
    server.use(
      api.mutation("SetBoundary", ({ variables }) => {
        saved.push(variables);
        return HttpResponse.json({ data: { setBoundary: { ...reserve, boundary: variables.points } } });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}/boundary`);
    expect(await screen.findByRole("heading", { name: "Boundary of Nairobi National Park" })).toBeInTheDocument();
    await waitFor(() => expect(maps).toHaveLength(1));

    maps[0]!.clickAt(-1.3, 36.8);
    maps[0]!.clickAt(-1.3, 36.95);
    maps[0]!.clickAt(-1.45, 36.9);
    await waitFor(() =>
      expect(within(screen.getByRole("list", { name: "Corners" })).getAllByRole("listitem")).toHaveLength(3),
    );
    await user.click(screen.getByRole("button", { name: "Save Boundary" }));

    expect(await screen.findByText("Boundary saved.")).toBeInTheDocument();
    expect(saved).toEqual([
      {
        placeId: PLACE,
        points: [
          { lat: -1.3, lng: 36.8 },
          { lat: -1.3, lng: 36.95 },
          { lat: -1.45, lng: 36.9 },
        ],
      },
    ]);
  });

  it("starts from the Place's current Boundary", async () => {
    signedInAs(moderator, [
      { lat: -1.3, lng: 36.8 },
      { lat: -1.3, lng: 36.95 },
      { lat: -1.45, lng: 36.9 },
    ]);
    renderApp(`/places/${PLACE}/boundary`);

    const corners = await screen.findByRole("list", { name: "Corners" });
    await waitFor(() => expect(within(corners).getAllByRole("listitem")).toHaveLength(3));
    expect(within(corners).getAllByRole("listitem")[2]).toHaveTextContent("-1.45000, 36.90000");
    expect(await screen.findByRole("img", { name: "Corner 3" })).toBeInTheDocument(); // on the map
  });

  it("takes back the last corner with Undo, and every corner with Clear", async () => {
    signedInAs(moderator, [
      { lat: -1.3, lng: 36.8 },
      { lat: -1.3, lng: 36.95 },
      { lat: -1.45, lng: 36.9 },
    ]);
    const { user } = renderApp(`/places/${PLACE}/boundary`);
    const corners = await screen.findByRole("list", { name: "Corners" });

    await user.click(await screen.findByRole("button", { name: "Undo last corner" }));
    expect(within(corners).getAllByRole("listitem")).toHaveLength(2);
    expect(screen.queryByRole("img", { name: "Corner 3" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Clear" }));
    expect(within(corners).queryAllByRole("listitem")).toHaveLength(0);
  });

  it("removes a Place's Boundary", async () => {
    signedInAs(moderator, [
      { lat: -1.3, lng: 36.8 },
      { lat: -1.3, lng: 36.95 },
      { lat: -1.45, lng: 36.9 },
    ]);
    const saved: unknown[] = [];
    server.use(
      api.mutation("SetBoundary", ({ variables }) => {
        saved.push(variables);
        return HttpResponse.json({ data: { setBoundary: { ...reserve, boundary: null } } });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}/boundary`);

    await user.click(await screen.findByRole("button", { name: "Remove Boundary" }));

    expect(await screen.findByText("Boundary removed.")).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Corners" })).queryAllByRole("listitem")).toHaveLength(0);
    expect(saved).toEqual([{ placeId: PLACE, points: null }]);
  });

  it("needs at least 3 corners to save", async () => {
    signedInAs(moderator);
    renderApp(`/places/${PLACE}/boundary`);
    await screen.findByRole("heading", { name: "Boundary of Nairobi National Park" });
    await waitFor(() => expect(maps).toHaveLength(1));

    maps[0]!.clickAt(-1.3, 36.8);
    maps[0]!.clickAt(-1.3, 36.95);

    await waitFor(() =>
      expect(within(screen.getByRole("list", { name: "Corners" })).getAllByRole("listitem")).toHaveLength(2),
    );
    expect(screen.getByRole("button", { name: "Save Boundary" })).toBeDisabled();
  });

  it("is only for Moderators", async () => {
    signedInAs({ ...moderator, id: "u1", name: "Amina Otieno", isModerator: false });
    renderApp(`/places/${PLACE}/boundary`);

    expect(await screen.findByText("Only Moderators can draw Boundaries.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save Boundary" })).not.toBeInTheDocument();
  });

  it("asks a signed-out visitor to sign in", async () => {
    renderApp(`/places/${PLACE}/boundary`);

    expect(await screen.findByRole("link", { name: "Sign in to draw Boundaries" })).toHaveAttribute("href", "/sign-in");
  });
});

const placePage = {
  ...reserve,
  kind: "PARK_RESERVE",
  safetyLabel: "SAFE",
  isDiscoveredByMe: false,
  aspects: [],
  coverPhoto: null,
  photos: [],
  parentPlace: null,
  childPlaces: [],
  childSafetySummary: { safe: 0, caution: 0, avoid: 0, unrated: 0 },
};

function atThePlace(user: object, place: object = {}) {
  signedInAs(user);
  server.use(
    api.query("Place", () => HttpResponse.json({ data: { place: { ...placePage, ...place } } })),
    api.query("PlaceReviews", () => HttpResponse.json({ data: { placeReviews: [] } })),
    api.query("ParentPlaceChoices", () => HttpResponse.json({ data: { suggestedParentPlaces: [] } })),
  );
}

const visitor = { id: "u1", name: "Amina Otieno", role: "TOURIST", isModerator: false };

describe("the Boundary editor, for a Place that isn't there", () => {
  it("says so for an unknown Place", async () => {
    signedInAs(moderator);
    server.use(api.query("PlaceBoundary", () => HttpResponse.json({ data: { place: null } })));
    renderApp(`/places/${PLACE}/boundary`);

    expect(await screen.findByText("We couldn't find this Place.")).toBeInTheDocument();
  });

  it("says so for a malformed link, without asking the API", async () => {
    signedInAs(moderator);
    let asked = false;
    server.use(
      api.query("PlaceBoundary", () => {
        asked = true;
        return HttpResponse.json({ data: { place: null } });
      }),
    );
    renderApp("/places/not-a-place/boundary");

    expect(await screen.findByText("We couldn't find this Place.")).toBeInTheDocument();
    expect(asked).toBe(false);
  });
});

describe("Place tools on the Place page", () => {
  it("links a Moderator to the Boundary editor", async () => {
    atThePlace(moderator);
    renderApp(`/places/${PLACE}`);

    const tools = await screen.findByRole("region", { name: "Place tools" });
    expect(within(tools).getByRole("link", { name: "Draw Boundary" })).toHaveAttribute(
      "href",
      `/places/${PLACE}/boundary`,
    );
  });

  // Regression guard (mutation-verified): Place tools are only for those who may use them.
  it("offers other visitors no Place tools", async () => {
    atThePlace(visitor);
    renderApp(`/places/${PLACE}`);

    await screen.findByRole("heading", { name: "Nairobi National Park" });
    await screen.findByText("No Reviews yet."); // signed in and loaded
    expect(screen.queryByRole("region", { name: "Place tools" })).not.toBeInTheDocument();
  });

  it("lets a Moderator choose one of the Gallery's Photos as the Cover Photo", async () => {
    const photo = (id: string) => ({
      __typename: "GQLPhoto",
      id,
      url: `https://photos.test/${id}.jpg`,
      thumbnailUrl: `https://photos.test/${id}-thumb.jpg`,
    });
    let cover = photo("p1");
    atThePlace(moderator);
    const chosen: unknown[] = [];
    server.use(
      api.query("Place", () =>
        HttpResponse.json({ data: { place: { ...placePage, coverPhoto: cover, photos: [photo("p1"), photo("p2")] } } }),
      ),
      api.mutation("SetCoverPhoto", ({ variables }) => {
        chosen.push(variables);
        cover = photo("p2");
        return HttpResponse.json({ data: { setCoverPhoto: { ...placePage, coverPhoto: cover } } });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    const gallery = await screen.findByRole("list", { name: "Gallery" });

    await user.click(await within(gallery).findByRole("button", { name: "Make Photo 2 the Cover Photo" }));

    await waitFor(() =>
      expect(screen.getByRole("img", { name: "Cover Photo of Nairobi National Park" })).toHaveAttribute(
        "src",
        "https://photos.test/p2.jpg",
      ),
    );
    expect(chosen).toEqual([{ placeId: PLACE, photoId: "p2" }]);
  });

  it("lets a Moderator go back to the automatic Cover Photo", async () => {
    const cover = { __typename: "GQLPhoto", id: "p2", url: "https://photos.test/p2.jpg" };
    atThePlace(moderator, { coverPhoto: cover });
    const chosen: unknown[] = [];
    server.use(
      api.mutation("SetCoverPhoto", ({ variables }) => {
        chosen.push(variables);
        return HttpResponse.json({
          data: {
            setCoverPhoto: { ...placePage, coverPhoto: { ...cover, id: "p1", url: "https://photos.test/p1.jpg" } },
          },
        });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    const tools = await screen.findByRole("region", { name: "Place tools" });

    await user.click(within(tools).getByRole("button", { name: "Use the automatic Cover Photo" }));

    expect(await within(tools).findByText("The Cover Photo is chosen automatically again.")).toBeInTheDocument();
    expect(chosen).toEqual([{ placeId: PLACE, photoId: null }]);
  });

  it("lets a Moderator move the Place into a Parent Place whose Boundary covers it", async () => {
    const mara = { __typename: "GQLPlace", id: "00000000-0000-4000-8000-0000000000c1", name: "Greater Nairobi" };
    let parentPlace: object | null = null;
    atThePlace(moderator);
    const moves: unknown[] = [];
    server.use(
      api.query("Place", () => HttpResponse.json({ data: { place: { ...placePage, parentPlace } } })),
      api.query("ParentPlaceChoices", ({ variables }) => {
        expect(variables).toEqual({ lat: reserve.lat, lng: reserve.lng });
        // The Place's own Boundary covers it too: it's never offered as its own Parent.
        return HttpResponse.json({ data: { suggestedParentPlaces: [{ ...reserve }, mara] } });
      }),
      api.mutation("SetParentPlace", ({ variables }) => {
        moves.push(variables);
        parentPlace = mara;
        return HttpResponse.json({ data: { setParentPlace: { ...placePage, parentPlace } } });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    const tools = await screen.findByRole("region", { name: "Place tools" });

    const choice = await within(tools).findByLabelText("Parent Place");
    await waitFor(() => expect(within(choice).getAllByRole("option")).toHaveLength(2)); // none, Greater Nairobi
    await user.selectOptions(choice, "Greater Nairobi");
    await user.click(within(tools).getByRole("button", { name: "Move" }));

    expect(await screen.findByRole("link", { name: "Greater Nairobi" })).toHaveAttribute("href", `/places/${mara.id}`);
    expect(await within(tools).findByText("Moved into Greater Nairobi.")).toBeInTheDocument();
    expect(moves).toEqual([{ placeId: PLACE, parentPlaceId: mara.id }]);
  });

  it("lets the Place's Discoverer move it, without the Moderator tools", async () => {
    atThePlace(visitor, { isDiscoveredByMe: true, coverPhoto: { __typename: "GQLPhoto", id: "p1", url: "u" } });
    server.use(api.query("ParentPlaceChoices", () => HttpResponse.json({ data: { suggestedParentPlaces: [] } })));
    renderApp(`/places/${PLACE}`);

    const tools = await screen.findByRole("region", { name: "Place tools" });
    expect(within(tools).getByLabelText("Parent Place")).toBeInTheDocument();
    expect(within(tools).queryByRole("link", { name: "Draw Boundary" })).not.toBeInTheDocument();
    expect(within(tools).queryByRole("button", { name: "Use the automatic Cover Photo" })).not.toBeInTheDocument();
  });

  it("starts each Place's tools afresh when going from one Place to another", async () => {
    const PARENT = "00000000-0000-4000-8000-0000000000c1";
    const parent = { ...placePage, id: PARENT, name: "Greater Nairobi", lat: -1.3, lng: 36.8 };
    const child = { ...placePage, parentPlace: { __typename: "GQLPlace", id: PARENT, name: "Greater Nairobi" } };
    atThePlace(moderator);
    server.use(
      api.query("Place", ({ variables }) =>
        HttpResponse.json({
          data: {
            place:
              variables.placeId === PARENT
                ? {
                    ...parent,
                    childPlaces: [{ __typename: "GQLPlace", id: PLACE, name: reserve.name, safetyLabel: "SAFE" }],
                    childSafetySummary: { safe: 1, caution: 0, avoid: 0, unrated: 0 },
                  }
                : child,
          },
        }),
      ),
      api.query("ParentPlaceChoices", () =>
        HttpResponse.json({
          data: { suggestedParentPlaces: [{ __typename: "GQLPlace", id: PARENT, name: "Greater Nairobi" }] },
        }),
      ),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    await user.click(await screen.findByRole("link", { name: "Greater Nairobi" })); // to the Parent (no Parent of its own)
    await screen.findByRole("heading", { name: "Greater Nairobi" });
    await user.click(await screen.findByRole("link", { name: /Nairobi National Park/ })); // back, from the cache

    await screen.findByRole("heading", { name: "Nairobi National Park" });
    const tools = await screen.findByRole("region", { name: "Place tools" });
    await waitFor(() => expect(within(tools).getByLabelText("Parent Place")).toHaveValue(PARENT));
  });

  it("shows the current Parent Place as chosen, even when its Boundary doesn't cover the Place", async () => {
    const PARENT = "00000000-0000-4000-8000-0000000000c1";
    atThePlace(moderator, { parentPlace: { __typename: "GQLPlace", id: PARENT, name: "Greater Nairobi" } });
    renderApp(`/places/${PLACE}`); // no Parent Places are suggested here

    const choice = await within(await screen.findByRole("region", { name: "Place tools" })).findByLabelText(
      "Parent Place",
    );
    expect(choice).toHaveValue(PARENT);
    expect(within(choice).getByRole("option", { name: "Greater Nairobi" })).toBeInTheDocument();
  });

  it("never offers one of the Place's own Child Places as its Parent", async () => {
    const camp = { __typename: "GQLPlace", id: "00000000-0000-4000-8000-0000000000d1", name: "Big Camp" };
    atThePlace(moderator, {
      childPlaces: [{ ...camp, safetyLabel: "SAFE" }],
      childSafetySummary: { safe: 1, caution: 0, avoid: 0, unrated: 0 },
    });
    server.use(api.query("ParentPlaceChoices", () => HttpResponse.json({ data: { suggestedParentPlaces: [camp] } })));
    renderApp(`/places/${PLACE}`);

    const choice = await within(await screen.findByRole("region", { name: "Place tools" })).findByLabelText(
      "Parent Place",
    );
    await new Promise((resolve) => setTimeout(resolve, 50)); // the choices have loaded
    expect(within(choice).queryByRole("option", { name: "Big Camp" })).not.toBeInTheDocument();
  });

  it("stops saying the Cover Photo is automatic once a Moderator chooses one again", async () => {
    const photo = (id: string) => ({
      __typename: "GQLPhoto",
      id,
      url: `https://photos.test/${id}.jpg`,
      thumbnailUrl: `https://photos.test/${id}-thumb.jpg`,
    });
    let cover = photo("p2");
    atThePlace(moderator);
    server.use(
      api.query("Place", () =>
        HttpResponse.json({ data: { place: { ...placePage, coverPhoto: cover, photos: [photo("p1"), photo("p2")] } } }),
      ),
      api.mutation("SetCoverPhoto", ({ variables }) => {
        cover = photo((variables.photoId as string | null) ?? "p1"); // automatic: the API picks p1
        return HttpResponse.json({ data: { setCoverPhoto: { ...placePage, coverPhoto: cover } } });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    const tools = await screen.findByRole("region", { name: "Place tools" });
    await user.click(within(tools).getByRole("button", { name: "Use the automatic Cover Photo" }));
    await within(tools).findByText("The Cover Photo is chosen automatically again.");

    await user.click(screen.getByRole("button", { name: "Make Photo 2 the Cover Photo" }));

    expect(await within(tools).findByRole("button", { name: "Use the automatic Cover Photo" })).toBeInTheDocument();
    expect(within(tools).queryByText("The Cover Photo is chosen automatically again.")).not.toBeInTheDocument();
  });

  it("asks for the Parent Place choices again after a Boundary changes", async () => {
    atThePlace(moderator);
    let asked = 0;
    server.use(
      api.query("ParentPlaceChoices", () => {
        asked += 1;
        return HttpResponse.json({ data: { suggestedParentPlaces: [] } });
      }),
      api.mutation("SetBoundary", ({ variables }) =>
        HttpResponse.json({ data: { setBoundary: { ...reserve, boundary: variables.points } } }),
      ),
    );
    const { user, router } = renderApp(`/places/${PLACE}`);
    const tools = await screen.findByRole("region", { name: "Place tools" });
    await waitFor(() => expect(asked).toBe(1));

    await user.click(within(tools).getByRole("link", { name: "Draw Boundary" }));
    await screen.findByRole("heading", { name: "Boundary of Nairobi National Park" });
    await waitFor(() => expect(maps).toHaveLength(1));
    maps[0]!.clickAt(-1.3, 36.8);
    maps[0]!.clickAt(-1.3, 36.95);
    maps[0]!.clickAt(-1.45, 36.9);
    await waitFor(() => expect(screen.getByRole("button", { name: "Save Boundary" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "Save Boundary" }));
    await screen.findByText("Boundary saved.");
    await router.navigate(`/places/${PLACE}`);

    await screen.findByRole("region", { name: "Place tools" });
    await waitFor(() => expect(asked).toBe(2));
  });
});
