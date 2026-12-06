import type { ModerationStatus } from "@/gql/graphql";

/** Only your own Reviews come back unpublished: say where they stand (GLOSSARY.md: Moderation Status). */
export function ModerationNote({ status, reason }: { status: ModerationStatus; reason?: string | null }) {
  if (status === "APPROVED") return null;
  const text =
    status === "REJECTED"
      ? `Rejected: ${reason ?? "it broke the rules"}`
      : status === "NEEDS_REVIEW"
        ? "Waiting for a Moderator: only you can see it"
        : "Pending: only you can see it";
  return <p className="mt-1 text-xs font-medium text-caution-ink">{text}</p>;
}

/** "1 Nov 2026" for an ISO date ("2026-11-01"), as the visitor's own day (no time zone shift). */
export function formatDay(isoDate: string): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Date(year!, month! - 1, day!).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}
