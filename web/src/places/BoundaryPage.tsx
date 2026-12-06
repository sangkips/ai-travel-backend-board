import { useMutation, useQuery } from "@apollo/client/react";
import { lazy, Suspense, useState } from "react";
import { Link, useParams } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { LatLng } from "./geo";
import { isPlaceId } from "./ids";

const PlaceMap = lazy(() => import("./PlaceMap").then((module) => ({ default: module.PlaceMap })));

const PlaceBoundaryDocument = graphql(`
  query PlaceBoundary($placeId: ID!) {
    place(placeId: $placeId) {
      id
      name
      lat
      lng
      boundary {
        lat
        lng
      }
    }
  }
`);

const SetBoundaryDocument = graphql(`
  mutation SetBoundary($placeId: UUID!, $points: [PointInput!]) {
    setBoundary(placeId: $placeId, points: $points) {
      id
      boundary {
        lat
        lng
      }
    }
  }
`);

const NO_PINS: never[] = [];
const ignore = () => {};

/** Draw a large Place's Boundary (GLOSSARY.md): each click on the map adds a corner. Moderators only. */
export function BoundaryPage() {
  const { me, hasToken } = useAuth();
  if (!me && hasToken) return null; // `me` is loading
  if (!me) return <Link to="/sign-in">Sign in to draw Boundaries</Link>;
  if (!me.isModerator) return <p>Only Moderators can draw Boundaries.</p>;
  return <LoadBoundary />;
}

function LoadBoundary() {
  const { placeId = "" } = useParams();
  const wellFormed = isPlaceId(placeId); // a malformed link is a Place we couldn't find: don't ask the API
  const { data, error } = useQuery(PlaceBoundaryDocument, { variables: { placeId }, skip: !wellFormed });
  if (!wellFormed) return <NotFound />;
  if (error)
    return (
      <p role="alert" className="rounded bg-avoid-50 px-3 py-2 text-avoid">
        {errorMessage(error)}
      </p>
    );
  if (!data) return null; // loading
  if (!data.place) return <NotFound />;
  return <BoundaryEditor place={data.place} />;
}

/** Starts from the Place's current Boundary, if it has one. */
function BoundaryEditor({
  place,
}: {
  place: { id: string; name: string; lat: number; lng: number; boundary?: LatLng[] | null };
}) {
  const placeId = place.id;
  const [setBoundary, { loading }] = useMutation(SetBoundaryDocument, {
    update(cache) {
      // Which Places a Boundary covers changed: the suggested Parent Places load again.
      cache.evict({ fieldName: "suggestedParentPlaces" });
      cache.gc();
    },
  });
  const [corners, setCorners] = useState<LatLng[]>(() => (place.boundary ?? []).map(({ lat, lng }) => ({ lat, lng })));
  const [done, setDone] = useState<"Boundary saved." | "Boundary removed." | null>(null);
  const [stored, setStored] = useState(Boolean(place.boundary)); // the Place has a Boundary saved
  const [saveError, setSaveError] = useState<string | null>(null);

  const change = (next: LatLng[]) => {
    setDone(null);
    setCorners(next);
  };
  const addCorner = (corner: LatLng) => {
    setDone(null);
    setCorners((current) => [...current, corner]);
  };

  /** Save the corners as the Boundary, or with null remove it. */
  async function save(points: LatLng[] | null) {
    setSaveError(null);
    try {
      await setBoundary({ variables: { placeId, points: points?.map(({ lat, lng }) => ({ lat, lng })) ?? null } });
      setStored(points !== null);
      if (points === null) setCorners([]);
      setDone(points === null ? "Boundary removed." : "Boundary saved.");
    } catch (failure) {
      setSaveError(errorMessage(failure));
    }
  }

  return (
    <section className="flex flex-col gap-3">
      <h1 className="text-xl font-semibold">Boundary of {place.name}</h1>
      <p className="text-sm text-muted">Click the map at each corner of the Place, in order around it (at least 3).</p>
      <Suspense
        fallback={
          <p className="flex h-[50vh] items-center justify-center rounded-md border border-line bg-card">
            Loading the map…
          </p>
        }
      >
        <PlaceMap
          center={{ lat: place.lat, lng: place.lng }}
          pins={NO_PINS}
          onSelect={ignore}
          onMove={ignore}
          onPick={addCorner}
          corners={corners}
        />
      </Suspense>
      <ol aria-label="Corners" className="list-decimal pl-6 text-sm">
        {corners.map((corner, i) => (
          <li key={i}>
            {corner.lat.toFixed(5)}, {corner.lng.toFixed(5)}
          </li>
        ))}
      </ol>
      <div className="flex gap-2">
        <button
          type="button"
          disabled={corners.length === 0}
          onClick={() => change(corners.slice(0, -1))}
          className="rounded-md border border-line bg-card px-3 py-1"
        >
          Undo last corner
        </button>
        <button
          type="button"
          disabled={corners.length === 0}
          onClick={() => change([])}
          className="rounded-md border border-line bg-card px-3 py-1"
        >
          Clear
        </button>
        <button
          type="button"
          disabled={loading || corners.length < 3}
          onClick={() => void save(corners)}
          className="rounded bg-forest-900 px-3 py-1 text-white"
        >
          Save Boundary
        </button>
        {stored && (
          <button
            type="button"
            disabled={loading}
            onClick={() => void save(null)}
            className="rounded-md border border-avoid bg-card px-3 py-1 text-avoid"
          >
            Remove Boundary
          </button>
        )}
      </div>
      {done && <p role="status">{done}</p>}
      {saveError && (
        <p role="alert" className="rounded bg-avoid-50 px-3 py-2 text-avoid">
          {saveError}
        </p>
      )}
    </section>
  );
}

function NotFound() {
  return <p className="text-muted">We couldn&apos;t find this Place.</p>;
}
