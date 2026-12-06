import { useMutation, useQuery } from "@apollo/client/react";
import { lazy, Suspense, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { PlaceKind } from "@/gql/graphql";
import { useDebounced } from "@/useDebounced";
import type { LatLng } from "./geo";
import { PLACE_KIND_TEXT, SAFETY_LABEL_TEXT } from "./labels";

const PlaceMap = lazy(() => import("./PlaceMap").then((module) => ({ default: module.PlaceMap })));

const CreatePlaceDocument = graphql(`
  mutation CreatePlace($data: CreatePlaceInput!) {
    createPlace(data: $data) {
      id
    }
  }
`);

const SuggestedParentPlacesDocument = graphql(`
  query SuggestedParentPlaces($lat: Float!, $lng: Float!) {
    suggestedParentPlaces(lat: $lat, lng: $lng) {
      id
      name
    }
  }
`);

const PossibleDuplicatesDocument = graphql(`
  query PossibleDuplicates($name: String!, $lat: Float!, $lng: Float!, $parentPlaceId: UUID) {
    possibleDuplicates(name: $name, lat: $lat, lng: $lng, parentPlaceId: $parentPlaceId) {
      id
      name
      safetyLabel
    }
  }
`);

// Nairobi city centre, as on the map page.
const NAIROBI = { lat: -1.2864, lng: 36.8172 };
const NO_PINS: never[] = [];
const ignore = () => {};

/** Add a Place: drop a pin, check Possible Duplicates and suggested Parent Places, then add it. */
export function AddPlacePage() {
  const { me, hasToken } = useAuth();
  // A stored token whose `me` is loading or couldn't be checked (the header says why): not signed out.
  if (!me && hasToken) return null;
  if (!me) {
    return (
      <p className="mx-auto max-w-sm">
        <Link to="/sign-in" className="underline">
          Sign in to add a Place
        </Link>
      </p>
    );
  }
  return <AddPlaceForm />;
}

function AddPlaceForm() {
  const navigate = useNavigate();
  const [createPlace, { loading }] = useMutation(CreatePlaceDocument);
  const [pin, setPin] = useState<LatLng | null>(null);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<PlaceKind | "">("");
  const [error, setError] = useState<string | null>(null);
  // The Places whose Boundary covers the pin, innermost first: offered, never chosen for the user.
  const suggestions = useQuery(SuggestedParentPlacesDocument, {
    variables: { lat: pin?.lat ?? 0, lng: pin?.lng ?? 0 },
    skip: !pin,
  });
  const [parentPlaceId, setParentPlaceId] = useState<string | null>(null);
  const suggested = suggestions.data?.suggestedParentPlaces ?? [];
  // A choice the moved pin is no longer inside doesn't count. While a moved pin's suggestions load, the
  // choice is unknown, so adding waits for them (the Add Place button is disabled).
  const chosenParent = suggested.some((p) => p.id === parentPlaceId) ? parentPlaceId : null;
  // Existing Places this may be (GLOSSARY.md: Possible Duplicate), asked once typing pauses. Only a suggestion.
  const typedName = useDebounced(name.trim(), 300);
  const duplicates = useQuery(PossibleDuplicatesDocument, {
    variables: { name: typedName, lat: pin?.lat ?? 0, lng: pin?.lng ?? 0, parentPlaceId: chosenParent },
    skip: !pin || !typedName,
  });
  const possibleDuplicates = duplicates.data?.possibleDuplicates ?? [];

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!pin) {
      setError("Click the map to drop a pin where the Place is");
      return;
    }
    if (!kind) return; // the browser asks for it (required)
    setError(null);
    try {
      const { data } = await createPlace({
        variables: { data: { name, lat: pin.lat, lng: pin.lng, kind, parentPlaceId: chosenParent } },
        // Cached searches and the Parent Place's Child Places don't know the new Place: they load again.
        update(cache) {
          cache.evict({ fieldName: "nearbyPlaces" });
          if (chosenParent) cache.evict({ fieldName: "place", args: { placeId: chosenParent } });
          cache.gc();
        },
      });
      if (data) void navigate(`/places/${data.createPlace.id}`);
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  return (
    <form onSubmit={submit} className="mx-auto flex max-w-2xl flex-col gap-3">
      <h1 className="text-xl font-semibold">Add a Place</h1>
      <p className="text-sm text-muted">Click the map where the Place is.</p>
      <Suspense
        fallback={
          <p className="flex h-[50vh] items-center justify-center rounded-md border border-line bg-card">
            Loading the map…
          </p>
        }
      >
        <PlaceMap center={NAIROBI} pins={NO_PINS} onSelect={ignore} onMove={ignore} onPick={setPin} picked={pin} />
      </Suspense>
      {error && (
        <p role="alert" className="rounded bg-avoid-50 px-3 py-2 text-avoid">
          {error}
        </p>
      )}
      <label className="flex flex-col gap-1">
        Name
        <input
          required
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="rounded-md border border-line bg-card px-2 py-1"
        />
      </label>
      <label className="flex flex-col gap-1">
        Place Kind
        <select
          required
          value={kind}
          onChange={(e) => setKind(e.target.value as PlaceKind)}
          className="rounded-md border border-line bg-card px-2 py-1"
        >
          <option value="">Choose…</option>
          {(Object.keys(PLACE_KIND_TEXT) as PlaceKind[]).map((k) => (
            <option key={k} value={k}>
              {PLACE_KIND_TEXT[k]}
            </option>
          ))}
        </select>
      </label>
      {possibleDuplicates.length > 0 && (
        <section className="rounded-md border border-caution bg-caution-50 px-3 py-2 text-sm">
          <h2 id="possible-duplicates" className="font-medium">
            This may already be on SafeTrail
          </h2>
          <ul aria-labelledby="possible-duplicates" className="mt-1 flex flex-col gap-1">
            {possibleDuplicates.map((place) => (
              <li key={place.id}>
                <Link to={`/places/${place.id}`} className="underline">
                  {place.name} ({SAFETY_LABEL_TEXT[place.safetyLabel]})
                </Link>
              </li>
            ))}
          </ul>
          <p className="mt-1">If yours is a different Place, add it anyway.</p>
        </section>
      )}
      {suggestions.error && (
        <p role="alert" className="rounded bg-avoid-50 px-3 py-2 text-avoid">
          Couldn't find the Parent Places for this pin. {errorMessage(suggestions.error)}
        </p>
      )}
      {suggested.length > 0 && (
        <fieldset className="flex flex-col gap-1">
          <legend className="font-medium">Parent Place</legend>
          <label className="flex items-center gap-2">
            <input type="radio" name="parent" checked={chosenParent === null} onChange={() => setParentPlaceId(null)} />
            Not inside another Place
          </label>
          {suggested.map((parent) => (
            <label key={parent.id} className="flex items-center gap-2">
              <input
                type="radio"
                name="parent"
                checked={chosenParent === parent.id}
                onChange={() => setParentPlaceId(parent.id)}
              />
              Inside {parent.name}
            </label>
          ))}
        </fieldset>
      )}
      <button
        type="submit"
        disabled={loading || suggestions.loading}
        className="self-start rounded bg-forest-900 px-3 py-2 text-white"
      >
        Add Place
      </button>
    </form>
  );
}
