import { useQuery } from "@apollo/client/react";
import { Link, useSearchParams } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import { PLACE_KIND_TEXT } from "@/places/labels";
import { SafetyBadge } from "@/places/SafetyBadge";
import { MyReviews } from "./MyReviewsPage";
import { Notifications } from "./NotificationsPage";

const MyPlacesDocument = graphql(`
  query MyPlaces {
    myPlaces(limit: 50) {
      id
      name
      kind
      safetyLabel
    }
  }
`);

const TABS = [
  { tab: "all", label: "All" },
  { tab: "reviews", label: "Reviews" },
  { tab: "places", label: "Places" },
  { tab: "notifications", label: "Notifications" },
] as const;
type Tab = (typeof TABS)[number]["tab"];

/** Your activity (`/activity?tab=`): your notifications, Reviews and the Places you discovered. */
export function ActivityPage() {
  const { me, hasToken } = useAuth();
  // A stored token whose `me` is loading or couldn't be checked (the header says why): not signed out.
  if (!me && hasToken) return null;
  if (!me) {
    return (
      <p className="mx-auto max-w-sm">
        <Link to="/sign-in" className="underline">
          Sign in to see your activity
        </Link>
      </p>
    );
  }
  return <Activity />;
}

function Activity() {
  const [params] = useSearchParams();
  const asked = params.get("tab");
  const tab: Tab = TABS.some((t) => t.tab === asked) ? (asked as Tab) : "all";
  const shows = (which: Tab) => tab === "all" || tab === which;
  return (
    <section className="flex flex-col gap-5">
      <header className="flex flex-col gap-1">
        <p className="text-xs font-semibold tracking-wider text-forest-700 uppercase">Your contributions</p>
        <h1 className="text-4xl font-medium tracking-tight md:text-5xl">Your activity</h1>
        <p className="text-muted">What&apos;s public, what&apos;s still being checked, and what happened since.</p>
      </header>
      <nav aria-label="Activity" className="flex flex-wrap gap-2 text-sm">
        {TABS.map(({ tab: which, label }) => (
          <Link
            key={which}
            to={which === "all" ? "/activity" : `/activity?tab=${which}`}
            aria-current={tab === which ? "page" : undefined}
            className="rounded-full border border-line bg-card px-3 py-1 aria-[current=page]:border-forest-900 aria-[current=page]:bg-forest-900 aria-[current=page]:text-white"
          >
            {label}
          </Link>
        ))}
      </nav>
      {/* Every list stays mounted, the others hidden, so switching tabs doesn't lose an upload in progress. */}
      <div hidden={!shows("notifications")}>
        <Notifications />
      </div>
      <div hidden={!shows("reviews")}>
        <MyReviews />
      </div>
      <div hidden={!shows("places")}>
        <MyPlaces />
      </div>
      <p className="rounded-xl bg-forest-50 p-4 text-sm text-muted">
        Only Approved Reviews and Photos are public. If one is Rejected, you&apos;ll see why here.
      </p>
    </section>
  );
}

/** The Places you discovered (added); Places aren't moderated, so each is shown with its Safety Label. */
function MyPlaces() {
  const { data, error } = useQuery(MyPlacesDocument, { fetchPolicy: "cache-and-network" });
  const places = data?.myPlaces ?? [];
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-2xl">Places</h2>
      {error && (
        <p role="alert" className="rounded-md bg-avoid-50 px-3 py-2 text-avoid">
          {errorMessage(error)}
        </p>
      )}
      {data && places.length === 0 && <p className="text-sm text-muted">You haven&apos;t added a Place yet.</p>}
      <ul aria-label="My Places" className="grid gap-2 sm:grid-cols-2">
        {places.map((place) => (
          <li key={place.id}>
            <Link
              to={`/places/${place.id}`}
              className="flex items-center justify-between gap-2 rounded-lg border border-line bg-card px-3 py-2 hover:border-forest-700"
            >
              <span className="flex flex-col">
                <span className="font-medium">{place.name}</span>
                <span className="text-xs text-muted">{PLACE_KIND_TEXT[place.kind]}</span>
              </span>
              <SafetyBadge label={place.safetyLabel} />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
