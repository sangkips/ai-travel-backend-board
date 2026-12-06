import { act, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { maps } from "@/test/fakeMaplibre";
import { renderApp } from "@/test/renderApp";
import { api, server } from "@/test/server";

const NEW_ID = "00000000-0000-4000-8000-0000000000c1";
const MARA = "00000000-0000-4000-8000-0000000000b1";
const TRIANGLE = "00000000-0000-4000-8000-0000000000b3";
const me = { id: "u1", name: "Amina Otieno", role: "TOURIST", isModerator: false };

/** Signed in, with nothing suggested and no Possible Duplicates unless a test says otherwise. */
function signedIn() {
  localStorage.setItem("safetrail.token", "token-1");
  server.use(
    api.query("Me", () => HttpResponse.json({ data: { me } })),
    api.query("SuggestedParentPlaces", () => HttpResponse.json({ data: { suggestedParentPlaces: [] } })),
    api.query("PossibleDuplicates", () => HttpResponse.json({ data: { possibleDuplicates: [] } })),
    api.query("Place", () => HttpResponse.json({ data: { place: null } })),
  );
}

/** Step 1: click the map where the Place is, then confirm the pin. */
async function dropPin(user: ReturnType<typeof renderApp>["user"], lat: number, lng: number, map = maps.at(-1)!) {
  act(() => map.clickAt(lat, lng));
  await user.click(screen.getByRole("button", { name: "Confirm pin" }));
  await screen.findByRole("heading", { name: "Name the Place." });
}

describe("adding a Place", () => {
  it("asks a signed-out visitor to sign in first", async () => {
    renderApp("/places/new");

    expect(await screen.findByRole("link", { name: "Sign in to add a Place" })).toHaveAttribute("href", "/sign-in");
  });

  it("doesn't ask a visitor with a stored token to sign in while their sign-in can't be checked", async () => {
    localStorage.setItem("safetrail.token", "token-1");
    server.use(api.query("Me", () => HttpResponse.error()));
    renderApp("/places/new");

    await screen.findByRole("status"); // the problem checking sign-in
    expect(screen.queryByRole("link", { name: "Sign in to add a Place" })).not.toBeInTheDocument();
  });

  it("adds a Place in two steps: drop a pin and confirm it, then name it; and opens it", async () => {
    signedIn();
    const created: unknown[] = [];
    server.use(
      api.mutation("CreatePlace", ({ variables }) => {
        created.push(variables.data);
        return HttpResponse.json({ data: { createPlace: { id: NEW_ID } } });
      }),
    );
    const { user, router } = renderApp("/places/new");
    expect(await screen.findByRole("heading", { name: "Drop a pin." })).toBeInTheDocument();
    await screen.findByRole("region", { name: "Map of Places" });
    expect(screen.queryByLabelText("Name")).not.toBeInTheDocument(); // named in step 2

    act(() => maps[0]!.clickAt(-1.289, 36.816));
    await user.click(screen.getByRole("button", { name: "Confirm pin" }));
    expect(await screen.findByRole("heading", { name: "Name the Place." })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Map of Places" })).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Name"), "Uhuru Park");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Attraction");
    await user.click(screen.getByRole("button", { name: "Add Place" }));

    await expect.poll(() => router.state.location.pathname).toBe(`/places/${NEW_ID}`);
    expect(created).toEqual([
      { name: "Uhuru Park", lat: -1.289, lng: 36.816, kind: "ATTRACTION", parentPlaceId: null },
    ]);
  });

  it("shows the new Place on the map you go back to", async () => {
    signedIn();
    let added = false;
    const searched: number[] = [];
    const uhuru = {
      id: NEW_ID,
      name: "Uhuru Park",
      kind: "ATTRACTION",
      lat: -1.289,
      lng: 36.816,
      safetyLabel: "UNRATED",
      distanceKm: 0.2,
    };
    server.use(
      api.query("NearbyPlaces", ({ variables }) => {
        searched.push(variables.radiusKm);
        return HttpResponse.json({ data: { nearbyPlaces: added ? [uhuru] : [] } });
      }),
      api.mutation("CreatePlace", () => {
        added = true;
        return HttpResponse.json({ data: { createPlace: { id: NEW_ID } } });
      }),
    );
    const { user, router } = renderApp("/");
    await screen.findByRole("region", { name: "Map of Places" });
    // The loaded map has searched what's in view (its radius reaches the view's corner, not the 10 km start).
    await expect.poll(() => searched.some((radiusKm) => radiusKm !== 10)).toBe(true);
    await user.click(screen.getByRole("link", { name: "Add a Place" }));
    await screen.findByRole("heading", { name: "Drop a pin." });
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.289, 36.816);
    await user.type(screen.getByLabelText("Name"), "Uhuru Park");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Attraction");
    await user.click(screen.getByRole("button", { name: "Add Place" }));
    await expect.poll(() => router.state.location.pathname).toBe(`/places/${NEW_ID}`);

    await user.click(screen.getByRole("link", { name: "SafeTrail" }));

    const list = await screen.findByRole("list", { name: "Places nearby" });
    expect(await within(list).findByText("Uhuru Park")).toBeInTheDocument();
  });

  it("lists the new Place among its Parent Place's Child Places", async () => {
    signedIn();
    let added = false;
    const mara = {
      id: MARA,
      name: "Maasai Mara",
      kind: "PARK_RESERVE",
      safetyLabel: "UNRATED",
      totalReviews: 0,
      aspects: [],
      coverPhoto: null,
      photos: [],
      parentPlace: null,
      childSafetySummary: { safe: 0, caution: 0, avoid: 0, unrated: 1 },
    };
    server.use(
      api.query("SuggestedParentPlaces", () =>
        HttpResponse.json({ data: { suggestedParentPlaces: [{ id: MARA, name: "Maasai Mara" }] } }),
      ),
      api.query("Place", ({ variables }) =>
        HttpResponse.json({
          data: {
            place:
              variables.placeId === MARA
                ? { ...mara, childPlaces: added ? [{ id: NEW_ID, name: "Buffalo Camp", safetyLabel: "UNRATED" }] : [] }
                : null,
          },
        }),
      ),
      api.query("PlaceReviews", () => HttpResponse.json({ data: { placeReviews: [] } })),
      api.mutation("CreatePlace", () => {
        added = true;
        return HttpResponse.json({ data: { createPlace: { id: NEW_ID } } });
      }),
    );
    const { user, router } = renderApp(`/places/${MARA}`);
    await screen.findByRole("heading", { name: "Maasai Mara" });
    await act(() => router.navigate("/places/new"));
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.45, 35.05);
    await user.click(await screen.findByRole("radio", { name: "Inside Maasai Mara" }));
    await user.type(screen.getByLabelText("Name"), "Buffalo Camp");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Camp/Lodge");
    await user.click(screen.getByRole("button", { name: "Add Place" }));
    await expect.poll(() => router.state.location.pathname).toBe(`/places/${NEW_ID}`);

    await act(() => router.navigate(`/places/${MARA}`));

    const inside = await screen.findByRole("list", { name: "Child Places" });
    expect(within(inside).getByRole("link", { name: /Buffalo Camp/ })).toHaveAttribute("href", `/places/${NEW_ID}`);
  });

  it("stops asking for a pin once you drop one", async () => {
    signedIn();
    const { user } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    await user.click(screen.getByRole("button", { name: "Confirm pin" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Click the map to drop a pin where the Place is");

    act(() => maps[0]!.clickAt(-1.289, 36.816));

    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  });

  it("doesn't carry why the Place was refused back to the pin", async () => {
    signedIn();
    server.use(
      api.mutation("CreatePlace", () =>
        HttpResponse.json({ data: null, errors: [{ message: 'You\'ve already added a Place called "Uhuru Park"' }] }),
      ),
    );
    const { user } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.289, 36.816);
    await user.type(screen.getByLabelText("Name"), "Uhuru Park");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Attraction");
    await user.click(screen.getByRole("button", { name: "Add Place" }));
    await screen.findByRole("alert");

    await user.click(screen.getByRole("button", { name: "Change pin" }));

    await screen.findByRole("heading", { name: "Drop a pin." });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("goes back to the pin with the browser's Back, and forward again, keeping what you entered", async () => {
    signedIn();
    const { user, router } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.289, 36.816);
    await user.type(screen.getByLabelText("Name"), "Uhuru Park");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Attraction");

    await act(() => router.navigate(-1)); // the browser's Back

    expect(await screen.findByRole("heading", { name: "Drop a pin." })).toBeInTheDocument();
    expect(screen.getByText(/Pin at -1\.28900, 36\.81600/)).toBeInTheDocument();

    await act(() => router.navigate(1)); // and Forward

    expect(await screen.findByRole("heading", { name: "Name the Place." })).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("Uhuru Park");
    expect(screen.getByLabelText("Place Kind")).toHaveValue("ATTRACTION");
  });

  it("doesn't carry why the Place was refused back to the pin with the browser's Back", async () => {
    signedIn();
    server.use(
      api.mutation("CreatePlace", () =>
        HttpResponse.json({ data: null, errors: [{ message: 'You\'ve already added a Place called "Uhuru Park"' }] }),
      ),
    );
    const { user, router } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.289, 36.816);
    await user.type(screen.getByLabelText("Name"), "Uhuru Park");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Attraction");
    await user.click(screen.getByRole("button", { name: "Add Place" }));
    await screen.findByRole("alert");

    await act(() => router.navigate(-1));

    await screen.findByRole("heading", { name: "Drop a pin." });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("doesn't show the refusal again when Forward returns to the name", async () => {
    signedIn();
    server.use(
      api.mutation("CreatePlace", () =>
        HttpResponse.json({ data: null, errors: [{ message: 'You\'ve already added a Place called "Uhuru Park"' }] }),
      ),
    );
    const { user, router } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.289, 36.816);
    await user.type(screen.getByLabelText("Name"), "Uhuru Park");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Attraction");
    await user.click(screen.getByRole("button", { name: "Add Place" }));
    await screen.findByRole("alert");
    await user.click(screen.getByRole("button", { name: "Change pin" }));
    await screen.findByRole("heading", { name: "Drop a pin." });

    await act(() => router.navigate(1));

    await screen.findByRole("heading", { name: "Name the Place." });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("asks to confirm the pin when step 2's link is opened without one", async () => {
    signedIn();
    renderApp("/places/new?step=name"); // e.g. Back from a Possible Duplicate's page, or a reload

    await screen.findByRole("region", { name: "Map of Places" });
    act(() => maps[0]!.clickAt(-1.289, 36.816));

    expect(await screen.findByRole("button", { name: "Confirm pin" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Drop a pin." })).toBeInTheDocument();
  });

  it("asks to confirm a pin moved after Back before Forward goes on to name it", async () => {
    signedIn();
    const { user, router } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.289, 36.816);
    await act(() => router.navigate(-1));
    await screen.findByRole("region", { name: "Map of Places" });

    act(() => maps.at(-1)!.clickAt(-1.3, 36.8)); // moved
    await act(() => router.navigate(1));

    expect(await screen.findByRole("heading", { name: "Drop a pin." })).toBeInTheDocument();
    expect(screen.getByText(/Pin at -1\.30000, 36\.80000/)).toBeInTheDocument();
  });

  it("starts a new Place from the Main navigation's Add a Place link", async () => {
    signedIn();
    const { user } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.289, 36.816);
    await user.type(screen.getByLabelText("Name"), "Uhuru Park");

    await user.click(
      within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", { name: "Add a Place" }),
    );

    expect(await screen.findByRole("heading", { name: "Drop a pin." })).toBeInTheDocument();
    expect(screen.getByText("No pin yet.")).toBeInTheDocument();
    await dropPin(user, -1.3, 36.8);
    expect(screen.getByLabelText("Name")).toHaveValue("");
  });

  it("starts a new Place from the Add a Place link on step 1 too", async () => {
    signedIn();
    const { user, router } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.289, 36.816);
    await user.type(screen.getByLabelText("Name"), "Uhuru Park");
    await act(() => router.navigate(-1)); // back on step 1, at /places/new
    await screen.findByRole("heading", { name: "Drop a pin." });

    await user.click(
      within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", { name: "Add a Place" }),
    );

    expect(await screen.findByText("No pin yet.")).toBeInTheDocument();
  });

  it("opens the map on the pin when Back returns to it", async () => {
    signedIn();
    const { user, router } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.25, 36.75); // off the map's Nairobi start

    await act(() => router.navigate(-1));
    await screen.findByRole("region", { name: "Map of Places" });

    expect(maps.at(-1)!.getCenter()).toEqual({ lat: -1.25, lng: 36.75 });
  });

  it("leaves the map where it is when you drop the pin", async () => {
    signedIn();
    renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    const before = { ...maps[0]!.getCenter() };

    act(() => maps[0]!.clickAt(-1.25, 36.75)); // near the edge of the view

    expect(await screen.findByText(/Pin at -1\.25000, 36\.75000/)).toBeInTheDocument();
    expect(maps[0]!.getCenter()).toEqual(before);
  });

  it("asks for a pin before going on to name the Place", async () => {
    signedIn();
    const { user } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });

    await user.click(screen.getByRole("button", { name: "Confirm pin" }));

    expect(screen.getByRole("heading", { name: "Drop a pin." })).toBeInTheDocument();
    expect(await screen.findByRole("alert")).toHaveTextContent("Click the map to drop a pin where the Place is");
  });

  it("offers the Places whose Boundary covers the pin as its Parent Place, and adds it inside the one chosen", async () => {
    signedIn();
    const asked: unknown[] = [];
    const created: { parentPlaceId: string | null }[] = [];
    server.use(
      api.query("SuggestedParentPlaces", ({ variables }) => {
        asked.push({ lat: variables.lat, lng: variables.lng });
        return HttpResponse.json({
          data: {
            suggestedParentPlaces: [
              { id: TRIANGLE, name: "Mara Triangle" },
              { id: MARA, name: "Maasai Mara" },
            ],
          },
        });
      }),
      api.mutation("CreatePlace", ({ variables }) => {
        created.push(variables.data);
        return HttpResponse.json({ data: { createPlace: { id: NEW_ID } } });
      }),
    );
    const { user } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });

    await dropPin(user, -1.45, 35.05);
    expect(await screen.findByRole("radio", { name: "Not inside another Place" })).toBeChecked();
    await user.click(screen.getByRole("radio", { name: "Inside Maasai Mara" }));
    await user.type(screen.getByLabelText("Name"), "Buffalo Camp");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Camp/Lodge");
    await user.click(screen.getByRole("button", { name: "Add Place" }));

    await expect.poll(() => created.length).toBe(1);
    expect(created[0]!.parentPlaceId).toBe(MARA);
    expect(asked.at(-1)).toEqual({ lat: -1.45, lng: 35.05 });
  });

  it("drops a chosen Parent Place that no longer covers the moved pin", async () => {
    signedIn();
    const created: { parentPlaceId: string | null }[] = [];
    server.use(
      api.query("SuggestedParentPlaces", ({ variables }) =>
        HttpResponse.json({
          data: { suggestedParentPlaces: variables.lat < -1.4 ? [{ id: MARA, name: "Maasai Mara" }] : [] },
        }),
      ),
      api.mutation("CreatePlace", ({ variables }) => {
        created.push(variables.data);
        return HttpResponse.json({ data: { createPlace: { id: NEW_ID } } });
      }),
    );
    const { user } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.45, 35.05);
    await user.click(await screen.findByRole("radio", { name: "Inside Maasai Mara" }));

    await user.click(screen.getByRole("button", { name: "Change pin" }));
    await dropPin(user, -1.29, 36.82); // now in Nairobi, outside the Mara
    await expect.poll(() => screen.queryByRole("radio", { name: "Inside Maasai Mara" })).toBeNull();
    await user.type(screen.getByLabelText("Name"), "Uhuru Park");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Attraction");
    await user.click(screen.getByRole("button", { name: "Add Place" }));

    await expect.poll(() => created.length).toBe(1);
    expect(created[0]!.parentPlaceId).toBeNull();
  });

  it("keeps the chosen Parent Place while the suggestions for a moved pin load", async () => {
    signedIn();
    const created: { parentPlaceId: string | null }[] = [];
    let answerMovedPin = () => {};
    const movedPinAnswered = new Promise<void>((resolve) => (answerMovedPin = resolve));
    server.use(
      api.query("SuggestedParentPlaces", async ({ variables }) => {
        if (variables.lat !== -1.45) await movedPinAnswered;
        return HttpResponse.json({ data: { suggestedParentPlaces: [{ id: MARA, name: "Maasai Mara" }] } });
      }),
      api.mutation("CreatePlace", ({ variables }) => {
        created.push(variables.data);
        return HttpResponse.json({ data: { createPlace: { id: NEW_ID } } });
      }),
    );
    const { user } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });
    await dropPin(user, -1.45, 35.05);
    await user.click(await screen.findByRole("radio", { name: "Inside Maasai Mara" }));
    await user.type(screen.getByLabelText("Name"), "Buffalo Camp");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Camp/Lodge");

    await user.click(screen.getByRole("button", { name: "Change pin" }));
    await dropPin(user, -1.46, 35.06); // nudged, still inside the Mara
    await user.click(screen.getByRole("button", { name: "Add Place" }));
    answerMovedPin();
    await screen.findByRole("radio", { name: "Inside Maasai Mara" });
    await user.click(screen.getByRole("button", { name: "Add Place" }));

    await expect.poll(() => created.length).toBeGreaterThan(0);
    expect(created).toEqual([expect.objectContaining({ parentPlaceId: MARA })]);
  });

  it("says so when the Parent Places for the pin can't be found", async () => {
    signedIn();
    server.use(api.query("SuggestedParentPlaces", () => HttpResponse.error()));
    const { user } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });

    await dropPin(user, -1.45, 35.05);

    expect(await screen.findByRole("alert")).toHaveTextContent(/Parent Place/);
  });

  it("shows Possible Duplicates for the name and pin before you add it", async () => {
    signedIn();
    const DUPLICATE = "00000000-0000-4000-8000-0000000000d1";
    const asked: unknown[] = [];
    server.use(
      api.query("PossibleDuplicates", ({ variables }) => {
        asked.push(variables);
        return HttpResponse.json({
          data: {
            possibleDuplicates:
              variables.name === "Buffalo Camp"
                ? [{ id: DUPLICATE, name: "Buffalo Camp Mara", safetyLabel: "SAFE" }]
                : [],
          },
        });
      }),
    );
    const { user } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });

    await dropPin(user, -1.45, 35.05);
    await user.type(screen.getByLabelText("Name"), "Buffalo Camp");

    const duplicates = await screen.findByRole("list", { name: "This may already be on SafeTrail" });
    expect(duplicates).toContainElement(screen.getByRole("link", { name: /Buffalo Camp Mara/ }));
    expect(screen.getByRole("link", { name: /Buffalo Camp Mara/ })).toHaveAttribute("href", `/places/${DUPLICATE}`);
    expect(asked.at(-1)).toEqual({ name: "Buffalo Camp", lat: -1.45, lng: 35.05, parentPlaceId: null });
    expect(screen.getByRole("button", { name: "Add Place" })).toBeEnabled(); // it only suggests
  });

  it("signs you out when the API says your session has ended", async () => {
    signedIn();
    server.use(
      api.mutation("CreatePlace", () =>
        HttpResponse.json({ data: null, errors: [{ message: "Authentication required" }] }),
      ),
    );
    const { user } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });

    await dropPin(user, -1.289, 36.816);
    await user.type(screen.getByLabelText("Name"), "Uhuru Park");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Attraction");
    await user.click(screen.getByRole("button", { name: "Add Place" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Your session has ended. Sign in again.");
    expect(screen.getByRole("link", { name: "Sign in" })).toBeInTheDocument();
  });

  it("shows why the API refused the Place", async () => {
    // Regression guard (mutation-verified): the form reports createPlace's error.
    signedIn();
    server.use(
      api.mutation("CreatePlace", () =>
        HttpResponse.json({ data: null, errors: [{ message: 'You\'ve already added a Place called "Uhuru Park"' }] }),
      ),
    );
    const { user } = renderApp("/places/new");
    await screen.findByRole("region", { name: "Map of Places" });

    await dropPin(user, -1.289, 36.816);
    await user.type(screen.getByLabelText("Name"), "Uhuru Park");
    await user.selectOptions(screen.getByLabelText("Place Kind"), "Attraction");
    await user.click(screen.getByRole("button", { name: "Add Place" }));

    expect(await screen.findByRole("alert")).toHaveTextContent('You\'ve already added a Place called "Uhuru Park"');
  });
});
