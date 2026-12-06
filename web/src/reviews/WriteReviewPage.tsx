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
          <Link to="/activity?tab=reviews" className="underline">
            your Reviews on Your activity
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
  const field = "rounded-md border border-line bg-paper px-3 py-2";
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <header className="flex flex-col gap-1">
        <p className="text-xs font-semibold tracking-wider text-forest-700 uppercase">Write a Review</p>
        <h1 className="text-4xl font-medium tracking-tight md:text-5xl">
          {name ? `Review ${name}` : "Write a Review"}
        </h1>
        <p className="text-muted">
          How safe did it feel? Rate Safety from your own visit; bad experiences are welcome.
        </p>
      </header>
      {error && (
        <p role="alert" className="rounded-md bg-avoid-50 px-3 py-2 text-avoid">
          {error}
        </p>
      )}
      <div className="grid gap-4 lg:grid-cols-2">
        <section className="flex flex-col gap-4 rounded-xl border border-line bg-card p-4">
          <AspectRating aspect="Safety" value={safety} onChange={setSafety} required />
          <div className="flex flex-col gap-3 border-t border-line pt-4">
            <p className="flex items-center justify-between">
              <span className="font-serif text-xl">Rate other Aspects</span>
              <span className="rounded-full bg-forest-50 px-2 py-0.5 text-xs text-forest-800">Optional</span>
            </p>
            {(Object.keys(OPTIONAL_ASPECTS) as OptionalAspect[]).map((aspect) => {
              const key = OPTIONAL_ASPECTS[aspect];
              return (
                <AspectRating
                  key={aspect}
                  aspect={ASPECT_TEXT[aspect]}
                  value={ratings[key]}
                  onChange={(score) => setRatings((current) => ({ ...current, [key]: score }))}
                />
              );
            })}
          </div>
          <label className="flex flex-col gap-1 border-t border-line pt-4 text-sm font-medium">
            Tourism Type
            <select
              required
              value={tourismType}
              onChange={(e) => setTourismType(e.target.value as TourismType)}
              className={`${field} font-normal`}
            >
              <option value="">Choose…</option>
              {(Object.keys(TOURISM_TYPE_TEXT) as TourismType[]).map((type) => (
                <option key={type} value={type}>
                  {TOURISM_TYPE_TEXT[type]}
                </option>
              ))}
            </select>
          </label>
        </section>
        <section className="flex flex-col gap-4 self-start rounded-xl border border-line bg-card p-4">
          <h2 className="text-2xl">About your Review</h2>
          <div className="flex flex-col gap-1 text-sm">
            <label htmlFor="visited-on" className="font-medium">
              Day you visited
            </label>
            <input
              id="visited-on"
              type="date"
              value={visitedOn}
              max={today()}
              aria-describedby="visited-on-hint"
              onChange={(e) => setVisitedOn(e.target.value)}
              className={field}
            />
            <span id="visited-on-hint" className="text-xs text-muted">
              Leave empty for today.
            </span>
          </div>
          <label className="flex flex-col gap-1 text-sm font-medium">
            Your Review
            <textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={4}
              className={`${field} font-normal`}
            />
          </label>
          <div className="flex flex-col gap-1 text-sm">
            <label className="flex flex-col gap-1 font-medium">
              Photos
              <input
                type="file"
                multiple
                accept="image/jpeg,image/png,image/webp"
                aria-describedby="photos-hint"
                onChange={(e) => setPhotos(Array.from(e.target.files ?? []))}
                className="rounded-md border border-dashed border-line bg-paper px-3 py-2 font-normal"
              />
            </label>
            <span id="photos-hint" className="text-xs text-muted">
              Up to 10. An Automated Check screens every Review with text and every Photo; location and camera details
              are removed from Photos before they&apos;re published.
            </span>
          </div>
          <div className="flex items-center justify-between gap-3 border-t border-line pt-4">
            <p className="text-xs text-muted">With text, it&apos;s public once it passes the Automated Check.</p>
            <button
              type="submit"
              disabled={loading || addingPhotos}
              className="rounded-md bg-forest-900 px-4 py-2 text-sm font-medium text-white hover:bg-forest-800 disabled:opacity-60"
            >
              {addingPhotos ? "Adding Photos…" : "Post Review"}
            </button>
          </div>
        </section>
      </div>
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
  const chip =
    "relative grid h-8 min-w-8 cursor-pointer place-items-center rounded-md border border-line bg-paper px-2 text-sm has-checked:border-forest-900 has-checked:bg-forest-900 has-checked:text-white has-focus-visible:ring-2 has-focus-visible:ring-forest-700";
  return (
    <div role="radiogroup" aria-labelledby={id} className="flex flex-wrap items-center gap-2">
      <span id={id} className={required ? "w-full font-serif text-xl" : "w-28 text-sm font-medium"}>
        {aspect}
        {required && (
          <span aria-hidden="true" className="text-avoid">
            {" "}
            *
          </span>
        )}
      </span>
      {!required && (
        <label className={chip}>
          <input
            type="radio"
            name={id}
            checked={value === null}
            onChange={() => onChange(null)}
            className="absolute inset-0 cursor-pointer appearance-none opacity-0"
          />
          Not rated
        </label>
      )}
      {SCORES.map((score) => (
        <label key={score} className={chip}>
          <input
            type="radio"
            name={id}
            required={required}
            checked={value === score}
            onChange={() => onChange(score)}
            className="absolute inset-0 cursor-pointer appearance-none opacity-0"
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
