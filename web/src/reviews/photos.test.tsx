import { fireEvent, screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderApp } from "@/test/renderApp";
import { api, server } from "@/test/server";

const PLACE = "00000000-0000-4000-8000-0000000000a1";
const me = { id: "u1", name: "Amina Otieno", role: "TOURIST", isModerator: false };
const place = {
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
const jpeg = (name: string, bytes = 1024) => new File([new Uint8Array(bytes)], name, { type: "image/jpeg" });

/** Signed in at Buffalo Camp; records the upload steps as the API and storage see them. */
function signedIn() {
  localStorage.setItem("safetrail.token", "token-1");
  const steps: string[] = [];
  let photos = 0;
  server.use(
    api.query("Me", () => HttpResponse.json({ data: { me } })),
    api.query("Place", () => HttpResponse.json({ data: { place } })),
    api.query("ReviewedPlace", () => HttpResponse.json({ data: { place: { id: PLACE, name: "Buffalo Camp" } } })),
    api.query("PlaceReviews", () => HttpResponse.json({ data: { placeReviews: [] } })),
    api.mutation("CreateReview", () => {
      steps.push("review");
      return HttpResponse.json({ data: { createReview: { id: "r1" } } });
    }),
    api.mutation("RequestPhotoUpload", ({ variables }) => {
      photos += 1;
      steps.push(`request ${variables.reviewId} ${variables.contentType}`);
      return HttpResponse.json({
        data: {
          requestPhotoUpload: { photoId: `ph${photos}`, uploadUrl: `http://s3.test/incoming/ph${photos}?sig=x` },
        },
      });
    }),
    http.put("http://s3.test/incoming/:photoId", async ({ params, request }) => {
      const bytes = (await request.arrayBuffer()).byteLength;
      steps.push(`put ${String(params.photoId)} ${request.headers.get("content-type")} ${bytes}`);
      return new HttpResponse(null, { status: 200 });
    }),
    api.mutation("CancelPhotoUpload", ({ variables }) => {
      steps.push(`cancel ${variables.photoId}`);
      return HttpResponse.json({ data: { cancelPhotoUpload: true } });
    }),
    api.mutation("ConfirmPhotoUpload", ({ variables }) => {
      steps.push(`confirm ${variables.photoId}`);
      return HttpResponse.json({
        data: { confirmPhotoUpload: { id: variables.photoId, moderationStatus: "PENDING", moderationReason: null } },
      });
    }),
  );
  return steps;
}

describe("adding Photos to a Review", () => {
  it("uploads the Photos picked on the Review form once the Review is posted", async () => {
    const steps = signedIn();
    const { user, router } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });

    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
    await user.upload(screen.getByLabelText("Photos"), [jpeg("gate.jpg", 2048), jpeg("trail.jpg", 512)]);
    await user.click(screen.getByRole("button", { name: "Post Review" }));

    await expect.poll(() => router.state.location.pathname).toBe(`/places/${PLACE}`);
    expect(steps).toEqual([
      "review",
      "request r1 image/jpeg",
      "put ph1 image/jpeg 2048",
      "confirm ph1",
      "request r1 image/jpeg",
      "put ph2 image/jpeg 512",
      "confirm ph2",
    ]);
  });

  it("can't be posted again while its Photos are still uploading", async () => {
    signedIn();
    let finishUpload = () => {};
    const uploaded = new Promise<void>((resolve) => (finishUpload = resolve));
    server.use(
      http.put("http://s3.test/incoming/:photoId", async () => {
        await uploaded;
        return new HttpResponse(null, { status: 200 });
      }),
    );
    const { user, router } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
    await user.upload(screen.getByLabelText("Photos"), [jpeg("gate.jpg")]);

    await user.click(screen.getByRole("button", { name: "Post Review" }));

    expect(await screen.findByRole("button", { name: "Adding Photos…" })).toBeDisabled();
    finishUpload();
    await expect.poll(() => router.state.location.pathname).toBe(`/places/${PLACE}`);
  });

  it("says which Photo failed and why, without posting the Review twice", async () => {
    const steps = signedIn();
    server.use(http.put("http://s3.test/incoming/ph2", () => new HttpResponse(null, { status: 403 })));
    const { user, router } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
    await user.upload(screen.getByLabelText("Photos"), [jpeg("gate.jpg"), jpeg("trail.jpg")]);

    await user.click(screen.getByRole("button", { name: "Post Review" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Your Review is posted, but trail.jpg couldn't be added");
    expect(within(alert).getByRole("link", { name: "your Reviews on Your activity" })).toHaveAttribute(
      "href",
      "/activity?tab=reviews",
    );
    expect(screen.queryByRole("button", { name: "Post Review" })).not.toBeInTheDocument();
    expect(router.state.location.pathname).toBe(`/places/${PLACE}/review`);
    expect(steps.filter((step) => step === "review")).toHaveLength(1);
    expect(steps).toContain("confirm ph1"); // the first one still went in
  });

  it("says so when storage got a Photo the API can't read", async () => {
    signedIn();
    server.use(
      api.mutation("ConfirmPhotoUpload", ({ variables }) =>
        HttpResponse.json({
          data: {
            confirmPhotoUpload: {
              id: variables.photoId,
              moderationStatus: "REJECTED",
              moderationReason: "The file couldn't be read as an image",
            },
          },
        }),
      ),
    );
    const { user } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
    await user.upload(screen.getByLabelText("Photos"), [jpeg("broken.jpg")]);

    await user.click(screen.getByRole("button", { name: "Post Review" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your Review is posted, but broken.jpg couldn't be added: The file couldn't be read as an image.",
    );
  });

  it("cancels a Photo whose upload to storage failed, so it stops counting toward the 10", async () => {
    const steps = signedIn();
    server.use(http.put("http://s3.test/incoming/ph1", () => HttpResponse.error()));
    const { user } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
    await user.upload(screen.getByLabelText("Photos"), [jpeg("gate.jpg")]);

    await user.click(screen.getByRole("button", { name: "Post Review" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("gate.jpg couldn't be added");
    await expect.poll(() => steps).toEqual(["review", "request r1 image/jpeg", "cancel ph1"]);
  });

  it("says a Photo failed without waiting for its cancel to get through", async () => {
    signedIn();
    server.use(
      http.put("http://s3.test/incoming/ph1", () => HttpResponse.error()),
      api.mutation("CancelPhotoUpload", () => new Promise<never>(() => {})), // the connection is that bad
    );
    const { user } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
    await user.upload(screen.getByLabelText("Photos"), [jpeg("gate.jpg")]);

    await user.click(screen.getByRole("button", { name: "Post Review" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("gate.jpg couldn't be added");
  });

  it("cancels a Photo whose confirm failed, so it stops counting toward the 10", async () => {
    const steps = signedIn();
    server.use(
      api.mutation("ConfirmPhotoUpload", () =>
        HttpResponse.json({ data: null, errors: [{ message: "Upload the Photo before confirming it" }] }),
      ),
    );
    const { user } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");
    await user.upload(screen.getByLabelText("Photos"), [jpeg("gate.jpg")]);

    await user.click(screen.getByRole("button", { name: "Post Review" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "gate.jpg couldn't be added: Upload the Photo before confirming it.",
    );
    await expect.poll(() => steps).toContain("cancel ph1");
  });

  it("refuses a Photo over 10 MB before posting anything", async () => {
    const steps = signedIn();
    const { user } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");

    await user.upload(screen.getByLabelText("Photos"), [jpeg("gate.jpg"), jpeg("huge.jpg", 10 * 1024 * 1024 + 1)]);
    await user.click(screen.getByRole("button", { name: "Post Review" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("huge.jpg is over 10 MB");
    expect(steps).toEqual([]);
  });

  it("refuses an empty file before posting anything", async () => {
    const steps = signedIn();
    const { user } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");

    await user.upload(screen.getByLabelText("Photos"), [jpeg("placeholder.jpg", 0)]);
    await user.click(screen.getByRole("button", { name: "Post Review" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("placeholder.jpg is empty");
    expect(steps).toEqual([]);
  });

  it("refuses a file that isn't JPEG, PNG or WebP before posting anything", async () => {
    const steps = signedIn();
    const { user } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");

    // Picked through "All files", past the picker's accept hint.
    const heic = new File([new Uint8Array(64)], "IMG_0001.HEIC", { type: "image/heic" });
    fireEvent.change(screen.getByLabelText("Photos"), { target: { files: [heic] } });
    await user.click(screen.getByRole("button", { name: "Post Review" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("IMG_0001.HEIC isn't a JPEG, PNG or WebP image");
    expect(steps).toEqual([]);
  });

  it("refuses more than 10 Photos for a Review before posting anything", async () => {
    const steps = signedIn();
    const { user } = renderApp(`/places/${PLACE}/review`);
    await screen.findByRole("heading", { name: "Review Buffalo Camp" });
    await user.click(within(screen.getByRole("radiogroup", { name: "Safety" })).getByRole("radio", { name: "4" }));
    await user.selectOptions(screen.getByLabelText("Tourism Type"), "Nature");

    const eleven = Array.from({ length: 11 }, (_, n) => jpeg(`photo-${n + 1}.jpg`));
    await user.upload(screen.getByLabelText("Photos"), eleven);
    await user.click(screen.getByRole("button", { name: "Post Review" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("A Review can have at most 10 Photos");
    expect(steps).toEqual([]);
  });

  it("shows each of your Photos in My Reviews, and where it stands", async () => {
    signedIn();
    const photo = (id: string, moderationStatus: string, moderationReason: string | null = null) => ({
      id,
      thumbnailUrl: `http://photos.test/thumbnails/${id}`,
      moderationStatus,
      moderationReason,
      isPublished: moderationStatus === "APPROVED",
    });
    server.use(
      api.query("MyReviews", () =>
        HttpResponse.json({
          data: {
            myReviews: [
              {
                id: "r1",
                placeId: PLACE,
                placeName: "Buffalo Camp",
                safetyScore: 4,
                text: null,
                visitedOn: "2026-11-20",
                moderationStatus: "APPROVED",
                moderationReason: null,
                upvoteCount: 0,
                downvoteCount: 0,
                photos: [photo("ph1", "APPROVED"), photo("ph2", "PENDING"), photo("ph3", "REJECTED", "Shows a face")],
              },
            ],
          },
        }),
      ),
    );
    renderApp("/my-reviews");

    const photos = await screen.findByRole("list", { name: "Photos of your Review of Buffalo Camp" });
    const [published, checking, rejected] = within(photos).getAllByRole("listitem");
    expect(within(published!).getByRole("img", { name: "Photo of Buffalo Camp" })).toHaveAttribute(
      "src",
      "http://photos.test/thumbnails/ph1",
    );
    expect(checking).toHaveTextContent("Pending: being checked");
    expect(rejected).toHaveTextContent("Rejected: Shows a face");
  });

  it("adds Photos to a Review you already posted, from My Reviews", async () => {
    const steps = signedIn();
    const review = (photos: object[]) => ({
      id: "r1",
      placeId: PLACE,
      placeName: "Buffalo Camp",
      safetyScore: 4,
      text: null,
      visitedOn: "2026-11-20",
      moderationStatus: "APPROVED",
      moderationReason: null,
      upvoteCount: 0,
      downvoteCount: 0,
      photos,
    });
    server.use(
      api.query("MyReviews", () => {
        const uploaded = steps.includes("confirm ph1");
        return HttpResponse.json({
          data: {
            myReviews: [
              review(
                uploaded
                  ? [
                      {
                        id: "ph1",
                        thumbnailUrl: "http://photos.test/t/ph1",
                        moderationStatus: "PENDING",
                        moderationReason: null,
                      },
                    ]
                  : [],
              ),
            ],
          },
        });
      }),
    );
    const { user } = renderApp("/my-reviews");

    await user.upload(await screen.findByLabelText("Add Photos to your Review of Buffalo Camp"), jpeg("gate.jpg", 300));

    const photos = await screen.findByRole("list", { name: "Photos of your Review of Buffalo Camp" });
    expect(photos).toHaveTextContent("Pending: being checked");
    expect(steps).toEqual(["request r1 image/jpeg", "put ph1 image/jpeg 300", "confirm ph1"]);
  });

  describe("from My Reviews", () => {
    const reviewWith = (photos: object[], more: object = {}) => ({
      id: "r1",
      placeId: PLACE,
      placeName: "Buffalo Camp",
      safetyScore: 4,
      text: null,
      visitedOn: "2026-11-20",
      moderationStatus: "APPROVED",
      moderationReason: null,
      upvoteCount: 0,
      downvoteCount: 0,
      photos,
      ...more,
    });
    const photo = (id: string, moderationStatus: string) => ({
      id,
      thumbnailUrl: `http://photos.test/t/${id}`,
      moderationStatus,
      moderationReason: moderationStatus === "REJECTED" ? "Blurry" : null,
      isPublished: false, // the Reviews here aren't public, so neither are their Photos' files
    });
    const myReviews = (review: object) =>
      api.query("MyReviews", () => HttpResponse.json({ data: { myReviews: [review] } }));

    it("refuses an 11th Photo", async () => {
      // Regression guard (mutation-verified): written before its test, by mistake.
      const steps = signedIn();
      const ten = Array.from({ length: 10 }, (_, n) => photo(`ph${n + 1}`, n === 9 ? "PENDING" : "APPROVED"));
      server.use(myReviews(reviewWith(ten)));
      const { user } = renderApp("/my-reviews");

      await user.upload(
        await screen.findByLabelText("Add Photos to your Review of Buffalo Camp"),
        jpeg("one-more.jpg"),
      );

      expect(await screen.findByRole("alert")).toHaveTextContent("A Review can have at most 10 Photos");
      expect(steps).toEqual([]);
    });

    it("doesn't count Rejected Photos toward the 10", async () => {
      // Regression guard (mutation-verified): written before its test, by mistake.
      const steps = signedIn();
      const nine = Array.from({ length: 9 }, (_, n) => photo(`ph${n + 1}`, "APPROVED"));
      server.use(myReviews(reviewWith([...nine, photo("ph10", "REJECTED")])));
      const { user } = renderApp("/my-reviews");

      await user.upload(await screen.findByLabelText("Add Photos to your Review of Buffalo Camp"), jpeg("tenth.jpg"));

      await expect.poll(() => steps).toContain("confirm ph1");
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });

    it("says why a Photo couldn't be added", async () => {
      // Regression guard (mutation-verified): written before its test, by mistake.
      signedIn();
      server.use(
        myReviews(reviewWith([])),
        api.mutation("RequestPhotoUpload", () =>
          HttpResponse.json({ data: null, errors: [{ message: "Photos must be JPEG, PNG or WebP" }] }),
        ),
      );
      const { user } = renderApp("/my-reviews");

      await user.upload(await screen.findByLabelText("Add Photos to your Review of Buffalo Camp"), jpeg("gate.jpg"));

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "gate.jpg couldn't be added: Photos must be JPEG, PNG or WebP.",
      );
    });

    it("shows an Approved Photo as waiting for its Review while the Review isn't public", async () => {
      signedIn();
      server.use(myReviews(reviewWith([photo("ph1", "APPROVED")], { moderationStatus: "PENDING" })));
      renderApp("/my-reviews");

      const photos = await screen.findByRole("list", { name: "Photos of your Review of Buffalo Camp" });
      expect(photos).toHaveTextContent("Approved: shown once your Review is");
      expect(within(photos).queryByRole("img")).not.toBeInTheDocument(); // its files aren't public yet
    });

    it("shows an Approved Photo as being published until its files are public", async () => {
      signedIn();
      server.use(myReviews(reviewWith([photo("ph1", "APPROVED")])));
      renderApp("/my-reviews");

      const photos = await screen.findByRole("list", { name: "Photos of your Review of Buffalo Camp" });
      expect(photos).toHaveTextContent("Approved: being published");
      expect(within(photos).queryByRole("img")).not.toBeInTheDocument(); // its thumbnail wouldn't load yet
    });

    it("says a Photo couldn't be added when the connection drops, in one sentence", async () => {
      signedIn();
      server.use(
        myReviews(reviewWith([])),
        api.mutation("ConfirmPhotoUpload", () => HttpResponse.error()),
      );
      const { user } = renderApp("/my-reviews");

      await user.upload(await screen.findByLabelText("Add Photos to your Review of Buffalo Camp"), jpeg("gate.jpg"));

      expect(await screen.findByRole("alert")).toHaveTextContent(
        /^gate\.jpg couldn't be added: Something went wrong\. Check your connection and try again\.$/,
      );
    });

    it("still says why a Photo couldn't be added after you looked at another tab meanwhile", async () => {
      signedIn();
      let fail = () => {};
      server.use(
        myReviews(reviewWith([])),
        api.mutation("RequestPhotoUpload", async () => {
          await new Promise<void>((resolve) => (fail = resolve));
          return HttpResponse.json({ data: null, errors: [{ message: "Photos must be JPEG, PNG or WebP" }] });
        }),
      );
      const { user } = renderApp("/activity?tab=reviews");
      await user.upload(await screen.findByLabelText("Add Photos to your Review of Buffalo Camp"), jpeg("gate.jpg"));
      const tabs = screen.getByRole("navigation", { name: "Activity" });

      await user.click(within(tabs).getByRole("link", { name: "Notifications" }));
      await screen.findByRole("list", { name: "Notifications" });
      fail();
      await user.click(within(tabs).getByRole("link", { name: "Reviews" }));

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "gate.jpg couldn't be added: Photos must be JPEG, PNG or WebP.",
      );
    });

    it("doesn't offer to add Photos to a Rejected Review", async () => {
      signedIn();
      server.use(myReviews(reviewWith([], { moderationStatus: "REJECTED", moderationReason: "Spam" })));
      renderApp("/my-reviews");

      expect(await screen.findByText("Rejected: Spam")).toBeInTheDocument();
      expect(screen.queryByLabelText("Add Photos to your Review of Buffalo Camp")).not.toBeInTheDocument();
    });
  });
});
