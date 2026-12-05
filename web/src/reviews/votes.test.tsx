import { screen, within } from "@testing-library/react";
import { HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderApp } from "@/test/renderApp";
import { api, server } from "@/test/server";

const PLACE = "00000000-0000-4000-8000-0000000000a1";
const me = { id: "u1", name: "Amina Otieno", role: "TOURIST", isModerator: false };
const place = {
  id: PLACE,
  name: "Buffalo Camp",
  kind: "CAMP_LODGE",
  safetyLabel: "SAFE",
  aspects: [],
  coverPhoto: null,
  photos: [],
  parentPlace: null,
  childPlaces: [],
  childSafetySummary: { safe: 0, caution: 0, avoid: 0, unrated: 0 },
};
const review = {
  __typename: "GQLReview",
  id: "r1",
  authorId: "u2",
  authorName: "Brian Kiprop",
  roleAtTime: "DRIVER",
  safetyScore: 4,
  text: "Well lit at night",
  visitedOn: "2026-11-20",
  moderationStatus: "APPROVED",
  moderationReason: null,
  upvoteCount: 2,
  downvoteCount: 1,
  myVote: null,
};

function atBuffaloCamp(reviews: object[], signedIn = true) {
  if (signedIn) localStorage.setItem("safetrail.token", "token-1");
  server.use(
    api.query("Me", () => HttpResponse.json({ data: { me: signedIn ? me : null } })),
    api.query("Place", () => HttpResponse.json({ data: { place } })),
    api.query("PlaceReviews", () => HttpResponse.json({ data: { placeReviews: reviews } })),
  );
}

describe("voting on Reviews", () => {
  it("marks another visitor's Review helpful", async () => {
    atBuffaloCamp([review]);
    const votes: unknown[] = [];
    server.use(
      api.mutation("VoteReview", ({ variables }) => {
        votes.push(variables.data);
        return HttpResponse.json({ data: { voteReview: { ...review, upvoteCount: 3, myVote: true } } });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    const reviews = await screen.findByRole("list", { name: "Reviews" });

    await user.click(within(reviews).getByRole("button", { name: "Helpful (2)" }));

    expect(await within(reviews).findByRole("button", { name: "Helpful (3)" })).toHaveAttribute("aria-pressed", "true");
    expect(within(reviews).getByRole("button", { name: "Not helpful (1)" })).toHaveAttribute("aria-pressed", "false");
    expect(votes).toEqual([{ reviewId: "r1", isUpvote: true }]);
  });

  it("doesn't offer Votes on your own Review", async () => {
    atBuffaloCamp([{ ...review, authorId: me.id, authorName: me.name }]);
    renderApp(`/places/${PLACE}`);
    const reviews = await screen.findByRole("list", { name: "Reviews" });

    await within(reviews).findByText("Well lit at night");
    expect(within(reviews).queryByRole("button", { name: /helpful/i })).not.toBeInTheDocument();
  });

  it("shows a signed-out visitor how helpful a Review was, without Vote buttons", async () => {
    atBuffaloCamp([review], false);
    renderApp(`/places/${PLACE}`);
    const reviews = await screen.findByRole("list", { name: "Reviews" });

    expect(await within(reviews).findByText("Helpful 2 · Not helpful 1")).toBeInTheDocument();
    expect(within(reviews).queryByRole("button", { name: /helpful/i })).not.toBeInTheDocument();
  });
});
