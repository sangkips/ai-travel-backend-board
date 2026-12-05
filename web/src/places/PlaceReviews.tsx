import { useQuery } from "@apollo/client/react";
import { useState } from "react";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { ModerationStatus } from "@/gql/graphql";

const PlaceReviewsDocument = graphql(`
  query PlaceReviews($placeId: ID!, $limit: Int!, $offset: Int!) {
    placeReviews(placeId: $placeId, limit: $limit, offset: $offset) {
      id
      authorName
      roleAtTime
      safetyScore
      text
      visitedOn
      moderationStatus
      moderationReason
    }
  }
`);

const PAGE = 10;

/**
 * A Place's Reviews (Approved ones newest first, plus your own in any status), a page at a time.
 * Render it keyed by the Place, so paging state never carries over to another Place.
 */
export function PlaceReviews({ placeId }: { placeId: string }) {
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
        <p role="alert" className="rounded bg-red-50 px-3 py-2 text-red-800">
          {error ? errorMessage(error) : moreError}
        </p>
      )}
      {data && reviews.length === 0 && <p className="text-sm text-slate-600">No Reviews yet.</p>}
      <ul aria-label="Reviews" className="flex flex-col gap-2">
        {reviews.map((review) => (
          <li key={review.id} className="rounded border px-3 py-2 text-sm">
            <p className="font-medium">
              {review.authorName ?? "A former member"} · Safety {review.safetyScore}/5 · visited{" "}
              {formatDay(review.visitedOn)}
            </p>
            {review.text && <p>{review.text}</p>}
            <ModerationNote status={review.moderationStatus} reason={review.moderationReason} />
          </li>
        ))}
      </ul>
      {hasMore && (
        <button
          type="button"
          onClick={() => void showMore()}
          disabled={loadingMore}
          className="self-start rounded border px-3 py-1"
        >
          Show more reviews
        </button>
      )}
    </section>
  );
}

/** Only your own Reviews come back unpublished: say where they stand (GLOSSARY.md: Moderation Status). */
function ModerationNote({ status, reason }: { status: ModerationStatus; reason?: string | null }) {
  if (status === "APPROVED") return null;
  const text =
    status === "REJECTED"
      ? `Rejected: ${reason ?? "it broke the rules"}`
      : status === "NEEDS_REVIEW"
        ? "Waiting for a Moderator: only you can see it"
        : "Pending: only you can see it";
  return <p className="mt-1 text-xs font-medium text-amber-800">{text}</p>;
}

/** "1 Nov 2026" for an ISO date ("2026-11-01"), as the visitor's own day (no time zone shift). */
function formatDay(isoDate: string): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Date(year!, month! - 1, day!).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}
