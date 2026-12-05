import { useQuery } from "@apollo/client/react";
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { Aspect, PlaceKind } from "@/gql/graphql";
import { ASPECT_TEXT, PLACE_KIND_TEXT, SAFETY_LABEL_TEXT } from "./labels";
import { isPlaceId } from "./ids";
import type { View } from "./PlaceMap";

// MapLibre is most of the app's code: loaded only when the map is shown.
const PlaceMap = lazy(() => import("./PlaceMap").then((module) => ({ default: module.PlaceMap })));

const NearbyPlacesDocument = graphql(`
  query NearbyPlaces(
    $lat: Float!
    $lng: Float!
    $radiusKm: Float!
    $kinds: [PlaceKind!]
    $aspectMinimums: [AspectMinimumInput!]
    $insidePlaceId: UUID
  ) {
    nearbyPlaces(
      lat: $lat
      lng: $lng
      radiusKm: $radiusKm
      kinds: $kinds
      aspectMinimums: $aspectMinimums
      insidePlaceId: $insidePlaceId
      limit: 50
    ) {
      id
      name
      kind
      lat
      lng
      safetyLabel
      distanceKm
    }
  }
`);

const InsidePlaceDocument = graphql(`
  query InsidePlace($placeId: ID!) {
    place(placeId: $placeId) {
      id
      name
      lat
      lng
    }
  }
`);

// Nairobi city centre: where the map opens when the browser can't or won't give a location.
const NAIROBI = { lat: -1.2864, lng: 36.8172 };
// One empty list for "nothing yet", so the map's pins don't see a new array every render.
const NO_PLACES: never[] = [];
// Before the map reports its first view.
const START_RADIUS_KM = 10;

export function MapPage() {
  const [params] = useSearchParams();
  // Inside a Place, if the link names one properly; a malformed id is ignored (search everywhere).
  const insideParam = params.get("inside");
  const inside = isPlaceId(insideParam) ? insideParam : null;
  const [center, setCenter] = useState(NAIROBI);
  // Set once the user has moved the map: a location that arrives after that doesn't pull it back.
  const moved = useRef(false);
  useEffect(() => {
    if (inside) return; // the Place decides where the map goes
    // Start where the user is, if the browser shares it; otherwise stay over Nairobi.
    navigator.geolocation?.getCurrentPosition((position) => {
      if (!moved.current) setCenter({ lat: position.coords.latitude, lng: position.coords.longitude });
    });
  }, [inside]);
  // Searching inside a Place: the map starts on it, so what's found is in view.
  const insidePlace = useQuery(InsidePlaceDocument, { variables: { placeId: inside ?? "" }, skip: !inside });
  const insideFound = insidePlace.data?.place;
  const start = insideFound ? { lat: insideFound.lat, lng: insideFound.lng } : center;
  // What the user has moved the map to; until then, the start.
  const [view, setView] = useState<View | null>(null);
  const searchAt = view ?? { ...start, radiusKm: START_RADIUS_KM };
  const [kinds, setKinds] = useState<PlaceKind[]>([]);

  // Minimum average per Aspect (1-5); an Aspect left at "Any" isn't filtered. Unrated ones never match.
  const [minimums, setMinimums] = useState<Partial<Record<Aspect, number>>>({});
  const aspectMinimums = (Object.entries(minimums) as [Aspect, number][]).map(([aspect, min]) => ({ aspect, min }));
  const { data, previousData, error } = useQuery(NearbyPlacesDocument, {
    variables: {
      ...searchAt,
      kinds: kinds.length ? kinds : null,
      aspectMinimums: aspectMinimums.length ? aspectMinimums : null,
      // Inside a Place, at any depth; if nothing inside is in view, the API searches the whole Place.
      insidePlaceId: inside,
    },
  });
  const setMinimum = (aspect: Aspect, value: string) =>
    setMinimums((current) => {
      const next = { ...current };
      if (value) next[aspect] = Number(value);
      else delete next[aspect];
      return next;
    });
  const toggleKind = (kind: PlaceKind) =>
    setKinds((current) => (current.includes(kind) ? current.filter((k) => k !== kind) : [...current, kind]));
  // While a new search loads, keep showing the last results: no flicker as the map moves.
  const places = (data ?? previousData)?.nearbyPlaces ?? NO_PLACES;
  const onMove = useCallback((next: View) => {
    if (next.byUser) moved.current = true;
    setView(next);
  }, []);
  const navigate = useNavigate();
  const openPlace = useCallback((id: string) => void navigate(`/places/${id}`), [navigate]);

  return (
    <section className="flex flex-col gap-3">
      <Link to="/places/new" className="self-end rounded bg-slate-900 px-3 py-1 text-sm text-white">
        Add a Place
      </Link>
      {inside && (
        <p className="text-sm">
          Searching inside {insideFound?.name ?? "a Place"}.{" "}
          <Link to="/" className="underline">
            Search everywhere
          </Link>
        </p>
      )}
      <fieldset className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <legend className="font-medium">Place Kind</legend>
        {(Object.keys(PLACE_KIND_TEXT) as PlaceKind[]).map((kind) => (
          <label key={kind} className="flex items-center gap-1">
            <input type="checkbox" checked={kinds.includes(kind)} onChange={() => toggleKind(kind)} />
            {PLACE_KIND_TEXT[kind]}
          </label>
        ))}
      </fieldset>
      <fieldset className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        <legend className="font-medium">Rated at least</legend>
        {(Object.keys(ASPECT_TEXT) as Aspect[]).map((aspect) => (
          <label key={aspect} className="flex items-center gap-1">
            <span>{ASPECT_TEXT[aspect]} at least</span>
            <select
              value={minimums[aspect] ?? ""}
              onChange={(e) => setMinimum(aspect, e.target.value)}
              className="rounded border px-1"
            >
              <option value="">Any</option>
              {[2, 3, 4, 5].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        ))}
      </fieldset>
      <Suspense fallback={<p className="flex h-[60vh] items-center justify-center rounded border">Loading the map…</p>}>
        <PlaceMap center={start} pins={places} onSelect={openPlace} onMove={onMove} />
      </Suspense>
      {error && (
        <p role="alert" className="rounded bg-red-50 px-3 py-2 text-red-800">
          {errorMessage(error)}
        </p>
      )}
      {data?.nearbyPlaces.length === 0 && (
        <p className="text-sm text-slate-600">No Places here yet. Move the map or change the filters.</p>
      )}
      <ul aria-label="Places nearby" className="flex flex-col gap-2">
        {places.map((place) => (
          <li key={place.id}>
            <Link to={`/places/${place.id}`} className="flex justify-between rounded border px-3 py-2">
              <span>{place.name}</span>
              <span>{SAFETY_LABEL_TEXT[place.safetyLabel]}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
