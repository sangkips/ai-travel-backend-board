import { useSubscription } from "@apollo/client/react";
import { useState } from "react";
import { Link } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { graphql } from "@/gql";

// Only ids: the API resolves a subscription's fields on a session that lives as long as the WebSocket, so a
// field that needs the database (like placeName) would hold a connection until the tab closes.
const ReviewAddedToMyPlaceDocument = graphql(`
  subscription ReviewAddedToMyPlace {
    reviewAddedToMyPlace {
      id
      placeId
    }
  }
`);

const PlaceNameDocument = graphql(`
  query PlaceName($placeId: ID!) {
    place(placeId: $placeId) {
      id
      name
    }
  }
`);

/** While signed in, on any page: a Place the visitor discovered has a new (Approved) Review. */
export function NewReviewNotice() {
  const { me } = useAuth();
  const [latest, setLatest] = useState<{ placeId: string; placeName: string } | null>(null);
  useSubscription(ReviewAddedToMyPlaceDocument, {
    skip: !me,
    onData: ({ client, data }) => {
      const review = data.data?.reviewAddedToMyPlace;
      if (!review) return;
      const { placeId } = review;
      void client
        .query({ query: PlaceNameDocument, variables: { placeId }, fetchPolicy: "network-only" })
        .then(({ data: found }) => {
          if (found?.place) setLatest({ placeId, placeName: found.place.name });
        })
        .catch(() => {}); // the header's notifications still show it
      // Approving it also notified the Discoverer, and changed the Place's Reviews and ratings: they load again.
      const { cache } = client;
      cache.evict({ fieldName: "notifications" });
      cache.evict({ fieldName: "placeReviews" }); // (keyed by page too, so every page of every Place)
      cache.evict({ fieldName: "place", args: { placeId: review.placeId } });
      cache.evict({ fieldName: "nearbyPlaces" }); // its Safety Label may have changed, on the map too
      cache.evict({ fieldName: "myPlaces" }); // and among your Places on Your activity
      cache.gc();
    },
  });
  if (!latest) return null;
  return (
    <p role="status" className="flex items-center gap-3 bg-forest-50 px-4 py-2 text-sm text-forest-900">
      <span>
        New Review of{" "}
        <Link to={`/places/${latest.placeId}`} className="underline">
          {latest.placeName}
        </Link>
      </span>
      <button
        type="button"
        onClick={() => setLatest(null)}
        className="rounded-md border border-line bg-card px-2 py-0.5 text-xs"
      >
        Dismiss
      </button>
    </p>
  );
}
