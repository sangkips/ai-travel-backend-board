import { act, screen, within } from "@testing-library/react";
import { HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { renderApp } from "@/test/renderApp";
import { api, server } from "@/test/server";

const PLACE = "00000000-0000-4000-8000-0000000000a1";
const me = { id: "u1", name: "Amina Otieno", role: "TOURIST", isModerator: false };
const buffaloCamp = {
  id: PLACE,
  name: "Buffalo Camp",
  kind: "CAMP_LODGE",
  safetyLabel: "UNRATED",
  aspects: [],
  coverPhoto: null,
  photos: [],
  parentPlace: null,
  childPlaces: [],
  childSafetySummary: { safe: 0, caution: 0, avoid: 0, unrated: 0 },
};
const mine = {
  id: "r1",
  authorId: "u1",
  authorName: "Amina Otieno",
  roleAtTime: "TOURIST",
  safetyScore: 4,
  text: "Quiet at night",
  visitedOn: "2026-11-20",
  moderationStatus: "PENDING",
  moderationReason: null,
  upvoteCount: 0,
  downvoteCount: 0,
  myVote: null,
};

/** Signed in, at Buffalo Camp, which has no Reviews until one is written. */
function signedIn() {
  localStorage.setItem("safetrail.token", "token-1");
  const written: Record<string, unknown>[] = [];
  server.use(
    api.query("Me", () => HttpResponse.json({ data: { me } })),
    api.query("Place", () => HttpResponse.json({ data: { place: buffaloCamp } })),
    api.query("ReviewedPlace", () => HttpResponse.json({ data: { place: { id: PLACE, name: "Buffalo Camp" } } })),
    api.query("PlaceReviews", () => HttpResponse.json({ data: { placeReviews: written.length ? [mine] : [] } })),
    api.mutation("CreateReview", ({ variables }) => {
      written.push(variables.data);
      return HttpResponse.json({ data: { createReview: { id: "r1" } } });
    }),
  );
  return written;
}

describe("writing a Review", () => {
  it("writes a Review from a Place's page, which then shows it as Pending", async () => {
    const written = signedIn();
    const { user, router } = renderApp(`/places/${PLACE}`);

    await user.click(await screen.findByRole("link", { name: "Write a Review" }));
    expect(await screen.findByRole("heading", { name: "Review Buffalo Camp" })).toBeInTheDocument();
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
    await user.type(screen.getByLabelText("Your Review"), "Quiet at night");
    await user.click(screen.getByRole("button", { name: "Post Review" }));

    await expect.poll(() => router.state.location.pathname).toBe(`/places/${PLACE}`);
    const reviews = await screen.findByRole("list", { name: "Reviews" });
    expect(await within(reviews).findByText("Quiet at night")).toBeInTheDocument();
    expect(within(reviews).getByText("Pending: only you can see it")).toBeInTheDocument();
    expect(written).toEqual([
      {
        placeId: PLACE,
        safetyScore: 4,
        tourismType: "NATURE",
        text: "Quiet at night",
        visitedOn: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/), // today: see the next test
        foodRating: null,
        cleanlinessRating: null,
        valueRating: null,
        accessibilityRating: null,
        transportRating: null,
      },
    ]);
  });

  it("sends the optional Aspect Ratings you give and the day you visited", async () => {
    const written = signedIn();
    const { user } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });

    const rate = (aspect: string, score: string) =>
      user.click(within(screen.getByRole("radiogroup", { name: aspect })).getByRole("radio", { name: score }));
    await rate("Safety", "5");
    await rate("Food", "3");
    await rate("Transport", "2");
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Family");
    await user.type(screen.getByLabelText("Day you visited"), "2026-11-20");
    await user.click(screen.getByRole("button", { name: "Post Review" }));

    await expect.poll(() => written.length).toBe(1);
    expect(written[0]).toMatchObject({
      safetyScore: 5,
      tourismType: "FAMILY",
      text: null,
      visitedOn: "2026-11-20",
      foodRating: 3,
      cleanlinessRating: null,
      valueRating: null,
      accessibilityRating: null,
      transportRating: 2,
    });
    expect(
      within(screen.getByRole("radiogroup", { name: "Cleanliness" })).getByRole("radio", { name: "Not rated" }),
    ).toBeChecked();
  });

  it("asks a signed-out visitor to sign in first", async () => {
    // Regression guard (mutation-verified): written before its test, by mistake.
    renderApp(`/places/${PLACE}/review`);

    expect(await screen.findByRole("link", { name: "Sign in to write a Review" })).toHaveAttribute("href", "/sign-in");
  });

  it("shows why the API refused the Review, and stays on the form", async () => {
    // Regression guard (mutation-verified): written before its test, by mistake.
    signedIn();
    server.use(
      api.mutation("CreateReview", () =>
        HttpResponse.json({ data: null, errors: [{ message: "Visit date cannot be in the future" }] }),
      ),
    );
    const { user, router } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });

    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
    await user.click(screen.getByRole("button", { name: "Post Review" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Visit date cannot be in the future");
    expect(router.state.location.pathname).toBe(`/places/${PLACE}/review`);
  });

  it("doesn't ask a visitor with a stored token to sign in while their sign-in can't be checked", async () => {
    // Regression guard (mutation-verified): written before its test, by mistake.
    localStorage.setItem("safetrail.token", "token-1");
    server.use(api.query("Me", () => HttpResponse.error()));
    renderApp(`/places/${PLACE}/review`);

    await screen.findByRole("status"); // the problem checking sign-in
    expect(screen.queryByRole("link", { name: "Sign in to write a Review" })).not.toBeInTheDocument();
  });

  it("shows the new Review in My Reviews, even if you'd looked there before", async () => {
    signedIn();
    let written = false;
    const myReview = {
      ...mine,
      placeId: PLACE,
      placeName: "Buffalo Camp",
      photos: [],
    };
    server.use(
      api.query("MyReviews", () => HttpResponse.json({ data: { myReviews: written ? [myReview] : [] } })),
      api.mutation("CreateReview", () => {
        written = true;
        return HttpResponse.json({ data: { createReview: { id: "r1" } } });
      }),
    );
    const { user, router } = renderApp("/my-reviews");
    expect(await screen.findByText("You haven't written a Review yet.")).toBeInTheDocument();

    await act(() => router.navigate(`/places/${PLACE}/review`));
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
    await user.click(screen.getByRole("button", { name: "Post Review" }));
    await expect.poll(() => router.state.location.pathname).toBe(`/places/${PLACE}`);
    await user.click(screen.getByRole("link", { name: "My Reviews" }));

    const list = await screen.findByRole("list", { name: "My Reviews" });
    expect(await within(list).findByText("Quiet at night")).toBeInTheDocument();
  });

  it("shows the Place's new Safety Label when a Review without text is published at once", async () => {
    signedIn();
    let written = false;
    server.use(
      api.query("Place", () =>
        HttpResponse.json({ data: { place: { ...buffaloCamp, safetyLabel: written ? "SAFE" : "UNRATED" } } }),
      ),
      api.mutation("CreateReview", () => {
        written = true;
        return HttpResponse.json({ data: { createReview: { id: "r1" } } });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    expect(await screen.findByText("Unrated")).toBeInTheDocument();

    await user.click(screen.getByRole("link", { name: "Write a Review" }));
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "5" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
    await user.click(screen.getByRole("button", { name: "Post Review" }));

    expect(await screen.findByText("Safe")).toBeInTheDocument();
  });

  it("records the visit as today, your own date, when you leave the day empty", async () => {
    // 21:00 on 5 Dec here; the API's clock may already be on the 6th.
    vi.useFakeTimers({ toFake: ["Date"], now: new Date(2026, 11, 5, 21, 0) });
    try {
      const written = signedIn();
      const { user } = renderApp(`/places/${PLACE}/review`);
      await screen.findByRole("heading", { name: "Review Buffalo Camp" });

      await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
      await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
      await user.click(screen.getByRole("button", { name: "Post Review" }));

      await expect.poll(() => written.length).toBe(1);
      expect(written[0]).toMatchObject({ visitedOn: "2026-12-05" });
    } finally {
      vi.useRealTimers();
    }
  });

  it("says when the Place to review can't be found, instead of offering the form", async () => {
    signedIn();
    server.use(api.query("ReviewedPlace", () => HttpResponse.json({ data: { place: null } })));
    renderApp(`/places/${PLACE}/review`);

    expect(await screen.findByText("We couldn't find this Place.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Post Review" })).not.toBeInTheDocument();
  });

  it("doesn't ask the API about a malformed Place link", async () => {
    signedIn();
    renderApp("/places/not-a-place/review");

    expect(await screen.findByText("We couldn't find this Place.")).toBeInTheDocument();
  });
});
