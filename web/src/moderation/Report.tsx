import type { ApolloCache } from "@apollo/client";
import { useMutation } from "@apollo/client/react";
import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { ReportReason } from "@/gql/graphql";
import { REPORT_REASON_HINT, REPORT_REASON_TEXT } from "@/places/labels";

const ReportReviewDocument = graphql(`
  mutation ReportReview($reviewId: UUID!, $reason: ReportReason!) {
    reportReview(reviewId: $reviewId, reason: $reason)
  }
`);

const ReportPhotoDocument = graphql(`
  mutation ReportPhoto($photoId: UUID!, $reason: ReportReason!) {
    reportPhoto(photoId: $photoId, reason: $reason)
  }
`);

/** A Report may be the third, which hides the item: the Place's Reviews, Photos and ratings load again. */
const afterReport = {
  update(cache: ApolloCache) {
    for (const fieldName of ["placeReviews", "place", "nearbyPlaces"]) cache.evict({ fieldName });
    cache.gc();
  },
};

/** What the Report page shows about the item; passed along with the link (the API has no lookup by id). */
type Reported = { placeId: string; placeName: string; about: string };

/** Report (GLOSSARY.md) another visitor's public Review: opens the Report page. */
export function ReportReviewLink({ reviewId, ...reported }: { reviewId: string } & Reported) {
  return <ReportLink to={`/reviews/${reviewId}/report`} label="Report" reported={reported} />;
}

/** Report a public Photo; `name` says which one ("Photo 1"). The API refuses a Photo of your own. */
export function ReportPhotoLink({
  photoId,
  name,
  placeId,
  placeName,
}: {
  photoId: string;
  name: string;
  placeId: string;
  placeName: string;
}) {
  return (
    <ReportLink
      to={`/photos/${photoId}/report`}
      label={`Report ${name}`}
      reported={{ placeId, placeName, about: `${name} of ${placeName}` }}
    />
  );
}

function ReportLink({ to, label, reported }: { to: string; label: string; reported: Reported }) {
  return (
    <Link to={to} state={reported} className="mt-1 self-start text-xs text-muted underline">
      {label}
    </Link>
  );
}

/** The Report page for a Review (`/reviews/:reviewId/report`) or a Photo (`/photos/:photoId/report`). */
export function ReportPage({ kind }: { kind: "Review" | "Photo" }) {
  const { me, hasToken } = useAuth();
  if (!me && hasToken) return null; // `me` is loading
  if (!me)
    return (
      <Link to="/sign-in" className="underline">
        Sign in to report
      </Link>
    );
  return <ReportForm kind={kind} />;
}

function ReportForm({ kind }: { kind: "Review" | "Photo" }) {
  const { reviewId = "", photoId = "" } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  // Kept in this page's history entry, so coming back to it (the browser's Back) doesn't offer the form again.
  const state = (location.state ?? null) as (Partial<Reported> & { sent?: boolean }) | null;
  const reported = state?.placeId ? (state as Reported) : null;
  const sent = Boolean(state?.sent);
  const [reportReview, review] = useMutation(ReportReviewDocument, afterReport);
  const [reportPhoto, photo] = useMutation(ReportPhotoDocument, afterReport);
  const [reason, setReason] = useState<ReportReason | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!reason) return; // the browser asks for one (required)
    setError(null);
    try {
      if (kind === "Review") await reportReview({ variables: { reviewId, reason } });
      else await reportPhoto({ variables: { photoId, reason } });
      void navigate(location.pathname, { replace: true, state: { ...state, sent: true } });
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  const back = reported ? (
    <Link to={`/places/${reported.placeId}`} className="underline">
      Back to {reported.placeName}
    </Link>
  ) : (
    <Link to="/" className="underline">
      Back to the map
    </Link>
  );

  return (
    <section className="flex flex-col gap-5">
      <header className="flex flex-col gap-1">
        <p className="text-xs font-semibold tracking-wider text-forest-700 uppercase">Community safety</p>
        <h1 className="text-4xl font-medium tracking-tight md:text-5xl">Report a {kind}.</h1>
        <p className="text-muted">
          Tell us what breaks the rules. Disagreeing with a rating isn&apos;t a reason to report it.
        </p>
      </header>
      <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
        {sent ? (
          <div className="flex flex-col gap-3 self-start rounded-xl border border-line bg-card p-4">
            <p role="status" className="font-serif text-2xl">
              Report sent. Thanks for telling us.
            </p>
            <p className="text-sm text-muted">Your Report is private.</p>
            <p className="text-sm">{back}</p>
          </div>
        ) : (
          <form onSubmit={send} className="flex flex-col gap-3 rounded-xl border border-line bg-card p-4">
            <fieldset role="radiogroup" aria-labelledby="report-reason" className="flex flex-col gap-2">
              <legend id="report-reason" className="mb-1 font-medium">
                Why are you reporting it?
              </legend>
              {(Object.keys(REPORT_REASON_TEXT) as ReportReason[]).map((value) => (
                <label
                  key={value}
                  className="flex cursor-pointer items-start gap-3 rounded-lg border border-line px-3 py-2 has-checked:border-forest-700 has-checked:bg-forest-50"
                >
                  <input
                    type="radio"
                    name="reason"
                    value={value}
                    required
                    checked={reason === value}
                    onChange={() => setReason(value)}
                    className="mt-1 accent-forest-900"
                  />
                  <span className="flex flex-col">
                    <span>{REPORT_REASON_TEXT[value]}</span>
                    <span className="text-xs text-muted">{REPORT_REASON_HINT[value]}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            {error && (
              <p role="alert" className="rounded-md bg-avoid-50 px-3 py-2 text-avoid">
                {error}
              </p>
            )}
            <div className="flex items-center justify-between gap-3">
              <p className="text-xs text-muted">Your Report is private.</p>
              <button
                type="submit"
                disabled={review.loading || photo.loading}
                className="rounded-md bg-forest-900 px-4 py-2 text-sm font-medium text-white hover:bg-forest-800 disabled:opacity-60"
              >
                Send Report
              </button>
            </div>
          </form>
        )}
        <aside className="flex flex-col gap-4 self-start">
          <section aria-label="Being reported" className="rounded-xl border border-line bg-card p-4">
            <p className="text-xs font-semibold tracking-wider text-muted uppercase">Being reported</p>
            {reported ? (
              <>
                <p className="font-serif text-2xl">{reported.placeName}</p>
                <p className="text-sm text-muted">{reported.about}</p>
              </>
            ) : (
              <p className="text-sm text-muted">A {kind} on SafeTrail.</p>
            )}
          </section>
          <section className="rounded-xl bg-forest-50 p-4 text-sm">
            <h2 className="text-lg">What happens next?</h2>
            <p className="text-muted">Reports from three different visitors hide it until a Moderator decides.</p>
          </section>
        </aside>
      </div>
    </section>
  );
}
