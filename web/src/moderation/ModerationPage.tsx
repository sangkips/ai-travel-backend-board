import type { ApolloCache } from "@apollo/client";
import { useMutation, useQuery } from "@apollo/client/react";
import { useState } from "react";
import { Link } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { ModeratorDecision, ReportReason } from "@/gql/graphql";
import { REPORT_REASON_TEXT } from "@/places/labels";

const ModeratorQueueDocument = graphql(`
  query ModeratorQueue {
    moderatorQueue(limit: 50) {
      reviews {
        review {
          id
          placeName
          authorName
          safetyScore
          text
        }
        reportReasons
      }
      photos {
        photo {
          id
        }
        reportReasons
        viewUrl
      }
    }
  }
`);

const ModerateReviewDocument = graphql(`
  mutation ModerateReview($reviewId: UUID!, $decision: ModeratorDecision!, $reason: String) {
    moderateReview(reviewId: $reviewId, decision: $decision, reason: $reason) {
      id
      moderationStatus
      moderationReason
    }
  }
`);

const ModeratePhotoDocument = graphql(`
  mutation ModeratePhoto($photoId: UUID!, $decision: ModeratorDecision!, $reason: String) {
    moderatePhoto(photoId: $photoId, decision: $decision, reason: $reason) {
      id
      moderationStatus
      moderationReason
    }
  }
`);

/**
 * After a decision: the item leaves the cached Queue at once (so it can't be decided twice, and the rest of the
 * Queue, with any reasons being typed, stays as it is), and what the Place shows (its Reviews, Photos, ratings
 * and Safety Label) loads again.
 */
function afterDecision(list: "reviews" | "photos", id: string) {
  return {
    update(cache: ApolloCache) {
      cache.updateQuery({ query: ModeratorQueueDocument }, (data) => {
        if (!data) return data;
        const { reviews, photos } = data.moderatorQueue;
        return {
          moderatorQueue: {
            ...data.moderatorQueue,
            reviews: list === "reviews" ? reviews.filter((q) => q.review.id !== id) : reviews,
            photos: list === "photos" ? photos.filter((q) => q.photo.id !== id) : photos,
          },
        };
      });
      for (const fieldName of ["placeReviews", "place", "nearbyPlaces"]) cache.evict({ fieldName });
      cache.gc();
    },
  };
}

/** The Moderator Queue (GLOSSARY.md): everything that Needs Review, oldest first. Moderators only. */
export function ModerationPage() {
  const { me, hasToken } = useAuth();
  if (!me && hasToken) return null; // `me` is loading
  if (!me) return <Link to="/sign-in">Sign in to moderate</Link>;
  if (!me.isModerator) return <p>Only Moderators can see the Moderator Queue.</p>;
  return <ModeratorQueue />;
}

function ModeratorQueue() {
  const { data, error } = useQuery(ModeratorQueueDocument, { fetchPolicy: "cache-and-network" });
  if (error)
    return (
      <p role="alert" className="rounded bg-avoid-50 px-3 py-2 text-avoid">
        {errorMessage(error)}
      </p>
    );
  if (!data) return null;
  const { reviews, photos } = data.moderatorQueue;
  return (
    <section className="flex flex-col gap-3">
      <h1 className="text-xl font-semibold">Moderator Queue</h1>
      {reviews.length === 0 && photos.length === 0 && <p className="text-sm text-muted">Nothing Needs Review.</p>}
      <h2 className="text-lg font-semibold">Reviews</h2>
      <ul aria-label="Reviews that Need Review" className="flex flex-col gap-2">
        {reviews.map(({ review, reportReasons }) => (
          <li key={review.id} className="rounded-md border border-line bg-card px-3 py-2 text-sm">
            <p className="font-medium">
              {review.authorName ?? "A former member"} on {review.placeName} · Safety {review.safetyScore}/5
            </p>
            {review.text && <p>{review.text}</p>}
            <p className="text-xs text-muted">{reportSummary(reportReasons)}</p>
            <DecideReview reviewId={review.id} />
          </li>
        ))}
      </ul>
      <h2 className="text-lg font-semibold">Photos</h2>
      <ul aria-label="Photos that Need Review" className="flex flex-col gap-2">
        {photos.map(({ photo, reportReasons, viewUrl }) => (
          <li key={photo.id} className="rounded-md border border-line bg-card px-3 py-2 text-sm">
            {/* A short-lived link to the private file: Photos that Need Review aren't public. */}
            <img src={viewUrl} alt="Photo that Needs Review" className="max-h-64 rounded object-contain" />
            <p className="text-xs text-muted">{reportSummary(reportReasons)}</p>
            <DecidePhoto photoId={photo.id} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function DecideReview({ reviewId }: { reviewId: string }) {
  const [moderate, { loading }] = useMutation(ModerateReviewDocument, afterDecision("reviews", reviewId));
  return (
    <Decide
      loading={loading}
      decide={async (decision, reason) => void (await moderate({ variables: { reviewId, decision, reason } }))}
    />
  );
}

function DecidePhoto({ photoId }: { photoId: string }) {
  const [moderate, { loading }] = useMutation(ModeratePhotoDocument, afterDecision("photos", photoId));
  return (
    <Decide
      loading={loading}
      decide={async (decision, reason) => void (await moderate({ variables: { photoId, decision, reason } }))}
    />
  );
}

/** Approve (publish or restore) what Needs Review, or Reject it with a reason its author is told. */
function Decide({
  loading,
  decide: send,
}: {
  loading: boolean;
  decide: (decision: ModeratorDecision, reason: string | null) => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function decide(decision: ModeratorDecision) {
    setError(null);
    try {
      await send(decision, decision === "REJECT" ? reason : null);
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2">
      <button
        type="button"
        disabled={loading}
        onClick={() => void decide("APPROVE")}
        className="rounded-md border border-line bg-card px-2 py-0.5 text-xs"
      >
        Approve
      </button>
      <label className="flex items-center gap-1 text-xs">
        Reason, for the author
        <input
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          className="rounded-md border border-line bg-card px-1"
        />
      </label>
      <button
        type="button"
        disabled={loading}
        onClick={() => void decide("REJECT")}
        className="rounded-md border border-line bg-card px-2 py-0.5 text-xs"
      >
        Reject
      </button>
      {error && (
        <span role="alert" className="text-xs text-avoid">
          {error}
        </span>
      )}
    </div>
  );
}

/** "Reported 3 times: Spam (2), Personal info", in the order reasons were first given. */
function reportSummary(reasons: ReportReason[]) {
  if (reasons.length === 0) return "Not Reported: the Automated Check couldn't decide";
  const counts = new Map<ReportReason, number>();
  for (const reason of reasons) counts.set(reason, (counts.get(reason) ?? 0) + 1);
  const parts = [...counts].map(([reason, n]) => REPORT_REASON_TEXT[reason] + (n > 1 ? ` (${n})` : ""));
  return `Reported ${reasons.length} ${reasons.length === 1 ? "time" : "times"}: ${parts.join(", ")}`;
}
