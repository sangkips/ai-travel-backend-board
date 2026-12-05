import { act, screen, within } from "@testing-library/react";
import { delay, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { api, server } from "@/test/server";
import { renderApp } from "@/test/renderApp";

// Place ids are UUIDs (a malformed one is "not found" without asking the API).

const aspects = [
  { aspect: "SAFETY", average: 4.3, ratingCount: 12 },
  { aspect: "FOOD", average: 3.8, ratingCount: 5 },
  { aspect: "TRANSPORT", average: 4, ratingCount: 1 },
  { aspect: "CLEANLINESS", average: null, ratingCount: 2 },
  { aspect: "VALUE", average: null, ratingCount: 0 },
  { aspect: "ACCESSIBILITY", average: null, ratingCount: 0 },
];

export const buffaloCamp = {
  id: "00000000-0000-4000-8000-0000000000a1",
  name: "Buffalo Camp",
  kind: "CAMP_LODGE",
  safetyLabel: "SAFE",
  totalReviews: 12,
  aspects,
  coverPhoto: null,
  photos: [],
  parentPlace: null,
  childPlaces: [],
  childSafetySummary: { safe: 0, caution: 0, avoid: 0, unrated: 0 },
};

function answer(place: object | null, reviews: object[] = []) {
  server.use(
    api.query("Place", () => HttpResponse.json({ data: { place } })),
    api.query("PlaceReviews", () => HttpResponse.json({ data: { placeReviews: reviews } })),
  );
}

describe("a Place's page", () => {
  it("shows its Kind, Safety Label and each Aspect's rating", async () => {
    answer(buffaloCamp);
    renderApp("/places/00000000-0000-4000-8000-0000000000a1");

    expect(await screen.findByRole("heading", { name: "Buffalo Camp" })).toBeInTheDocument();
    expect(screen.getByText("Camp/Lodge")).toBeInTheDocument();
    expect(screen.getByText("Safe")).toBeInTheDocument();
    const ratings = screen.getByRole("list", { name: "Ratings" });
    expect(within(ratings).getByText("Safety").closest("li")).toHaveTextContent("Safety4.3 from 12 ratings");
    expect(within(ratings).getByText("Food").closest("li")).toHaveTextContent("Food3.8 from 5 ratings");
    expect(within(ratings).getByText("Cleanliness").closest("li")).toHaveTextContent("CleanlinessUnrated");
    expect(within(ratings).getByText("Transport").closest("li")).toHaveTextContent(/^Transport4\.0 from 1 rating$/);
  });

  it("says when there's no such Place", async () => {
    answer(null);
    renderApp("/places/3f2a6c1e-0000-4000-8000-000000000000");

    expect(await screen.findByText("We couldn't find this Place.")).toBeInTheDocument();
  });

  it("lists its Reviews ten at a time", async () => {
    const review = (n: number) => ({
      id: `r${n}`,
      authorId: `u${n + 100}`,
      authorName: `Reviewer ${n}`,
      roleAtTime: "TOURIST",
      safetyScore: 4,
      text: `Visit ${n}`,
      visitedOn: "2026-11-01",
      moderationStatus: "APPROVED",
      moderationReason: null,
      upvoteCount: 0,
      downvoteCount: 0,
      myVote: null,
    });
    const offsets: number[] = [];
    server.use(
      api.query("Place", () => HttpResponse.json({ data: { place: buffaloCamp } })),
      api.query("PlaceReviews", ({ variables }) => {
        offsets.push(variables.offset);
        const page = variables.offset === 0 ? Array.from({ length: 10 }, (_, i) => review(i + 1)) : [review(11)];
        return HttpResponse.json({ data: { placeReviews: page } });
      }),
    );
    const { user } = renderApp("/places/00000000-0000-4000-8000-0000000000a1");

    const reviews = await screen.findByRole("list", { name: "Reviews" });
    expect(await within(reviews).findAllByRole("listitem")).toHaveLength(10);
    expect(within(reviews).getByText("Visit 1").closest("li")).toHaveTextContent("Reviewer 1");

    await user.click(screen.getByRole("button", { name: "Show more reviews" }));

    expect(await within(reviews).findByText("Visit 11")).toBeInTheDocument();
    expect(offsets).toEqual([0, 10]);
    expect(screen.queryByRole("button", { name: "Show more reviews" })).not.toBeInTheDocument();
  });

  it("shows the Moderation Status of your own Reviews that aren't public yet", async () => {
    const mine = {
      id: "r1",
      authorId: "u1",
      authorName: "Me",
      roleAtTime: "TOURIST",
      safetyScore: 2,
      text: "Call 0712 345 678",
      visitedOn: "2026-11-01",
      upvoteCount: 0,
      downvoteCount: 0,
      myVote: null,
    };
    answer(buffaloCamp, [
      { ...mine, moderationStatus: "REJECTED", moderationReason: "Contains a phone number" },
      { ...mine, id: "r2", text: "Lovely", moderationStatus: "PENDING", moderationReason: null },
    ]);
    renderApp("/places/00000000-0000-4000-8000-0000000000a1");

    const reviews = await screen.findByRole("list", { name: "Reviews" });
    expect((await within(reviews).findByText("Call 0712 345 678")).closest("li")).toHaveTextContent(
      "Rejected: Contains a phone number",
    );
    expect(within(reviews).getByText("Lovely").closest("li")).toHaveTextContent("Pending: only you can see it");
  });

  it("shows its Cover Photo and Gallery", async () => {
    const photo = (n: number) => ({
      id: `ph${n}`,
      url: `https://photos.example/photos/ph${n}`,
      thumbnailUrl: `https://photos.example/thumbnails/ph${n}`,
    });
    answer({ ...buffaloCamp, coverPhoto: photo(1), photos: [photo(1), photo(2)] });
    renderApp("/places/00000000-0000-4000-8000-0000000000a1");

    expect(await screen.findByRole("img", { name: "Cover Photo of Buffalo Camp" })).toHaveAttribute(
      "src",
      "https://photos.example/photos/ph1",
    );
    const gallery = screen.getByRole("list", { name: "Gallery" });
    const links = within(gallery).getAllByRole("link");
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      "https://photos.example/photos/ph1",
      "https://photos.example/photos/ph2",
    ]);
    expect(within(gallery).getAllByRole("img")[1]).toHaveAttribute("src", "https://photos.example/thumbnails/ph2");
  });

  it("links its Parent Place and lists its Child Places", async () => {
    answer({
      ...buffaloCamp,
      id: "00000000-0000-4000-8000-0000000000b1",
      name: "Maasai Mara",
      kind: "PARK_RESERVE",
      parentPlace: { id: "00000000-0000-4000-8000-0000000000b2", name: "Narok County" },
      childPlaces: [
        { id: "00000000-0000-4000-8000-0000000000a1", name: "Buffalo Camp", safetyLabel: "SAFE" },
        { id: "00000000-0000-4000-8000-0000000000a3", name: "Sand River Gate", safetyLabel: "CAUTION" },
      ],
      childSafetySummary: { safe: 1, caution: 1, avoid: 0, unrated: 0 },
    });
    renderApp("/places/00000000-0000-4000-8000-0000000000b1");

    expect(await screen.findByRole("link", { name: "Narok County" })).toHaveAttribute(
      "href",
      "/places/00000000-0000-4000-8000-0000000000b2",
    );
    const inside = screen.getByRole("list", { name: "Child Places" });
    expect(within(inside).getByRole("link", { name: /Sand River Gate/ })).toHaveTextContent("Caution");
    expect(screen.getByText("2 Child Places: 1 Safe, 1 Caution")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Search inside this Place" })).toHaveAttribute(
      "href",
      "/?inside=00000000-0000-4000-8000-0000000000b1",
    );
  });
});

const review = (n: number) => ({
  id: `r${n}`,
  authorId: `u${n + 100}`,
  authorName: `Reviewer ${n}`,
  roleAtTime: "TOURIST",
  safetyScore: 4,
  text: `Visit ${n}`,
  visitedOn: "2026-11-01",
  moderationStatus: "APPROVED",
  moderationReason: null,
  upvoteCount: 0,
  downvoteCount: 0,
  myVote: null,
});
/** A Place with ``total`` Reviews, served in pages by offset. */
function reviewsOf(total: number, onPage?: (offset: number) => void) {
  return api.query("PlaceReviews", async ({ variables }) => {
    onPage?.(variables.offset);
    await delay(20);
    const page = Array.from({ length: Math.max(0, Math.min(variables.limit, total - variables.offset)) }, (_, i) =>
      review(variables.offset + i + 1),
    );
    return HttpResponse.json({ data: { placeReviews: page } });
  });
}

describe("a malformed Place link", () => {
  it("is just a Place we couldn't find", async () => {
    // What the API answers for an id that isn't a UUID.
    server.use(
      api.query("Place", () =>
        HttpResponse.json({ data: null, errors: [{ message: "badly formed hexadecimal UUID string" }] }),
      ),
    );
    renderApp("/places/3f2a-oops");

    expect(await screen.findByText("We couldn't find this Place.")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("paging a Place's Reviews", () => {
  it("still offers more after going to another Place and back", async () => {
    server.use(
      api.query("Place", ({ variables }) =>
        HttpResponse.json({
          data: { place: { ...buffaloCamp, id: variables.placeId, name: `Place ${variables.placeId}` } },
        }),
      ),
      reviewsOf(25),
    );
    const { user, router } = renderApp("/places/00000000-0000-4000-8000-0000000000a1");
    await user.click(await screen.findByRole("button", { name: "Show more reviews" }));
    await screen.findByText("Visit 20");

    await act(() => router.navigate("/places/00000000-0000-4000-8000-0000000000a2"));
    await screen.findByRole("heading", { name: "Place 00000000-0000-4000-8000-0000000000a2" });
    await act(() => router.navigate("/places/00000000-0000-4000-8000-0000000000a1"));

    await screen.findByText("Visit 20");
    expect(await screen.findByRole("button", { name: "Show more reviews" })).toBeInTheDocument();
  });

  it("loads a page once, however fast you click", async () => {
    const offsets: number[] = [];
    server.use(
      api.query("Place", () => HttpResponse.json({ data: { place: buffaloCamp } })),
      reviewsOf(25, (offset) => offsets.push(offset)),
    );
    const { user } = renderApp("/places/00000000-0000-4000-8000-0000000000a1");
    const more = await screen.findByRole("button", { name: "Show more reviews" });

    await user.dblClick(more);

    await screen.findByText("Visit 20");
    expect(offsets).toEqual([0, 10]);
    expect(screen.getAllByText("Visit 11")).toHaveLength(1);
  });

  it("says why more Reviews couldn't load", async () => {
    server.use(
      api.query("Place", () => HttpResponse.json({ data: { place: buffaloCamp } })),
      api.query("PlaceReviews", ({ variables }) =>
        variables.offset === 0
          ? HttpResponse.json({ data: { placeReviews: Array.from({ length: 10 }, (_, i) => review(i + 1)) } })
          : HttpResponse.json({ data: null, errors: [{ message: "Reviews are down" }] }),
      ),
    );
    const { user } = renderApp("/places/00000000-0000-4000-8000-0000000000a1");

    await user.click(await screen.findByRole("button", { name: "Show more reviews" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Reviews are down");
  });
});
