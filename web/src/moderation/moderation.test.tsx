import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderApp } from "@/test/renderApp";
import { api, server } from "@/test/server";

const moderator = { id: "m1", name: "Wanjiru Mod", role: "TOURIST", isModerator: true };
const visitor = { id: "u1", name: "Amina Otieno", role: "TOURIST", isModerator: false };

const reportedReview = {
  __typename: "GQLReview",
  id: "r1",
  placeId: "00000000-0000-4000-8000-0000000000a1",
  placeName: "Buffalo Camp",
  authorId: "u2",
  authorName: "Brian Kiprop",
  safetyScore: 4,
  text: "Call me on 0712 345 678 for a tour",
  visitedOn: "2026-11-20",
  moderationStatus: "NEEDS_REVIEW",
  moderationReason: null,
};

function signedInAs(user: object, queue = { reviews: [] as object[], photos: [] as object[] }) {
  localStorage.setItem("safetrail.token", "token-1");
  server.use(
    api.query("Me", () => HttpResponse.json({ data: { me: user } })),
    api.query("ModeratorQueue", () => HttpResponse.json({ data: { moderatorQueue: queue } })),
  );
}

describe("the Moderator Queue", () => {
  it("shows a Moderator what Needs Review, with its Report reasons", async () => {
    signedInAs(moderator, {
      reviews: [{ review: reportedReview, reportReasons: ["SPAM", "PERSONAL_INFO", "SPAM"] }],
      photos: [],
    });
    const { user } = renderApp("/");

    await user.click(await screen.findByRole("link", { name: "Moderation" }));

    const reviews = await screen.findByRole("list", { name: "Reviews that Need Review" });
    const item = within(reviews).getByRole("listitem");
    expect(item).toHaveTextContent("Buffalo Camp");
    expect(item).toHaveTextContent("Brian Kiprop · Safety");
    expect(item).toHaveTextContent("Call me on 0712 345 678 for a tour");
    expect(item).toHaveTextContent("Reported 3 times: Spam (2), Personal info");
  });

  it("lets a Moderator reject a Review with a reason, which takes it off the Queue", async () => {
    let queue = { reviews: [{ review: reportedReview, reportReasons: ["PERSONAL_INFO"] }], photos: [] as object[] };
    signedInAs(moderator);
    const decisions: unknown[] = [];
    server.use(
      api.query("ModeratorQueue", () => HttpResponse.json({ data: { moderatorQueue: queue } })),
      api.mutation("ModerateReview", ({ variables }) => {
        decisions.push(variables);
        queue = { reviews: [], photos: [] };
        return HttpResponse.json({
          data: {
            moderateReview: { ...reportedReview, moderationStatus: "REJECTED", moderationReason: "A phone number" },
          },
        });
      }),
    );
    const { user } = renderApp("/moderation");
    const item = within(await screen.findByRole("list", { name: "Reviews that Need Review" })).getByRole("listitem");

    await user.type(within(item).getByLabelText("Reason, for the author"), "A phone number");
    await user.click(within(item).getByRole("button", { name: "Reject" }));

    expect(await screen.findByText("Nothing Needs Review.")).toBeInTheDocument();
    expect(decisions).toEqual([{ reviewId: "r1", decision: "REJECT", reason: "A phone number" }]);
  });

  it("lets a Moderator approve a Review, publishing it again", async () => {
    let queue = { reviews: [{ review: reportedReview, reportReasons: ["SPAM"] }], photos: [] as object[] };
    signedInAs(moderator);
    const decisions: unknown[] = [];
    server.use(
      api.query("ModeratorQueue", () => HttpResponse.json({ data: { moderatorQueue: queue } })),
      api.mutation("ModerateReview", ({ variables }) => {
        decisions.push(variables);
        queue = { reviews: [], photos: [] };
        return HttpResponse.json({ data: { moderateReview: { ...reportedReview, moderationStatus: "APPROVED" } } });
      }),
    );
    const { user } = renderApp("/moderation");
    const item = within(await screen.findByRole("list", { name: "Reviews that Need Review" })).getByRole("listitem");

    await user.click(within(item).getByRole("button", { name: "Approve" }));

    expect(await screen.findByText("Nothing Needs Review.")).toBeInTheDocument();
    expect(decisions).toEqual([{ reviewId: "r1", decision: "APPROVE", reason: null }]);
  });

  it("shows why a decision was refused, and keeps the Review on the Queue", async () => {
    signedInAs(moderator, { reviews: [{ review: reportedReview, reportReasons: ["SPAM"] }], photos: [] });
    server.use(
      api.mutation("ModerateReview", () =>
        HttpResponse.json({ data: null, errors: [{ message: "Another Moderator must decide on your own content" }] }),
      ),
    );
    const { user } = renderApp("/moderation");
    const item = within(await screen.findByRole("list", { name: "Reviews that Need Review" })).getByRole("listitem");

    await user.click(within(item).getByRole("button", { name: "Approve" }));

    expect(await within(item).findByRole("alert")).toHaveTextContent(
      "Another Moderator must decide on your own content",
    );
  });

  it("is only for Moderators", async () => {
    signedInAs(visitor);
    let asked = false;
    server.use(
      api.query("ModeratorQueue", () => {
        asked = true;
        return HttpResponse.json({ data: null, errors: [{ message: "Moderator permission required" }] });
      }),
    );
    renderApp("/moderation");

    expect(await screen.findByText("Only Moderators can see the Moderator Queue.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Moderation" })).not.toBeInTheDocument();
    expect(asked).toBe(false);
  });

  it("asks a signed-out visitor to sign in", async () => {
    renderApp("/moderation");

    expect(await screen.findByRole("link", { name: "Sign in to moderate" })).toHaveAttribute("href", "/sign-in");
  });

  it("lets a Moderator see a Reported Photo and reject it with a reason", async () => {
    const photo = {
      __typename: "GQLPhoto",
      id: "p1",
      reviewId: "r9",
      moderationStatus: "NEEDS_REVIEW",
      moderationReason: null,
    };
    let queue = {
      reviews: [] as object[],
      photos: [{ photo, reportReasons: ["EXPLICIT"], viewUrl: "https://private.test/p1?signed" }],
    };
    signedInAs(moderator);
    const decisions: unknown[] = [];
    server.use(
      api.query("ModeratorQueue", () => HttpResponse.json({ data: { moderatorQueue: queue } })),
      api.mutation("ModeratePhoto", ({ variables }) => {
        decisions.push(variables);
        queue = { reviews: [], photos: [] };
        return HttpResponse.json({ data: { moderatePhoto: { ...photo, moderationStatus: "REJECTED" } } });
      }),
    );
    const { user } = renderApp("/moderation");
    const photos = await screen.findByRole("list", { name: "Photos that Need Review" });
    expect(screen.queryByText("Nothing Needs Review.")).not.toBeInTheDocument();
    const item = within(photos).getByRole("listitem");
    expect(within(item).getByRole("img", { name: "Photo that Needs Review" })).toHaveAttribute(
      "src",
      "https://private.test/p1?signed",
    );
    expect(item).toHaveTextContent("Reported 1 time: Explicit");

    await user.type(within(item).getByLabelText("Reason, for the author"), "Not a photo of the Place");
    await user.click(within(item).getByRole("button", { name: "Reject" }));

    expect(await screen.findByText("Nothing Needs Review.")).toBeInTheDocument();
    expect(decisions).toEqual([{ photoId: "p1", decision: "REJECT", reason: "Not a photo of the Place" }]);
  });

  it("says when nobody Reported it: the Automated Check couldn't decide", async () => {
    signedInAs(moderator, { reviews: [{ review: reportedReview, reportReasons: [] }], photos: [] });
    renderApp("/moderation");

    const item = within(await screen.findByRole("list", { name: "Reviews that Need Review" })).getByRole("listitem");
    expect(item).toHaveTextContent("Not Reported: the Automated Check couldn't decide");
    expect(item).not.toHaveTextContent("Reported 0 times");
  });

  // Regression guard: a decision must not reload the Queue in a way that remounts (and clears) the other items.
  it("keeps the reasons typed on other items when a Moderator decides one", async () => {
    const other = { ...reportedReview, id: "r2", text: "Rude to the guides" };
    let queue = {
      reviews: [
        { review: reportedReview, reportReasons: ["SPAM"] },
        { review: other, reportReasons: ["ABUSIVE"] },
      ],
      photos: [] as object[],
    };
    signedInAs(moderator);
    server.use(
      api.query("ModeratorQueue", () => HttpResponse.json({ data: { moderatorQueue: queue } })),
      api.mutation("ModerateReview", ({ variables }) => {
        queue = { ...queue, reviews: queue.reviews.filter((q) => q.review.id !== variables.reviewId) };
        return HttpResponse.json({ data: { moderateReview: { ...reportedReview, moderationStatus: "APPROVED" } } });
      }),
    );
    const { user } = renderApp("/moderation");
    const list = await screen.findByRole("list", { name: "Reviews that Need Review" });
    const [first, second] = within(list).getAllByRole("listitem");

    await user.type(within(second!).getByLabelText("Reason, for the author"), "Abusive language");
    await user.click(within(first!).getByRole("button", { name: "Approve" }));

    await waitFor(() => expect(within(list).getAllByRole("listitem")).toHaveLength(1));
    expect(within(list).getByLabelText("Reason, for the author")).toHaveValue("Abusive language");
  });

  it("takes a decided item off the Queue at once, so it can't be decided twice", async () => {
    signedInAs(moderator, { reviews: [{ review: reportedReview, reportReasons: ["SPAM"] }], photos: [] });
    let decided = 0;
    server.use(
      api.mutation("ModerateReview", () => {
        decided += 1;
        return HttpResponse.json({ data: { moderateReview: { ...reportedReview, moderationStatus: "APPROVED" } } });
      }),
    );
    const { user } = renderApp("/moderation"); // the Queue keeps answering with the item: it's slow to catch up
    const item = within(await screen.findByRole("list", { name: "Reviews that Need Review" })).getByRole("listitem");

    await user.click(within(item).getByRole("button", { name: "Approve" }));

    expect(await screen.findByText("Nothing Needs Review.")).toBeInTheDocument();
    expect(decided).toBe(1);
  });
});
