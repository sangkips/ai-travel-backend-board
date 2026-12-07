import type { ApolloCache } from "@apollo/client";
import { useMutation, useQuery } from "@apollo/client/react";
import { useState } from "react";
import { Link } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { CheckStage, ModerationStatus, ModeratorDecision, ReportReason } from "@/gql/graphql";
import { CHECK_STAGE_TEXT, MODERATION_STATUS_TEXT, REPORT_REASON_TEXT } from "@/places/labels";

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
        checkVerdicts {
          stage
          outcome
          reason
          checkedAt
        }
      }
      photos {
        photo {
          id
        }
        reportReasons
        viewUrl
        checkVerdicts {
          stage
          outcome
          reason
          checkedAt
        }
      }
      rejectedReviews {
        review {
          id
          placeName
          authorName
          safetyScore
          text
        }
        checkVerdicts {
          stage
          outcome
          reason
          checkedAt
        }
      }
      rejectedPhotos {
        photo {
          id
        }
        viewUrl
        checkVerdicts {
          stage
          outcome
          reason
          checkedAt
        }
      }
    }
  }
`);

const OverturnReviewRejectionDocument = graphql(`
  mutation OverturnReviewRejection($reviewId: UUID!) {
    overturnReviewRejection(reviewId: $reviewId) {
      id
      moderationStatus
      moderationReason
    }
  }
`);

const OverturnPhotoRejectionDocument = graphql(`
  mutation OverturnPhotoRejection($photoId: UUID!) {
    overturnPhotoRejection(photoId: $photoId) {
      id
      moderationStatus
      moderationReason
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
function afterDecision(list: "reviews" | "photos" | "rejectedReviews" | "rejectedPhotos", id: string) {
  return {
    update(cache: ApolloCache) {
      cache.updateQuery({ query: ModeratorQueueDocument }, (data) => {
        if (!data) return data;
        const { reviews, photos, rejectedReviews, rejectedPhotos } = data.moderatorQueue;
        return {
          moderatorQueue: {
            ...data.moderatorQueue,
            reviews: list === "reviews" ? reviews.filter((q) => q.review.id !== id) : reviews,
            photos: list === "photos" ? photos.filter((q) => q.photo.id !== id) : photos,
            rejectedReviews:
              list === "rejectedReviews" ? rejectedReviews.filter((q) => q.review.id !== id) : rejectedReviews,
            rejectedPhotos:
              list === "rejectedPhotos" ? rejectedPhotos.filter((q) => q.photo.id !== id) : rejectedPhotos,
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
  const { reviews, photos, rejectedReviews, rejectedPhotos } = data.moderatorQueue;
  const card = "grid gap-4 rounded-xl border border-line bg-card p-4 text-sm lg:grid-cols-[1fr_18rem]";
  return (
    <section className="flex flex-col gap-5">
      <header className="flex flex-col gap-1">
        <p className="text-xs font-semibold tracking-wider text-forest-700 uppercase">Trust &amp; safety</p>
        <h1 className="text-4xl font-medium tracking-tight md:text-5xl">Moderator Queue</h1>
        <p className="text-muted">
          What Needs Review, oldest first. Honest bad experiences of a Place should stay visible.
        </p>
      </header>
      {reviews.length === 0 && photos.length === 0 && (
        <p className="rounded-xl bg-forest-50 p-4 text-sm text-muted">Nothing Needs Review.</p>
      )}
      <h2 className="text-2xl">Reviews</h2>
      <ul aria-label="Reviews that Need Review" className="flex flex-col gap-3">
        {reviews.map(({ review, reportReasons, checkVerdicts }) => (
          <li key={review.id} className={card}>
            <div className="flex flex-col gap-1">
              <p className="font-serif text-xl">{review.placeName}</p>
              <p className="text-xs text-muted">
                {review.authorName ?? "A former member"} · Safety {review.safetyScore}/5
              </p>
              {review.text && <p className="mt-1">&ldquo;{review.text}&rdquo;</p>}
              <p className="mt-2 rounded-md bg-caution-50 px-2 py-1 text-xs text-caution-ink">
                {reportSummary(reportReasons)}
              </p>
              <CheckVerdicts verdicts={checkVerdicts} />
            </div>
            <DecideReview reviewId={review.id} />
          </li>
        ))}
      </ul>
      <h2 className="text-2xl">Photos</h2>
      <ul aria-label="Photos that Need Review" className="flex flex-col gap-3">
        {photos.map(({ photo, reportReasons, viewUrl, checkVerdicts }) => (
          <li key={photo.id} className={card}>
            <div className="flex flex-col gap-2">
              {/* A short-lived link to the private file: Photos that Need Review aren't public. */}
              <img
                src={viewUrl}
                alt="Photo that Needs Review"
                className="max-h-64 self-start rounded-lg object-contain"
              />
              <p className="rounded-md bg-caution-50 px-2 py-1 text-xs text-caution-ink">
                {reportSummary(reportReasons)}
              </p>
              <CheckVerdicts verdicts={checkVerdicts} />
            </div>
            <DecidePhoto photoId={photo.id} />
          </li>
        ))}
      </ul>
      <header className="mt-4 flex flex-col gap-1">
        <h2 className="text-2xl">Rejected by the Automated Check</h2>
        <p className="text-muted">
          For 30 days after the check Rejects something, a Moderator can overturn that: Approve publishes it.
        </p>
      </header>
      {rejectedReviews.length === 0 && rejectedPhotos.length === 0 && (
        <p className="rounded-xl bg-forest-50 p-4 text-sm text-muted">Nothing Rejected in the last 30 days.</p>
      )}
      <ul aria-label="Reviews Rejected by the Automated Check" className="flex flex-col gap-3">
        {rejectedReviews.map(({ review, checkVerdicts }) => (
          <li key={review.id} className={card}>
            <div className="flex flex-col gap-1">
              <p className="font-serif text-xl">{review.placeName}</p>
              <p className="text-xs text-muted">
                {review.authorName ?? "A former member"} · Safety {review.safetyScore}/5
              </p>
              {review.text && <p className="mt-1">&ldquo;{review.text}&rdquo;</p>}
              <CheckVerdicts verdicts={checkVerdicts} />
            </div>
            <OverturnReview reviewId={review.id} />
          </li>
        ))}
      </ul>
      <ul aria-label="Photos Rejected by the Automated Check" className="flex flex-col gap-3">
        {rejectedPhotos.map(({ photo, viewUrl, checkVerdicts }) => (
          <li key={photo.id} className={card}>
            <div className="flex flex-col gap-2">
              {/* A short-lived link to the privately kept, cleaned copy. */}
              <img
                src={viewUrl}
                alt="Photo the Automated Check Rejected"
                className="max-h-64 self-start rounded-lg object-contain"
              />
              <CheckVerdicts verdicts={checkVerdicts} />
            </div>
            <OverturnPhoto photoId={photo.id} />
          </li>
        ))}
      </ul>
    </section>
  );
}

function OverturnReview({ reviewId }: { reviewId: string }) {
  const [overturn, { loading }] = useMutation(
    OverturnReviewRejectionDocument,
    afterDecision("rejectedReviews", reviewId),
  );
  return <Overturn loading={loading} overturn={async () => void (await overturn({ variables: { reviewId } }))} />;
}

function OverturnPhoto({ photoId }: { photoId: string }) {
  const [overturn, { loading }] = useMutation(OverturnPhotoRejectionDocument, afterDecision("rejectedPhotos", photoId));
  return <Overturn loading={loading} overturn={async () => void (await overturn({ variables: { photoId } }))} />;
}

/** Overturn a Rejection by the Automated Check: Approve publishes it. */
function Overturn({ loading, overturn }: { loading: boolean; overturn: () => Promise<void> }) {
  const [error, setError] = useState<string | null>(null);
  async function approve() {
    setError(null);
    try {
      await overturn();
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }
  return (
    <div className="flex flex-col gap-2 rounded-lg bg-paper p-3">
      <p className="font-serif text-lg">Overturn</p>
      <button
        type="button"
        disabled={loading}
        onClick={() => void approve()}
        className="rounded-md bg-forest-900 px-3 py-1.5 text-white hover:bg-forest-800 disabled:opacity-60"
      >
        Approve
      </button>
      {error && (
        <span role="alert" className="text-xs text-avoid">
          {error}
        </span>
      )}
    </div>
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
    <div className="flex flex-col gap-2 rounded-lg bg-paper p-3">
      <p className="font-serif text-lg">Decision</p>
      <button
        type="button"
        disabled={loading}
        onClick={() => void decide("APPROVE")}
        className="rounded-md bg-forest-900 px-3 py-1.5 text-white hover:bg-forest-800 disabled:opacity-60"
      >
        Approve
      </button>
      <label className="mt-1 flex flex-col gap-1 text-xs font-medium">
        Reason, for the author
        <input
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          className="rounded-md border border-line bg-card px-2 py-1 font-normal"
        />
      </label>
      <button
        type="button"
        disabled={loading}
        onClick={() => void decide("REJECT")}
        className="rounded-md border border-avoid bg-card px-3 py-1.5 text-avoid disabled:opacity-60"
      >
        Reject
      </button>
      <p className="text-xs text-muted">The author is told why something is Rejected.</p>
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

/** Every Check Verdict kept on an item, oldest first: what the Automated Check decided at each stage, and why. */
function CheckVerdicts({
  verdicts,
}: {
  verdicts: { stage: CheckStage; outcome: ModerationStatus; reason?: string | null }[];
}) {
  if (verdicts.length === 0) return null;
  return (
    <ul aria-label="What the Automated Check said" className="flex flex-col gap-1 text-xs">
      {verdicts.map((verdict, n) => (
        <li key={n} className="rounded-md bg-paper px-2 py-1">
          <span className="font-medium">{CHECK_STAGE_TEXT[verdict.stage]}:</span>{" "}
          {MODERATION_STATUS_TEXT[verdict.outcome]}
          {verdict.reason && `: ${verdict.reason}`}
        </li>
      ))}
    </ul>
  );
}
