import { useMutation, useQuery } from "@apollo/client/react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { TourismType } from "@/gql/graphql";
import { isPlaceId } from "@/places/ids";
import { ASPECT_TEXT, TOURISM_TYPE_TEXT } from "@/places/labels";
import { photoFailure, photoProblem, useUploadPhoto } from "./uploadPhoto";

const ReviewedPlaceDocument = graphql(`
  query ReviewedPlace($placeId: ID!) {
    place(placeId: $placeId) {
      id
      name
    }
  }
`);

const CreateReviewDocument = graphql(`
  mutation CreateReview($data: CreateReviewInput!) {
    createReview(data: $data) {
      id
    }
  }
`);

const SCORES = [1, 2, 3, 4, 5];
// The Aspects a Review may leave unrated, and the createReview field each one goes in.
const OPTIONAL_ASPECTS = {
  FOOD: "foodRating",
  CLEANLINESS: "cleanlinessRating",
  VALUE: "valueRating",
  ACCESSIBILITY: "accessibilityRating",
  TRANSPORT: "transportRating",
} as const;
type OptionalAspect = keyof typeof OPTIONAL_ASPECTS;
type OptionalRatings = Record<(typeof OPTIONAL_ASPECTS)[OptionalAspect], number | null>;
const NOT_RATED: OptionalRatings = {
  foodRating: null,
  cleanlinessRating: null,
  valueRating: null,
  accessibilityRating: null,
  transportRating: null,
};

/** Write a Review of a Place: Safety and Tourism Type required, the rest optional. */
export function WriteReviewPage() {
  const { placeId = "" } = useParams();
  const { me, hasToken } = useAuth();
  // A stored token whose `me` is loading or couldn't be checked (the header says why): not signed out.
  if (!me && hasToken) return null;
  if (!me) {
    return (
      <p className="mx-auto max-w-sm">
        <Link to="/sign-in" className="underline">
          Sign in to write a Review
        </Link>
      </p>
    );
  }
  // A malformed link is just a Place we couldn't find: don't send it to the API.
  if (!isPlaceId(placeId)) return <NotFound />;
  return <ReviewForm placeId={placeId} />;
}

function ReviewForm({ placeId }: { placeId: string }) {
  const navigate = useNavigate();
  const place = useQuery(ReviewedPlaceDocument, { variables: { placeId } });
  const [createReview, { loading }] = useMutation(CreateReviewDocument);
  const [safety, setSafety] = useState<number | null>(null);
  const [tourismType, setTourismType] = useState<TourismType | "">("");
  const [text, setText] = useState("");
  const [ratings, setRatings] = useState<OptionalRatings>(NOT_RATED);
  const [visitedOn, setVisitedOn] = useState("");
  const [photos, setPhotos] = useState<File[]>([]);
  const uploadPhoto = useUploadPhoto();
  // Photos that couldn't be added once the Review was posted: it exists, so the form must not post it again.
  const [addingPhotos, setAddingPhotos] = useState(false);
  const [failedPhotos, setFailedPhotos] = useState<string[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (safety === null || !tourismType) return; // the browser asks for them (required)
    const problem = photoProblem(photos);
    if (problem) {
      setError(problem);
      return;
    }
    setError(null);
    try {
      const { data } = await createReview({
        variables: {
          data: {
            placeId,
            safetyScore: safety,
            tourismType,
            text: text.trim() || null,
            visitedOn: visitedOn || today(), // the visitor's today, not the API's (it may be a day ahead)
            ...ratings,
          },
        },
        // Cached lists don't have it, and a Review without text is published at once, changing the Place's
        // Safety Label and averages (on its page, on the map, among its Parent's Child Places): load them again.
        update(cache) {
          cache.evict({ fieldName: "placeReviews" });
          cache.evict({ fieldName: "myReviews" });
          cache.evict({ fieldName: "nearbyPlaces" });
          cache.evict({ fieldName: "place", args: { placeId } });
          cache.evict({ id: cache.identify({ __typename: "GQLPlace", id: placeId }) });
          cache.gc();
        },
      });
      const reviewId = data?.createReview.id;
      const failed: string[] = [];
      setAddingPhotos(true); // the Review is posted: it mustn't be posted again
      if (reviewId) {
        for (const photo of photos) {
          // One at a time, in order; one failing doesn't stop the others.
          try {
            await uploadPhoto(reviewId, photo);
          } catch (failure) {
            failed.push(photoFailure(photo.name, failure));
          }
        }
      }
      setAddingPhotos(false);
      if (failed.length) setFailedPhotos(failed);
      else void navigate(`/places/${placeId}`);
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  if (place.data && !place.data.place) return <NotFound />;
  if (failedPhotos) {
    return (
      <div
        role="alert"
        className="mx-auto flex max-w-xl flex-col gap-2 rounded bg-caution-50 px-3 py-2 text-caution-ink"
      >
        {failedPhotos.map((failure) => (
          <p key={failure}>Your Review is posted, but {failure}</p>
        ))}
        <p>
          You can add Photos to it from{" "}
          <Link to="/my-reviews" className="underline">
            My Reviews
          </Link>
          , or{" "}
          <Link to={`/places/${placeId}`} className="underline">
            go back to the Place
          </Link>
          .
        </p>
      </div>
    );
  }
  const name = place.data?.place?.name;
  return (
    <form onSubmit={submit} className="mx-auto flex max-w-xl flex-col gap-3">
      <h1 className="text-xl font-semibold">{name ? `Review ${name}` : "Write a Review"}</h1>
      {error && (
        <p role="alert" className="rounded bg-avoid-50 px-3 py-2 text-avoid">
          {error}
        </p>
      )}
      <AspectRating aspect="Safety" value={safety} onChange={setSafety} required />
      {(Object.keys(OPTIONAL_ASPECTS) as OptionalAspect[]).map((aspect) => {
        const field = OPTIONAL_ASPECTS[aspect];
        return (
          <AspectRating
            key={aspect}
            aspect={ASPECT_TEXT[aspect]}
            value={ratings[field]}
            onChange={(score) => setRatings((current) => ({ ...current, [field]: score }))}
          />
        );
      })}
      <label className="flex flex-col gap-1">
        Tourism Type
        <select
          required
          value={tourismType}
          onChange={(e) => setTourismType(e.target.value as TourismType)}
          className="rounded-md border border-line bg-card px-2 py-1"
        >
          <option value="">Choose…</option>
          {(Object.keys(TOURISM_TYPE_TEXT) as TourismType[]).map((type) => (
            <option key={type} value={type}>
              {TOURISM_TYPE_TEXT[type]}
            </option>
          ))}
        </select>
      </label>
      <div className="flex flex-col gap-1">
        <label htmlFor="visited-on">Day you visited</label>
        <input
          id="visited-on"
          type="date"
          value={visitedOn}
          max={today()}
          aria-describedby="visited-on-hint"
          onChange={(e) => setVisitedOn(e.target.value)}
          className="rounded-md border border-line bg-card px-2 py-1"
        />
        <span id="visited-on-hint" className="text-xs text-muted">
          Leave empty for today.
        </span>
      </div>
      <label className="flex flex-col gap-1">
        Your Review
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={4}
          className="rounded-md border border-line bg-card px-2 py-1"
        />
      </label>
      <label className="flex flex-col gap-1">
        Photos
        <input
          type="file"
          multiple
          accept="image/jpeg,image/png,image/webp"
          onChange={(e) => setPhotos(Array.from(e.target.files ?? []))}
        />
      </label>
      <button
        type="submit"
        disabled={loading || addingPhotos}
        className="self-start rounded bg-forest-900 px-3 py-2 text-white"
      >
        {addingPhotos ? "Adding Photos…" : "Post Review"}
      </button>
    </form>
  );
}

/** A 1–5 Aspect Rating; an optional one can be left "Not rated". */
function AspectRating({
  aspect,
  value,
  onChange,
  required = false,
}: {
  aspect: string;
  value: number | null;
  onChange(score: number | null): void;
  required?: boolean;
}) {
  const id = `aspect-${aspect.toLowerCase()}`;
  return (
    <div role="radiogroup" aria-labelledby={id} className="flex flex-wrap items-center gap-3">
      <span id={id} className="w-28 font-medium">
        {aspect}
      </span>
      {!required && (
        <label className="flex items-center gap-1">
          <input type="radio" name={id} checked={value === null} onChange={() => onChange(null)} />
          Not rated
        </label>
      )}
      {SCORES.map((score) => (
        <label key={score} className="flex items-center gap-1">
          <input
            type="radio"
            name={id}
            required={required}
            checked={value === score}
            onChange={() => onChange(score)}
          />
          {score}
        </label>
      ))}
    </div>
  );
}

/** Today as the visitor's own date ("2026-12-05"), the latest day a visit can be. */
function today(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

function NotFound() {
  return <p className="text-muted">We couldn&apos;t find this Place.</p>;
}
