import { useQuery } from "@apollo/client/react";
import { Link } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import { formatDay, ModerationNote } from "./parts";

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
  const { data, error } = useQuery(MyReviewsDocument, { fetchPolicy: "cache-and-network" });
  const reviews = data?.myReviews ?? [];
  return (
    <section className="mx-auto flex max-w-2xl flex-col gap-2">
      <h1 className="text-xl font-semibold">My Reviews</h1>
      {error && (
        <p role="alert" className="rounded bg-red-50 px-3 py-2 text-red-800">
          {errorMessage(error)}
        </p>
      )}
      {data && reviews.length === 0 && <p className="text-sm text-slate-600">You haven&apos;t written a Review yet.</p>}
      <ul aria-label="My Reviews" className="flex flex-col gap-2">
        {reviews.map((review) => (
          <li key={review.id} className="rounded border px-3 py-2 text-sm">
            <p className="font-medium">
              <Link to={`/places/${review.placeId}`} className="underline">
                {review.placeName}
              </Link>{" "}
              · Safety {review.safetyScore}/5 · visited {formatDay(review.visitedOn)}
            </p>
            {review.text && <p>{review.text}</p>}
            <ModerationNote status={review.moderationStatus} reason={review.moderationReason} />
            {review.moderationStatus === "APPROVED" && (
              <p className="mt-1 text-xs text-slate-600">
                Helpful {review.upvoteCount} · Not helpful {review.downvoteCount}
              </p>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
