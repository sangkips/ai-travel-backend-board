import { useQuery } from "@apollo/client/react";
import { useState } from "react";
import { Link } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { ModerationStatus } from "@/gql/graphql";
import { formatDay, ModerationNote } from "./parts";
import { photoFailure, photoProblem, useUploadPhoto } from "./uploadPhoto";

const MyReviewsDocument = graphql(`
  query MyReviews {
    myReviews(limit: 50) {
      id
      placeId
      placeName
      safetyScore
      text
      visitedOn
      moderationStatus
      moderationReason
      upvoteCount
      downvoteCount
      photos {
        id
        thumbnailUrl
        moderationStatus
        moderationReason
      }
    }
  }
`);

/** The Reviews you've written, newest first, each with where it stands in moderation. */
export function MyReviewsPage() {
  const { me, hasToken } = useAuth();
  // A stored token whose `me` is loading or couldn't be checked (the header says why): not signed out.
  if (!me && hasToken) return null;
  if (!me) {
    return (
      <p className="mx-auto max-w-sm">
        <Link to="/sign-in" className="underline">
          Sign in to see your Reviews
        </Link>
      </p>
    );
  }
  return <MyReviews />;
}

function MyReviews() {
  // Moderation decides later: opening the page asks again.
  const { data, error, refetch } = useQuery(MyReviewsDocument, { fetchPolicy: "cache-and-network" });
  const reviews = data?.myReviews ?? [];
  return (
    <section className="mx-auto flex max-w-2xl flex-col gap-2">
      <h1 className="text-xl font-semibold">My Reviews</h1>
      {error && (
        <p role="alert" className="rounded bg-avoid-50 px-3 py-2 text-avoid">
          {errorMessage(error)}
        </p>
      )}
      {data && reviews.length === 0 && <p className="text-sm text-muted">You haven&apos;t written a Review yet.</p>}
      <ul aria-label="My Reviews" className="flex flex-col gap-2">
        {reviews.map((review) => (
          <li key={review.id} className="rounded-md border border-line bg-card px-3 py-2 text-sm">
            <p className="font-medium">
              <Link to={`/places/${review.placeId}`} className="underline">
                {review.placeName}
              </Link>{" "}
              · Safety {review.safetyScore}/5 · visited {formatDay(review.visitedOn)}
            </p>
            {review.text && <p>{review.text}</p>}
            <ModerationNote status={review.moderationStatus} reason={review.moderationReason} />
            {review.photos.length > 0 && (
              <ReviewPhotos
                placeName={review.placeName}
                reviewStatus={review.moderationStatus}
                photos={review.photos}
              />
            )}
            {review.moderationStatus !== "REJECTED" && ( // the API refuses Photos on a Rejected Review
              <AddPhotos
                reviewId={review.id}
                placeName={review.placeName}
                photoCount={review.photos.filter((p) => p.moderationStatus !== "REJECTED").length}
                onAdded={() => void refetch()}
              />
            )}
            {review.moderationStatus === "APPROVED" && (
              <p className="mt-1 text-xs text-muted">
                Helpful {review.upvoteCount} · Not helpful {review.downvoteCount}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * Your Photos on a Review: published ones as thumbnails, the rest with where they stand. A Photo's files are
 * public only while it and its Review are both Approved (GLOSSARY.md: Photo).
 */
function ReviewPhotos({
  placeName,
  reviewStatus,
  photos,
}: {
  placeName: string;
  reviewStatus: ModerationStatus;
  photos: { id: string; thumbnailUrl: string; moderationStatus: ModerationStatus; moderationReason?: string | null }[];
}) {
  return (
    <ul aria-label={`Photos of your Review of ${placeName}`} className="mt-2 flex flex-wrap gap-2">
      {photos.map((photo) => (
        <li key={photo.id} className="text-xs">
          {photo.moderationStatus === "APPROVED" && reviewStatus === "APPROVED" ? (
            <img src={photo.thumbnailUrl} alt={`Photo of ${placeName}`} className="h-20 w-20 rounded object-cover" />
          ) : (
            <span className="flex h-20 w-28 items-center rounded-md border border-line bg-card px-2 text-caution-ink">
              {photo.moderationStatus === "APPROVED"
                ? "Approved: shown once your Review is"
                : photoStatusText(photo.moderationStatus, photo.moderationReason)}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

/** Where an unpublished Photo stands (GLOSSARY.md: Moderation Status). */
function photoStatusText(status: ModerationStatus, reason?: string | null): string {
  if (status === "REJECTED") return `Rejected: ${reason ?? "it broke the rules"}`;
  if (status === "NEEDS_REVIEW") return "Waiting for a Moderator";
  return "Pending: being checked";
}

/** Pick Photos to add to a posted Review; each is uploaded at once (Rejected ones don't count toward the 10). */
function AddPhotos({
  reviewId,
  placeName,
  photoCount,
  onAdded,
}: {
  reviewId: string;
  placeName: string;
  photoCount: number;
  onAdded(): void;
}) {
  const uploadPhoto = useUploadPhoto();
  const [uploading, setUploading] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);

  async function add(files: File[]) {
    const problem = photoProblem(files, photoCount);
    if (problem) {
      setProblems([problem]);
      return;
    }
    setProblems([]);
    setUploading(true);
    const failed: string[] = [];
    for (const file of files) {
      try {
        await uploadPhoto(reviewId, file);
      } catch (failure) {
        failed.push(photoFailure(file.name, failure));
      }
    }
    setUploading(false);
    setProblems(failed);
    onAdded();
  }

  return (
    <div className="mt-2 flex flex-col gap-1 text-xs">
      <label className="flex items-center gap-2">
        {uploading ? "Adding Photos…" : "Add Photos"}
        <input
          type="file"
          multiple
          accept="image/jpeg,image/png,image/webp"
          aria-label={`Add Photos to your Review of ${placeName}`}
          disabled={uploading}
          onChange={(e) => {
            const files = Array.from(e.target.files ?? []);
            e.target.value = ""; // picking the same file again still counts as a change
            if (files.length) void add(files);
          }}
        />
      </label>
      {problems.length > 0 && (
        <div role="alert" className="rounded bg-avoid-50 px-2 py-1 text-avoid">
          {problems.map((problem) => (
            <p key={problem}>{problem}</p>
          ))}
        </div>
      )}
    </div>
  );
}
