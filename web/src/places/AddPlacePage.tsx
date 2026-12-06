import { useMutation, useQuery } from "@apollo/client/react";
import { lazy, Suspense, useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate, useNavigationType, useSearchParams } from "react-router";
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
  // The Main navigation's Add a Place link (state `newPlace`) starts a new Place, also from this page; moving
  // between the steps (Confirm pin, Change pin, the browser's Back and Forward) keeps the one you're adding.
  const location = useLocation();
  const navigationType = useNavigationType();
  const [form, setForm] = useState(location.key);
  const newPlace = navigationType !== "POP" && (location.state as { newPlace?: boolean } | null)?.newPlace;
  if (newPlace && form !== location.key) setForm(location.key);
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
  return <AddPlaceForm key={form} />;
}

function AddPlaceForm() {
  const navigate = useNavigate();
  const [createPlace, { loading }] = useMutation(CreatePlaceDocument);
  // The step is in the URL (?step=name), so the browser's Back and Forward move between the steps; what
  // you entered stays in this page's state. Step 2 needs a pin: opened without one, it's step 1.
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const [pin, setPin] = useState<LatLng | null>(null);
  // Step 2 is for the pin you confirmed: opened without one (a reload, Back from another page), or with a
  // pin moved since, it's step 1, and the URL says so too.
  const [confirmed, setConfirmed] = useState<LatLng | null>(null);
  const wantsName = params.get("step") === "name";
  const step = wantsName && pin !== null && pin === confirmed ? "name" : "pin";
  useEffect(() => {
    if (wantsName && step === "pin") setParams({}, { replace: true });
  }, [wantsName, step, setParams]);
  // Where the map opens: fixed while you drop the pin (clicking doesn't move it); back on the pin after "Change pin".
  const [mapStart, setMapStart] = useState<LatLng>(NAIROBI);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<PlaceKind | "">("");
  // An error belongs to the step it happened on: moving to the other one (any way) leaves it behind.
  const [failure, setFailure] = useState<{ step: "pin" | "name"; text: string } | null>(null);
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
    if (!pin || !kind) return; // step 2 has a pin; the browser asks for a Place Kind (required)
    setFailure(null);
    try {
      const { data } = await createPlace({
        variables: { data: { name, lat: pin.lat, lng: pin.lng, kind, parentPlaceId: chosenParent } },
        // Cached searches, your Places and the Parent Place's Child Places don't know the new Place: they load again.
        update(cache) {
          cache.evict({ fieldName: "nearbyPlaces" });
          cache.evict({ fieldName: "myPlaces" }); // Your activity's Places
          if (chosenParent) cache.evict({ fieldName: "place", args: { placeId: chosenParent } });
          cache.gc();
        },
      });
      if (data) void navigate(`/places/${data.createPlace.id}`);
    } catch (refused) {
      setFailure({ step: "name", text: errorMessage(refused) });
    }
  }

  function changePin() {
    // Back to the entry step 2 was opened from, if it was (so Forward returns to it); otherwise to step 1.
    if ((location.state as { fromPin?: boolean } | null)?.fromPin) void navigate(-1);
    else setParams({}, { replace: true });
  }

  const pickPin = useCallback((picked: LatLng) => {
    setFailure(null); // it asked for a pin: here it is
    setPin(picked);
  }, []);

  function confirmPin() {
    if (!pin) {
      setFailure({ step: "pin", text: "Click the map to drop a pin where the Place is" });
      return;
    }
    setFailure(null);
    setConfirmed(pin);
    setMapStart(pin); // however you come back to step 1 (Change pin, the browser's Back), the map opens on the pin
    setParams({ step: "name" }, { state: { fromPin: true } });
  }

  // Leaving a step (any way: Change pin, Back, Forward) drops its error, so returning to it starts clean.
  const [shownStep, setShownStep] = useState(step);
  if (shownStep !== step) {
    setShownStep(step);
    setFailure(null);
  }
  const error = failure?.step === step ? failure.text : null;
  const errorAlert = error && (
    <p role="alert" className="rounded-md bg-avoid-50 px-3 py-2 text-avoid">
      {error}
    </p>
  );

  if (step === "pin")
    return (
      <section className="flex flex-col gap-5">
        <StepHeader
          step={1}
          title="Drop a pin."
          text="Click the map at the entrance, or the spot visitors should look for."
        />
        <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
          <Suspense
            fallback={
              <p className="flex h-[60vh] items-center justify-center rounded-xl border border-line bg-card">
                Loading the map…
              </p>
            }
          >
            <PlaceMap
              center={mapStart}
              pins={NO_PINS}
              onSelect={ignore}
              onMove={ignore}
              onPick={pickPin}
              picked={pin}
            />
          </Suspense>
          <aside className="flex flex-col gap-3 self-start rounded-xl border border-line bg-card p-4">
            <h2 className="text-2xl">Confirm the pin</h2>
            <p className="text-sm">{pin ? <PinAt pin={pin} /> : "No pin yet."}</p>
            <p className="text-sm text-muted">
              Next, SafeTrail checks for Places already here and a possible Parent Place.
            </p>
            {errorAlert}
            <button
              type="button"
              onClick={confirmPin}
              className="self-start rounded-md bg-forest-900 px-4 py-2 text-sm font-medium text-white hover:bg-forest-800"
            >
              Confirm pin
            </button>
          </aside>
        </div>
      </section>
    );

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <StepHeader step={2} title="Name the Place." text="Use the name visitors will see on signs or maps." />
      <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
        <section className="flex flex-col gap-3 rounded-xl border border-line bg-card p-4">
          <h2 className="text-2xl">About the Place</h2>
          <label className="flex flex-col gap-1 text-sm font-medium">
            Name
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="rounded-md border border-line bg-paper px-3 py-2 font-normal"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm font-medium">
            Place Kind
            <select
              required
              value={kind}
              onChange={(e) => setKind(e.target.value as PlaceKind)}
              className="rounded-md border border-line bg-paper px-3 py-2 font-normal"
            >
              <option value="">Choose…</option>
              {(Object.keys(PLACE_KIND_TEXT) as PlaceKind[]).map((k) => (
                <option key={k} value={k}>
                  {PLACE_KIND_TEXT[k]}
                </option>
              ))}
            </select>
          </label>
          {pin && (
            <p className="flex items-center justify-between rounded-md bg-forest-50 px-3 py-2 text-sm">
              <PinAt pin={pin} />
              <button type="button" onClick={changePin} className="text-forest-800 underline">
                Change pin
              </button>
            </p>
          )}
          {errorAlert}
          <button
            type="submit"
            disabled={loading || suggestions.loading}
            className="self-end rounded-md bg-forest-900 px-4 py-2 text-sm font-medium text-white hover:bg-forest-800 disabled:opacity-60"
          >
            Add Place
          </button>
        </section>
        <aside className="flex flex-col gap-4 self-start">
          {possibleDuplicates.length > 0 && (
            <section className="rounded-xl border border-caution bg-caution-50 p-4 text-sm">
              <h2 id="possible-duplicates" className="text-lg">
                This may already be on SafeTrail
              </h2>
              <ul aria-labelledby="possible-duplicates" className="mt-2 flex flex-col gap-1">
                {possibleDuplicates.map((place) => (
                  <li key={place.id}>
                    <Link to={`/places/${place.id}`} className="underline">
                      {place.name} ({SAFETY_LABEL_TEXT[place.safetyLabel]})
                    </Link>
                  </li>
                ))}
              </ul>
              <p className="mt-2">If yours is a different Place, add it anyway.</p>
            </section>
          )}
          {suggestions.error && (
            <p role="alert" className="rounded-md bg-avoid-50 px-3 py-2 text-avoid">
              Couldn't find the Parent Places for this pin. {errorMessage(suggestions.error)}
            </p>
          )}
          {suggested.length > 0 && (
            <fieldset className="flex flex-col gap-2 rounded-xl border border-line bg-card p-4 text-sm">
              <legend className="float-left w-full font-serif text-lg">Parent Place</legend>
              <p className="clear-left text-muted">Is this Place inside a larger one?</p>
              <label className="flex items-center gap-2">
                <input
                  type="radio"
                  name="parent"
                  checked={chosenParent === null}
                  onChange={() => setParentPlaceId(null)}
                />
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
        </aside>
      </div>
    </form>
  );
}

function StepHeader({ step, title, text }: { step: 1 | 2; title: string; text: string }) {
  return (
    <header className="flex flex-col gap-1">
      <p className="text-xs font-semibold tracking-wider text-forest-700 uppercase">Add a Place · Step {step} of 2</p>
      <h1 className="text-4xl font-medium tracking-tight md:text-5xl">{title}</h1>
      <p className="text-muted">{text}</p>
    </header>
  );
}

function PinAt({ pin }: { pin: LatLng }) {
  return (
    <span>
      Pin at {pin.lat.toFixed(5)}, {pin.lng.toFixed(5)}
    </span>
  );
}
