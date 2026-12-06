import type { ApolloCache } from "@apollo/client";
import { useMutation } from "@apollo/client/react";
import { useState } from "react";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { ReportReason } from "@/gql/graphql";
import { REPORT_REASON_TEXT } from "@/places/labels";

const ReportReviewDocument = graphql(`
  mutation ReportReview($reviewId: UUID!, $reason: ReportReason!) {
    reportReview(reviewId: $reviewId, reason: $reason)
  }
`);

/** A Report may be the third, which hides the item: the Place's Reviews, Photos and ratings load again. */
const afterReport = {
  update(cache: ApolloCache) {
    for (const fieldName of ["placeReviews", "place", "nearbyPlaces"]) cache.evict({ fieldName });
    cache.gc();
  },
};

const ReportPhotoDocument = graphql(`
  mutation ReportPhoto($photoId: UUID!, $reason: ReportReason!) {
    reportPhoto(photoId: $photoId, reason: $reason)
  }
`);

/** Report (GLOSSARY.md) another visitor's public Review. */
export function ReportReview({ reviewId }: { reviewId: string }) {
  const [report, { loading }] = useMutation(ReportReviewDocument, afterReport);
  return (
    <ReportControl
      label="Report"
      loading={loading}
      send={async (reason) => void (await report({ variables: { reviewId, reason } }))}
    />
  );
}

/** Report a public Photo; `name` says which one ("Photo 1"). The API refuses a Photo of your own. */
export function ReportPhoto({ photoId, name }: { photoId: string; name: string }) {
  const [report, { loading }] = useMutation(ReportPhotoDocument, afterReport);
  return (
    <ReportControl
      label={`Report ${name}`}
      loading={loading}
      send={async (reason) => void (await report({ variables: { photoId, reason } }))}
    />
  );
}

/** A button that opens a reason and a Send Report button, then thanks the visitor. */
function ReportControl({
  label,
  loading,
  send: sendReport,
}: {
  label: string;
  loading: boolean;
  send: (reason: ReportReason) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<ReportReason>("SPAM");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send() {
    setError(null);
    try {
      await sendReport(reason);
      setSent(true);
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  if (sent) return <p className="mt-1 text-xs text-muted">Reported. Thanks for telling us.</p>;
  if (!open)
    return (
      <button type="button" onClick={() => setOpen(true)} className="mt-1 text-xs text-muted underline">
        {label}
      </button>
    );
  return (
    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
      <label className="flex items-center gap-1">
        Why are you reporting it?
        <select
          value={reason}
          onChange={(event) => setReason(event.target.value as ReportReason)}
          className="rounded-md border border-line bg-card px-1"
        >
          {(Object.keys(REPORT_REASON_TEXT) as ReportReason[]).map((value) => (
            <option key={value} value={value}>
              {REPORT_REASON_TEXT[value]}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        disabled={loading}
        onClick={() => void send()}
        className="rounded-md border border-line bg-card px-2 py-0.5"
      >
        Send Report
      </button>
      {error && (
        <span role="alert" className="text-avoid">
          {error}
        </span>
      )}
    </div>
  );
}
