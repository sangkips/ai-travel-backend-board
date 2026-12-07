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
    api.query("ModeratorQueue", () =>
      HttpResponse.json({ data: { moderatorQueue: { rejectedReviews: [], rejectedPhotos: [], ...queue } } }),
    ),
  );
}

describe("the Moderator Queue", () => {
  it("shows a Moderator what Needs Review, with its Report reasons", async () => {
    signedInAs(moderator, {
      reviews: [{ review: reportedReview, reportReasons: ["SPAM", "PERSONAL_INFO", "SPAM"], checkVerdicts: [] }],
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

  it("shows a Moderator what the Automated Check said about each item, and why", async () => {
    signedInAs(moderator, {
      reviews: [
        {
          review: reportedReview,
          reportReasons: [],
          checkVerdicts: [
            {
              stage: "FIRST_CHECK",
              outcome: "NEEDS_REVIEW",
              reason: "Accuses a named guide of theft",
              checkedAt: "2026-12-07T09:00:00",
            },
          ],
        },
      ],
      photos: [
        {
          photo: { id: "p1" },
          reportReasons: [],
          viewUrl: "http://s3.test/hidden/p1",
          checkVerdicts: [
            {
              stage: "FIRST_CHECK",
              outcome: "NEEDS_REVIEW",
              reason: "A face is visible",
              checkedAt: "2026-12-07T09:00:00",
            },
          ],
        },
      ],
    });
    renderApp("/moderation");

    const [review] = within(await screen.findByRole("list", { name: "Reviews that Need Review" })).getAllByRole(
      "listitem",
    );
    expect(within(review!).getByRole("list", { name: "What the Automated Check said" })).toHaveTextContent(
      "When posted: Needs Review: Accuses a named guide of theft",
    );
    const [photo] = within(screen.getByRole("list", { name: "Photos that Need Review" })).getAllByRole("listitem");
    expect(within(photo!).getByRole("list", { name: "What the Automated Check said" })).toHaveTextContent(
      "When posted: Needs Review: A face is visible",
    );
  });

  it("shows a Moderator the Report reasons beside what the Automated Check said when it looked after Reports", async () => {
    // Regression guard (mutation-verified): the stage's label came with the Check Verdicts.
    signedInAs(moderator, {
      reviews: [
        {
          review: reportedReview,
          reportReasons: ["ABUSIVE", "ABUSIVE", "PERSONAL_INFO"],
          checkVerdicts: [
            {
              stage: "AFTER_REPORTS",
              outcome: "NEEDS_REVIEW",
              reason: "Can't tell if this names a real person",
              checkedAt: "2026-12-07T09:00:00",
            },
          ],
        },
      ],
      photos: [],
    });
    renderApp("/moderation");

    const [review] = within(await screen.findByRole("list", { name: "Reviews that Need Review" })).getAllByRole(
      "listitem",
    );
    expect(review).toHaveTextContent("Reported 3 times: Abusive (2), Personal info");
    expect(within(review!).getByRole("list", { name: "What the Automated Check said" })).toHaveTextContent(
      "After Reports: Needs Review: Can't tell if this names a real person",
    );
  });

  it("lets a Moderator reject a Review with a reason, which takes it off the Queue", async () => {
    let queue = {
      reviews: [{ review: reportedReview, reportReasons: ["PERSONAL_INFO"], checkVerdicts: [] }],
      photos: [] as object[],
    };
    signedInAs(moderator);
    const decisions: unknown[] = [];
    server.use(
      api.query("ModeratorQueue", () =>
        HttpResponse.json({ data: { moderatorQueue: { rejectedReviews: [], rejectedPhotos: [], ...queue } } }),
      ),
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
    let queue = {
      reviews: [{ review: reportedReview, reportReasons: ["SPAM"], checkVerdicts: [] }],
      photos: [] as object[],
    };
    signedInAs(moderator);
    const decisions: unknown[] = [];
    server.use(
      api.query("ModeratorQueue", () =>
        HttpResponse.json({ data: { moderatorQueue: { rejectedReviews: [], rejectedPhotos: [], ...queue } } }),
      ),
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
    signedInAs(moderator, {
      reviews: [{ review: reportedReview, reportReasons: ["SPAM"], checkVerdicts: [] }],
      photos: [],
    });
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
      photos: [{ photo, reportReasons: ["EXPLICIT"], checkVerdicts: [], viewUrl: "https://private.test/p1?signed" }],
    };
    signedInAs(moderator);
    const decisions: unknown[] = [];
    server.use(
      api.query("ModeratorQueue", () =>
        HttpResponse.json({ data: { moderatorQueue: { rejectedReviews: [], rejectedPhotos: [], ...queue } } }),
      ),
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
    signedInAs(moderator, { reviews: [{ review: reportedReview, reportReasons: [], checkVerdicts: [] }], photos: [] });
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
        { review: reportedReview, reportReasons: ["SPAM"], checkVerdicts: [] },
        { review: other, reportReasons: ["ABUSIVE"], checkVerdicts: [] },
      ],
      photos: [] as object[],
    };
    signedInAs(moderator);
    server.use(
      api.query("ModeratorQueue", () =>
        HttpResponse.json({ data: { moderatorQueue: { rejectedReviews: [], rejectedPhotos: [], ...queue } } }),
      ),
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
    signedInAs(moderator, {
      reviews: [{ review: reportedReview, reportReasons: ["SPAM"], checkVerdicts: [] }],
      photos: [],
    });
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

describe("Rejections by the Automated Check", () => {
  const rejectedReview = { ...reportedReview, moderationStatus: "REJECTED", moderationReason: "Advertising" };

  it("lets a Moderator see why the check Rejected a Review and overturn it, publishing it", async () => {
    let queue = {
      reviews: [] as object[],
      photos: [] as object[],
      rejectedReviews: [
        {
          review: rejectedReview,
          reportReasons: [],
          checkVerdicts: [
            { stage: "FIRST_CHECK", outcome: "REJECTED", reason: "Advertising", checkedAt: "2026-12-07T09:00:00" },
          ],
        },
      ] as object[],
    };
    signedInAs(moderator);
    const overturned: unknown[] = [];
    server.use(
      api.query("ModeratorQueue", () =>
        HttpResponse.json({ data: { moderatorQueue: { rejectedPhotos: [], ...queue } } }),
      ),
      api.mutation("OverturnReviewRejection", ({ variables }) => {
        overturned.push(variables);
        queue = { ...queue, rejectedReviews: [] };
        return HttpResponse.json({
          data: {
            overturnReviewRejection: { ...rejectedReview, moderationStatus: "APPROVED", moderationReason: null },
          },
        });
      }),
    );
    const { user } = renderApp("/moderation");

    const list = await screen.findByRole("list", { name: "Reviews Rejected by the Automated Check" });
    const [item] = within(list).getAllByRole("listitem");
    expect(item).toHaveTextContent("Call me on 0712 345 678 for a tour");
    expect(within(item!).getByRole("list", { name: "What the Automated Check said" })).toHaveTextContent(
      "When posted: Rejected: Advertising",
    );

    await user.click(within(item!).getByRole("button", { name: "Approve" }));

    await waitFor(() => expect(within(list).queryAllByRole("listitem")).toHaveLength(0));
    expect(overturned).toEqual([{ reviewId: "r1" }]);
  });

  it("lets a Moderator see a Photo the check Rejected, from its kept copy, and overturn it", async () => {
    // Regression guard (mutation-verified): built with the Reviews' list.
    let queue = {
      reviews: [] as object[],
      photos: [] as object[],
      rejectedReviews: [] as object[],
      rejectedPhotos: [
        {
          photo: { id: "p1" },
          viewUrl: "http://s3.test/hidden/photos/p1",
          checkVerdicts: [
            { stage: "FIRST_CHECK", outcome: "REJECTED", reason: "Nudity", checkedAt: "2026-12-07T09:00:00" },
          ],
        },
      ] as object[],
    };
    signedInAs(moderator);
    const overturned: unknown[] = [];
    server.use(
      api.query("ModeratorQueue", () => HttpResponse.json({ data: { moderatorQueue: queue } })),
      api.mutation("OverturnPhotoRejection", ({ variables }) => {
        overturned.push(variables);
        queue = { ...queue, rejectedPhotos: [] };
        return HttpResponse.json({
          data: { overturnPhotoRejection: { id: "p1", moderationStatus: "APPROVED", moderationReason: null } },
        });
      }),
    );
    const { user } = renderApp("/moderation");

    const list = await screen.findByRole("list", { name: "Photos Rejected by the Automated Check" });
    const [item] = within(list).getAllByRole("listitem");
    expect(within(item!).getByRole("img", { name: "Photo the Automated Check Rejected" })).toHaveAttribute(
      "src",
      "http://s3.test/hidden/photos/p1",
    );
    expect(item).toHaveTextContent("When posted: Rejected: Nudity");

    await user.click(within(item!).getByRole("button", { name: "Approve" }));

    expect(await screen.findByText("Nothing Rejected in the last 30 days.")).toBeInTheDocument();
    expect(overturned).toEqual([{ photoId: "p1" }]);
  });
});
