import { screen, waitFor, within } from "@testing-library/react";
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
  text: "Call me on 0712 345 678 for a tour",
  visitedOn: "2026-11-20",
  moderationStatus: "APPROVED",
  moderationReason: null,
  upvoteCount: 0,
  downvoteCount: 0,
  myVote: null,
};

function atBuffaloCamp(placeOverride: object = {}) {
  localStorage.setItem("safetrail.token", "token-1");
  server.use(
    api.query("Me", () => HttpResponse.json({ data: { me } })),
    api.query("Place", () => HttpResponse.json({ data: { place: { ...place, ...placeOverride } } })),
    api.query("PlaceReviews", () => HttpResponse.json({ data: { placeReviews: [review] } })),
  );
}

describe("reporting", () => {
  it("reports another visitor's Review with a reason", async () => {
    atBuffaloCamp();
    const reports: unknown[] = [];
    let placeReviewsAsked = 0;
    server.use(
      api.query("PlaceReviews", () => {
        placeReviewsAsked += 1;
        return HttpResponse.json({ data: { placeReviews: [review] } });
      }),
      api.mutation("ReportReview", ({ variables }) => {
        reports.push(variables);
        return HttpResponse.json({ data: { reportReview: true } });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    const reviews = await screen.findByRole("list", { name: "Reviews" });

    await user.click(await within(reviews).findByRole("button", { name: "Report" }));
    await user.selectOptions(within(reviews).getByLabelText("Why are you reporting it?"), "Personal info");
    await user.click(within(reviews).getByRole("button", { name: "Send Report" }));

    expect(await screen.findByText("Reported. Thanks for telling us.")).toBeInTheDocument();
    expect(reports).toEqual([{ reviewId: "r1", reason: "PERSONAL_INFO" }]);
    // The Place's lists load again (the Report may have hidden it); the thanks stays once they're back.
    await waitFor(() => expect(placeReviewsAsked).toBe(2));
    expect(await screen.findByText(review.text)).toBeInTheDocument();
    expect(screen.getByText("Reported. Thanks for telling us.")).toBeInTheDocument();
  });

  it("reports a Photo in the Gallery with a reason", async () => {
    atBuffaloCamp({
      photos: [{ id: "p1", url: "https://photos.test/p1.jpg", thumbnailUrl: "https://photos.test/p1-thumb.jpg" }],
    });
    const reports: unknown[] = [];
    server.use(
      api.mutation("ReportPhoto", ({ variables }) => {
        reports.push(variables);
        return HttpResponse.json({ data: { reportPhoto: true } });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    const gallery = await screen.findByRole("list", { name: "Gallery" });

    await user.click(await within(gallery).findByRole("button", { name: "Report Photo 1" }));
    await user.selectOptions(within(gallery).getByLabelText("Why are you reporting it?"), "Explicit");
    await user.click(within(gallery).getByRole("button", { name: "Send Report" }));

    expect(await within(gallery).findByText("Reported. Thanks for telling us.")).toBeInTheDocument();
    expect(reports).toEqual([{ photoId: "p1", reason: "EXPLICIT" }]);
  });

  // Regression guard: the API refuses a second Report (or one of your own) with a message for the visitor.
  it("shows why a Report was refused", async () => {
    atBuffaloCamp();
    server.use(
      api.mutation("ReportReview", () =>
        HttpResponse.json({ data: null, errors: [{ message: "You've already reported this Review" }] }),
      ),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    const reviews = await screen.findByRole("list", { name: "Reviews" });

    await user.click(await within(reviews).findByRole("button", { name: "Report" }));
    await user.click(within(reviews).getByRole("button", { name: "Send Report" }));

    expect(await within(reviews).findByRole("alert")).toHaveTextContent("You've already reported this Review");
    expect(within(reviews).queryByText("Reported. Thanks for telling us.")).not.toBeInTheDocument();
  });

  // Regression guard: authors can't report their own Review, so they aren't offered it.
  it("doesn't offer to report your own Review", async () => {
    atBuffaloCamp();
    server.use(
      api.query("PlaceReviews", () =>
        HttpResponse.json({ data: { placeReviews: [{ ...review, authorId: me.id, authorName: me.name }] } }),
      ),
    );
    renderApp(`/places/${PLACE}`);
    const reviews = await screen.findByRole("list", { name: "Reviews" });

    expect(await within(reviews).findByText(/Helpful 0/)).toBeInTheDocument(); // signed in: `me` has loaded
    expect(within(reviews).queryByRole("button", { name: "Report" })).not.toBeInTheDocument();
  });

  it("takes a Review off the reporter's page once their Report hides it", async () => {
    atBuffaloCamp();
    let hidden = false;
    server.use(
      api.query("PlaceReviews", () => HttpResponse.json({ data: { placeReviews: hidden ? [] : [review] } })),
      api.mutation("ReportReview", () => {
        hidden = true; // the third Report: it Needs Review now
        return HttpResponse.json({ data: { reportReview: true } });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    const reviews = await screen.findByRole("list", { name: "Reviews" });

    await user.click(await within(reviews).findByRole("button", { name: "Report" }));
    await user.click(within(reviews).getByRole("button", { name: "Send Report" }));

    expect(await screen.findByText("No Reviews yet.")).toBeInTheDocument();
  });
});
