import { useQuery } from "@apollo/client/react";
import { Link, useParams } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import { ReportPhotoLink } from "@/moderation/Report";
import { isPlaceId } from "./ids";
import { ASPECT_TEXT, PLACE_KIND_TEXT, SAFETY_LABEL_TEXT } from "./labels";
import { SafetyLabelAlert } from "@/live/SafetyLabelAlert";
import { PlaceReviews } from "./PlaceReviews";
import { MakeCoverPhoto, PlaceTools } from "./PlaceTools";
import { SafetyBadge } from "./SafetyBadge";
import type { SafetyLabel } from "@/gql/graphql";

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
      <p role="alert" className="rounded bg-avoid-50 px-3 py-2 text-avoid">
        {errorMessage(error)}
      </p>
    );
  }
  if (!data) return null; // loading
  const place = data.place;
  if (!place) return <NotFound />;

  return (
    <article className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <p className="text-xs font-semibold tracking-wider text-forest-700 uppercase">
          {PLACE_KIND_TEXT[place.kind]}
          {place.parentPlace && (
            <>
              {" · Inside "}
              <Link to={`/places/${place.parentPlace.id}`} className="underline">
                {place.parentPlace.name}
              </Link>
            </>
          )}
        </p>
        <h1 className="text-4xl font-medium tracking-tight md:text-5xl">{place.name}</h1>
      </header>
      {/* Phones: the Safety Label first, then the Place, then the tools; wide screens: the Place beside both. */}
      <div className="grid gap-6 lg:grid-cols-[1fr_20rem] lg:grid-rows-[auto_1fr]">
        <aside className="flex flex-col gap-4 lg:col-start-2 lg:row-start-1">
          <section aria-label="Safety Label" className={`rounded-xl p-4 ${LABEL_CARD[place.safetyLabel]}`}>
            <p className="font-serif text-3xl">{SAFETY_LABEL_TEXT[place.safetyLabel]}</p>
            <SafetyLabelAlert key={place.id} placeId={place.id} />
            <p className="mt-2 text-sm opacity-85">
              From recent Safety ratings, one per visitor (their latest Review). A Place stays Unrated until it has
              enough of them.
            </p>
          </section>
          <section className="flex flex-col gap-2 rounded-xl bg-forest-50 p-4">
            <h2 className="text-xl">Been to this Place?</h2>
            <Link
              to={`/places/${place.id}/review`}
              className="self-start rounded-md bg-forest-900 px-4 py-2 text-sm font-medium text-white hover:bg-forest-800"
            >
              Write a Review
            </Link>
          </section>
        </aside>
        <div className="flex flex-col gap-6 lg:col-start-1 lg:row-span-2 lg:row-start-1">
          {place.coverPhoto && (
            <img
              src={place.coverPhoto.url}
              alt={`Cover Photo of ${place.name}`}
              className="max-h-80 w-full rounded-xl object-cover"
            />
          )}
          <ul aria-label="Ratings" className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-3">
            {place.aspects.map(({ aspect, average, ratingCount }) => (
              <li key={aspect} className="flex flex-col rounded-lg border border-line bg-card px-3 py-2">
                <span className="font-medium">{ASPECT_TEXT[aspect]}</span>
                {average === null ? (
                  <span className="text-muted">Unrated</span>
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
              <h2 className="text-2xl">Gallery</h2>
              <ul aria-label="Gallery" className="grid grid-cols-3 gap-2">
                {place.photos.map((photo, i) => (
                  <li key={photo.id} className="flex flex-col gap-1">
                    <a href={photo.url} target="_blank" rel="noreferrer">
                      <img
                        src={photo.thumbnailUrl}
                        alt={`Photo ${i + 1} of ${place.name}`}
                        loading="lazy"
                        className="aspect-square w-full rounded-lg object-cover"
                      />
                    </a>
                    {me && (
                      <ReportPhotoLink
                        photoId={photo.id}
                        name={`Photo ${i + 1}`}
                        placeId={place.id}
                        placeName={place.name}
                      />
                    )}
                    <MakeCoverPhoto placeId={place.id} photoId={photo.id} name={`Photo ${i + 1}`} />
                  </li>
                ))}
              </ul>
            </section>
          )}
          {place.childPlaces.length > 0 && (
            <section className="flex flex-col gap-2">
              <h2 className="text-2xl">Child Places</h2>
              <p className="text-sm text-muted">{insideSummary(place.childSafetySummary)}</p>
              <ul aria-label="Child Places" className="flex flex-col gap-1">
                {place.childPlaces.map((child) => (
                  <li key={child.id}>
                    <Link
                      to={`/places/${child.id}`}
                      className="flex items-center justify-between rounded-lg border border-line bg-card px-3 py-2 text-sm hover:border-forest-700"
                    >
                      <span>{child.name}</span>
                      <SafetyBadge label={child.safetyLabel} />
                    </Link>
                  </li>
                ))}
              </ul>
              <Link to={`/?inside=${place.id}`} className="self-start text-sm underline">
                Search inside this Place
              </Link>
            </section>
          )}
          <PlaceReviews key={place.id} placeId={place.id} placeName={place.name} />
        </div>
        <div className="lg:col-start-2 lg:row-start-2">
          <PlaceTools key={`tools-${place.id}`} place={place} />
        </div>
      </div>
    </article>
  );
}

const LABEL_CARD: Record<SafetyLabel, string> = {
  SAFE: "bg-forest-900 text-white",
  CAUTION: "bg-caution text-ink",
  AVOID: "bg-avoid text-white",
  UNRATED: "bg-unrated text-ink",
};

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
  return <p className="text-muted">We couldn&apos;t find this Place.</p>;
}
