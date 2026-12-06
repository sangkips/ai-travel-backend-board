import { act, screen, within } from "@testing-library/react";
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
  it("reports another visitor's Review on a Report page, choosing from every Report Reason", async () => {
    atBuffaloCamp();
    const reports: unknown[] = [];
    server.use(
      api.mutation("ReportReview", ({ variables }) => {
        reports.push(variables);
        return HttpResponse.json({ data: { reportReview: true } });
      }),
    );
    const { user, router } = renderApp(`/places/${PLACE}`);
    const reviews = await screen.findByRole("list", { name: "Reviews" });

    await user.click(await within(reviews).findByRole("link", { name: "Report" }));

    expect(await screen.findByRole("heading", { name: "Report a Review." })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/reviews/r1/report");
    const reported = screen.getByRole("region", { name: "Being reported" });
    expect(reported).toHaveTextContent("Buffalo Camp");
    expect(reported).toHaveTextContent("Review by Brian Kiprop");
    const reasons = screen.getByRole("radiogroup", { name: "Why are you reporting it?" });
    expect(
      within(reasons)
        .getAllByRole("radio")
        .map((radio) => radio.getAttribute("value")),
    ).toEqual(["SPAM", "ABUSIVE", "EXPLICIT", "PERSONAL_INFO", "OTHER"]);
    await user.click(within(reasons).getByRole("radio", { name: /Personal info/ }));
    await user.click(screen.getByRole("button", { name: "Send Report" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Report sent. Thanks for telling us.");
    expect(reports).toEqual([{ reviewId: "r1", reason: "PERSONAL_INFO" }]);
    expect(screen.getByRole("link", { name: "Back to Buffalo Camp" })).toHaveAttribute("href", `/places/${PLACE}`);
  });

  it("still says the Report was sent when you come back to its page", async () => {
    atBuffaloCamp();
    server.use(api.mutation("ReportReview", () => HttpResponse.json({ data: { reportReview: true } })));
    const { user, router } = renderApp(`/places/${PLACE}`);
    await user.click(
      await within(await screen.findByRole("list", { name: "Reviews" })).findByRole("link", { name: "Report" }),
    );
    await user.click(await screen.findByRole("radio", { name: /Spam/ }));
    await user.click(screen.getByRole("button", { name: "Send Report" }));
    await user.click(await screen.findByRole("link", { name: "Back to Buffalo Camp" }));
    await screen.findByRole("heading", { name: "Buffalo Camp" });

    await act(() => router.navigate(-1)); // the browser's Back button

    expect(await screen.findByRole("status")).toHaveTextContent("Report sent. Thanks for telling us.");
    expect(screen.queryByRole("button", { name: "Send Report" })).not.toBeInTheDocument();
  });

  it("asks for a reason before sending", async () => {
    atBuffaloCamp();
    const reports: unknown[] = [];
    server.use(
      api.mutation("ReportReview", ({ variables }) => {
        reports.push(variables);
        return HttpResponse.json({ data: { reportReview: true } });
      }),
    );
    const { user } = renderApp(`/places/${PLACE}`);
    await user.click(
      await within(await screen.findByRole("list", { name: "Reviews" })).findByRole("link", { name: "Report" }),
    );

    await user.click(await screen.findByRole("button", { name: "Send Report" }));

    expect(
      within(screen.getByRole("radiogroup", { name: "Why are you reporting it?" })).getAllByRole("radio")[0],
    ).toBeInvalid();
    expect(reports).toEqual([]);
  });

  it("reports a Photo in the Gallery on a Report page", async () => {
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

    await user.click(await within(gallery).findByRole("link", { name: "Report Photo 1" }));
    expect(await screen.findByRole("heading", { name: "Report a Photo." })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Being reported" })).toHaveTextContent("Photo 1 of Buffalo Camp");
    await user.click(screen.getByRole("radio", { name: /Explicit/ }));
    await user.click(screen.getByRole("button", { name: "Send Report" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Report sent. Thanks for telling us.");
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

    await user.click(await within(reviews).findByRole("link", { name: "Report" }));
    await user.click(await screen.findByRole("radio", { name: /Spam/ }));
    await user.click(screen.getByRole("button", { name: "Send Report" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("You've already reported this Review");
    expect(screen.queryByText("Report sent. Thanks for telling us.")).not.toBeInTheDocument();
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
    expect(within(reviews).queryByRole("link", { name: "Report" })).not.toBeInTheDocument();
  });

  it("confirms a Report that hid the Review, and the Place no longer shows it", async () => {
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

    await user.click(await within(reviews).findByRole("link", { name: "Report" }));
    await user.click(await screen.findByRole("radio", { name: /Spam/ }));
    await user.click(screen.getByRole("button", { name: "Send Report" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Report sent. Thanks for telling us.");
    await user.click(screen.getByRole("link", { name: "Back to Buffalo Camp" }));
    expect(await screen.findByText("No Reviews yet.")).toBeInTheDocument();
  });

  // Regression guard: the page asks a signed-out visitor to sign in instead of offering the form.
  it("asks a signed-out visitor to sign in to report", async () => {
    renderApp("/reviews/r1/report");

    expect(await screen.findByRole("link", { name: "Sign in to report" })).toHaveAttribute("href", "/sign-in");
    expect(screen.queryByRole("button", { name: "Send Report" })).not.toBeInTheDocument();
  });

  // Regression guard: opened from a link elsewhere (no Place passed along), it still reports, and leads back to the map.
  it("reports from a link opened directly, without the Place's details", async () => {
    atBuffaloCamp();
    const reports: unknown[] = [];
    server.use(
      api.mutation("ReportReview", ({ variables }) => {
        reports.push(variables);
        return HttpResponse.json({ data: { reportReview: true } });
      }),
    );
    const { user } = renderApp("/reviews/r1/report");

    expect(await screen.findByRole("region", { name: "Being reported" })).toHaveTextContent("A Review on SafeTrail.");
    await user.click(screen.getByRole("radio", { name: /Abusive/ }));
    await user.click(screen.getByRole("button", { name: "Send Report" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Report sent. Thanks for telling us.");
    expect(reports).toEqual([{ reviewId: "r1", reason: "ABUSIVE" }]);
    expect(screen.getByRole("link", { name: "Back to the map" })).toHaveAttribute("href", "/");
  });
});
