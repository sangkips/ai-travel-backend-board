import { useMutation, useQuery } from "@apollo/client/react";
import { useState } from "react";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import { ReportReviewLink } from "@/moderation/Report";
import { formatDay, ModerationNote } from "@/reviews/parts";

const PlaceReviewsDocument = graphql(`
  query PlaceReviews($placeId: ID!, $limit: Int!, $offset: Int!) {
    placeReviews(placeId: $placeId, limit: $limit, offset: $offset) {
      id
      authorId
      authorName
      roleAtTime
      safetyScore
      text
      visitedOn
      moderationStatus
      moderationReason
      upvoteCount
      downvoteCount
      myVote
    }
  }
`);

const VoteReviewDocument = graphql(`
  mutation VoteReview($data: VoteInput!) {
    voteReview(data: $data) {
      id
      upvoteCount
      downvoteCount
      myVote
    }
  }
`);

const PAGE = 10;

/**
 * A Place's Reviews (Approved ones newest first, plus your own in any status), a page at a time.
 * Render it keyed by the Place, so paging state never carries over to another Place.
 */
export function PlaceReviews({ placeId, placeName }: { placeId: string; placeName: string }) {
  const { me } = useAuth();
  const { data, error, fetchMore } = useQuery(PlaceReviewsDocument, {
    variables: { placeId, limit: PAGE, offset: 0 },
  });
  const [exhausted, setExhausted] = useState(false); // the last page came back short
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);
  const reviews = data?.placeReviews ?? [];
  // Whole pages loaded (also true when coming back to a Place whose pages are cached): there may be more.
  const hasMore = !exhausted && reviews.length > 0 && reviews.length % PAGE === 0;

  async function showMore() {
    if (loadingMore) return;
    setLoadingMore(true);
    setMoreError(null);
    try {
      const { data: more } = await fetchMore({
        variables: { offset: reviews.length },
        updateQuery: (previous, { fetchMoreResult }) => {
          // A Review approved meanwhile shifts later pages: skip any already shown.
          const shown = new Set(previous.placeReviews.map((r) => r.id));
          return {
            placeReviews: [...previous.placeReviews, ...fetchMoreResult.placeReviews.filter((r) => !shown.has(r.id))],
          };
        },
      });
      if ((more?.placeReviews.length ?? 0) < PAGE) setExhausted(true);
    } catch (failure) {
      setMoreError(errorMessage(failure));
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">Reviews</h2>
      {(error || moreError) && (
        <p role="alert" className="rounded bg-avoid-50 px-3 py-2 text-avoid">
          {error ? errorMessage(error) : moreError}
        </p>
      )}
      {data && reviews.length === 0 && <p className="text-sm text-muted">No Reviews yet.</p>}
      <ul aria-label="Reviews" className="flex flex-col gap-2">
        {reviews.map((review) => (
          <li key={review.id} className="rounded-md border border-line bg-card px-3 py-2 text-sm">
            <p className="font-medium">
              {review.authorName ?? "A former member"} · Safety {review.safetyScore}/5 · visited{" "}
              {formatDay(review.visitedOn)}
            </p>
            {review.text && <p>{review.text}</p>}
            <ModerationNote status={review.moderationStatus} reason={review.moderationReason} />
            {me && review.authorId !== me.id ? (
              <>
                <Votes review={review} />
                {review.moderationStatus === "APPROVED" && (
                  <ReportReviewLink
                    reviewId={review.id}
                    placeId={placeId}
                    placeName={placeName}
                    about={`Review by ${review.authorName ?? "a former member"} · visited ${formatDay(review.visitedOn)}`}
                  />
                )}
              </>
            ) : (
              review.moderationStatus === "APPROVED" && (
                <p className="mt-1 text-xs text-muted">
                  Helpful {review.upvoteCount} · Not helpful {review.downvoteCount}
                </p>
              )
            )}
          </li>
        ))}
      </ul>
      {hasMore && (
        <button
          type="button"
          onClick={() => void showMore()}
          disabled={loadingMore}
          className="self-start rounded-md border border-line bg-card px-3 py-1"
        >
          Show more reviews
        </button>
      )}
    </section>
  );
}

/** Helpful / Not helpful (GLOSSARY.md: Vote). A Vote already cast can't be cast again, only changed. */
function Votes({
  review,
}: {
  review: { id: string; upvoteCount: number; downvoteCount: number; myVote?: boolean | null };
}) {
  const [vote, { loading }] = useMutation(VoteReviewDocument);
  const [error, setError] = useState<string | null>(null);

  async function cast(isUpvote: boolean) {
    setError(null);
    try {
      await vote({ variables: { data: { reviewId: review.id, isUpvote } } });
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  const button = (isUpvote: boolean, text: string, count: number) => {
    const pressed = review.myVote === isUpvote;
    return (
      <button
        type="button"
        aria-pressed={pressed}
        disabled={loading || pressed}
        onClick={() => void cast(isUpvote)}
        className="rounded-md border border-line bg-card px-2 py-0.5 text-xs aria-pressed:bg-forest-900 aria-pressed:text-white"
      >
        {text} ({count})
      </button>
    );
  };
  return (
    <div className="mt-1 flex items-center gap-2">
      {button(true, "Helpful", review.upvoteCount)}
      {button(false, "Not helpful", review.downvoteCount)}
      {error && (
        <span role="alert" className="text-xs text-avoid">
          {error}
        </span>
      )}
    </div>
  );
}
