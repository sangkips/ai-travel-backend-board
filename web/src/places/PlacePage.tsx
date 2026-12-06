import { useQuery } from "@apollo/client/react";
import { Link, useParams } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import { ReportPhoto } from "@/moderation/Report";
import { isPlaceId } from "./ids";
import { ASPECT_TEXT, PLACE_KIND_TEXT, SAFETY_LABEL_TEXT } from "./labels";
import { SafetyLabelAlert } from "@/live/SafetyLabelAlert";
import { PlaceReviews } from "./PlaceReviews";
import { MakeCoverPhoto, PlaceTools } from "./PlaceTools";

const PlaceDocument = graphql(`
  query Place($placeId: ID!) {
    place(placeId: $placeId) {
      id
      name
      kind
      lat
      lng
      isDiscoveredByMe
      safetyLabel
      aspects {
        aspect
        average
        ratingCount
      }
      coverPhoto {
        id
        url
      }
      photos(limit: 20) {
        id
        url
        thumbnailUrl
      }
      parentPlace {
        id
        name
      }
      childPlaces {
        id
        name
        safetyLabel
      }
      childSafetySummary {
        safe
        caution
        avoid
        unrated
      }
    }
  }
`);

export function PlacePage() {
  const { placeId = "" } = useParams();
  const { me } = useAuth();
  // A malformed link is just a Place we couldn't find: don't send it to the API.
  const wellFormed = isPlaceId(placeId);
  const { data, error } = useQuery(PlaceDocument, { variables: { placeId }, skip: !wellFormed });

  if (!wellFormed) return <NotFound />;

  if (error) {
    return (
      <p role="alert" className="rounded bg-red-50 px-3 py-2 text-red-800">
        {errorMessage(error)}
      </p>
    );
  }
  if (!data) return null; // loading
  const place = data.place;
  if (!place) return <NotFound />;

  return (
    <article className="mx-auto flex max-w-2xl flex-col gap-4">
      <header>
        <h1 className="text-2xl font-semibold">{place.name}</h1>
        <p className="text-sm text-slate-600">{PLACE_KIND_TEXT[place.kind]}</p>
        {place.parentPlace && (
          <p className="text-sm">
            Inside{" "}
            <Link to={`/places/${place.parentPlace.id}`} className="underline">
              {place.parentPlace.name}
            </Link>
          </p>
        )}
        <p className="font-medium">{SAFETY_LABEL_TEXT[place.safetyLabel]}</p>
        <SafetyLabelAlert key={place.id} placeId={place.id} />
      </header>
      {place.coverPhoto && (
        <img
          src={place.coverPhoto.url}
          alt={`Cover Photo of ${place.name}`}
          className="max-h-80 w-full rounded object-cover"
        />
      )}
      <ul aria-label="Ratings" className="grid grid-cols-2 gap-2 text-sm">
        {place.aspects.map(({ aspect, average, ratingCount }) => (
          <li key={aspect} className="rounded border px-3 py-2">
            <span className="font-medium">{ASPECT_TEXT[aspect]}</span>
            {average === null ? (
              <span className="text-slate-500">Unrated</span>
            ) : (
              <span>
                {average.toFixed(1)} from {ratingCount} {ratingCount === 1 ? "rating" : "ratings"}
              </span>
            )}
          </li>
        ))}
      </ul>
      {place.photos.length > 0 && (
        <section className="flex flex-col gap-2">
          <h2 className="text-lg font-semibold">Gallery</h2>
          <ul aria-label="Gallery" className="grid grid-cols-3 gap-2">
            {place.photos.map((photo, i) => (
              <li key={photo.id}>
                <a href={photo.url} target="_blank" rel="noreferrer">
                  <img
                    src={photo.thumbnailUrl}
                    alt={`Photo ${i + 1} of ${place.name}`}
                    loading="lazy"
                    className="aspect-square w-full rounded object-cover"
                  />
                </a>
                {me && <ReportPhoto photoId={photo.id} name={`Photo ${i + 1}`} />}
                <MakeCoverPhoto placeId={place.id} photoId={photo.id} name={`Photo ${i + 1}`} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {place.childPlaces.length > 0 && (
        <section className="flex flex-col gap-2">
          <h2 className="text-lg font-semibold">Child Places</h2>
          <p className="text-sm text-slate-600">{insideSummary(place.childSafetySummary)}</p>
          <ul aria-label="Child Places" className="flex flex-col gap-1">
            {place.childPlaces.map((child) => (
              <li key={child.id}>
                <Link to={`/places/${child.id}`} className="flex justify-between rounded border px-3 py-1 text-sm">
                  <span>{child.name}</span>
                  <span>{SAFETY_LABEL_TEXT[child.safetyLabel]}</span>
                </Link>
              </li>
            ))}
          </ul>
          <Link to={`/?inside=${place.id}`} className="self-start text-sm underline">
            Search inside this Place
          </Link>
        </section>
      )}
      <PlaceTools key={`tools-${place.id}`} place={place} />
      <Link to={`/places/${place.id}/review`} className="self-start rounded bg-slate-900 px-3 py-2 text-sm text-white">
        Write a Review
      </Link>
      <PlaceReviews key={place.id} placeId={place.id} />
    </article>
  );
}

/** "2 Child Places: 1 Safe, 1 Caution": a count per Safety Label that occurs (ratings never roll up, ADR 0001). */
function insideSummary(summary: { safe: number; caution: number; avoid: number; unrated: number }): string {
  const parts = (
    [
      [summary.safe, "Safe"],
      [summary.caution, "Caution"],
      [summary.avoid, "Avoid"],
      [summary.unrated, "Unrated"],
    ] as const
  )
    .filter(([count]) => count > 0)
    .map(([count, label]) => `${count} ${label}`);
  const total = summary.safe + summary.caution + summary.avoid + summary.unrated;
  return `${total} ${total === 1 ? "Child Place" : "Child Places"}: ${parts.join(", ")}`;
}

function NotFound() {
  return <p className="text-slate-600">We couldn&apos;t find this Place.</p>;
}
