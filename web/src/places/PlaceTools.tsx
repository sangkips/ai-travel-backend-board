import { useMutation, useQuery } from "@apollo/client/react";
import { useState } from "react";
import { Link } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";

const SetCoverPhotoDocument = graphql(`
  mutation SetCoverPhoto($placeId: UUID!, $photoId: UUID) {
    setCoverPhoto(placeId: $placeId, photoId: $photoId) {
      id
      coverPhoto {
        id
        url
      }
    }
  }
`);

const ParentPlaceChoicesDocument = graphql(`
  query ParentPlaceChoices($lat: Float!, $lng: Float!) {
    suggestedParentPlaces(lat: $lat, lng: $lng) {
      id
      name
    }
  }
`);

const SetParentPlaceDocument = graphql(`
  mutation SetParentPlace($placeId: UUID!, $parentPlaceId: UUID) {
    setParentPlace(placeId: $placeId, parentPlaceId: $parentPlaceId) {
      id
      parentPlace {
        id
        name
      }
    }
  }
`);

interface ToolsPlace {
  id: string;
  lat: number;
  lng: number;
  isDiscoveredByMe: boolean;
  coverPhoto?: { id: string } | null;
  parentPlace?: { id: string; name: string } | null;
  childPlaces: { id: string }[];
}

/** Tools for looking after a Place: Moderators draw its Boundary and choose its Cover Photo; they and its
 * Discoverer may move it into a Parent Place. */
export function PlaceTools({ place }: { place: ToolsPlace }) {
  const { me } = useAuth();
  const moderator = Boolean(me?.isModerator);
  if (!me || !(moderator || place.isDiscoveredByMe)) return null;
  return (
    <section aria-label="Place tools" className="flex flex-col gap-2 rounded-md border border-line bg-card px-3 py-2">
      <h2 className="text-lg font-semibold">Place tools</h2>
      {moderator && (
        <Link to={`/places/${place.id}/boundary`} className="self-start text-sm underline">
          Draw Boundary
        </Link>
      )}
      {moderator && place.coverPhoto && <AutomaticCoverPhoto placeId={place.id} coverId={place.coverPhoto.id} />}
      <ParentPlace place={place} />
    </section>
  );
}

/** Move the Place into one of the Places whose Boundary covers it, or to the top level. */
function ParentPlace({ place }: { place: ToolsPlace }) {
  const { data } = useQuery(ParentPlaceChoicesDocument, { variables: { lat: place.lat, lng: place.lng } });
  const [move, { loading }] = useMutation(SetParentPlaceDocument);
  const [choice, setChoice] = useState(place.parentPlace?.id ?? "");
  const [error, setError] = useState<string | null>(null);
  const [moved, setMoved] = useState<string | null>(null);
  // Never the Place itself or one of its Child Places: the API refuses a Place inside itself.
  const inside = new Set([place.id, ...place.childPlaces.map((child) => child.id)]);
  const suggested = (data?.suggestedParentPlaces ?? []).filter((p) => !inside.has(p.id));
  // The current Parent is always a choice, even when its Boundary doesn't cover the Place (or it has none).
  const current = place.parentPlace;
  const choices = current && !suggested.some((p) => p.id === current.id) ? [current, ...suggested] : suggested;

  async function save() {
    setError(null);
    setMoved(null);
    try {
      const before = place.parentPlace?.id;
      const { data: result } = await move({
        variables: { placeId: place.id, parentPlaceId: choice || null },
        update(cache) {
          // This Place updates in the cache from the answer; its old and new Parent's Child Places, and
          // searches inside them, load again.
          for (const placeId of [before, choice].filter(Boolean))
            cache.evict({ fieldName: "place", args: { placeId } });
          cache.evict({ fieldName: "nearbyPlaces" });
          cache.gc();
        },
      });
      const parent = result?.setParentPlace.parentPlace;
      setMoved(parent ? `Moved into ${parent.name}.` : "Moved to the top level: not inside another Place.");
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <label className="flex items-center gap-1">
        Parent Place
        <select
          value={choice}
          onChange={(event) => setChoice(event.target.value)}
          className="rounded-md border border-line bg-card px-1"
        >
          <option value="">No Parent Place</option>
          {choices.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        disabled={loading}
        onClick={() => void save()}
        className="rounded-md border border-line bg-card px-2 py-0.5"
      >
        Move
      </button>
      {moved && <span role="status">{moved}</span>}
      {error && (
        <span role="alert" className="text-avoid">
          {error}
        </span>
      )}
    </div>
  );
}

/** Go back to the automatic Cover Photo (the API picks one of the Gallery's). */
function AutomaticCoverPhoto({ placeId, coverId }: { placeId: string; coverId: string }) {
  const [setCover, { loading }] = useMutation(SetCoverPhotoDocument);
  // The Cover the API picked when asked to choose automatically: the message holds while it's still the Cover.
  const [automatic, setAutomatic] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const done = automatic === coverId;

  async function reset() {
    setError(null);
    try {
      const { data } = await setCover({ variables: { placeId, photoId: null } });
      setAutomatic(data?.setCoverPhoto.coverPhoto?.id ?? null);
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  if (done) return <p className="text-sm">The Cover Photo is chosen automatically again.</p>;
  return (
    <>
      <button type="button" disabled={loading} onClick={() => void reset()} className="self-start text-sm underline">
        Use the automatic Cover Photo
      </button>
      {error && (
        <p role="alert" className="text-sm text-avoid">
          {error}
        </p>
      )}
    </>
  );
}

/** A Moderator's button under a Gallery Photo: make it the Place's Cover Photo (the Place updates in the cache). */
export function MakeCoverPhoto({ placeId, photoId, name }: { placeId: string; photoId: string; name: string }) {
  const { me } = useAuth();
  const [setCover, { loading }] = useMutation(SetCoverPhotoDocument);
  const [error, setError] = useState<string | null>(null);
  if (!me?.isModerator) return null;

  async function choose() {
    setError(null);
    try {
      await setCover({ variables: { placeId, photoId } });
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  return (
    <>
      <button
        type="button"
        disabled={loading}
        onClick={() => void choose()}
        className="mt-1 text-xs text-forest-800 underline"
      >
        Make {name} the Cover Photo
      </button>
      {error && (
        <span role="alert" className="block text-xs text-avoid">
          {error}
        </span>
      )}
    </>
  );
}
