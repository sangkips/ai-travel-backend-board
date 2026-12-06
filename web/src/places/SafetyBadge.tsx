import type { SafetyLabel } from "@/gql/graphql";
import { SAFETY_LABEL_TEXT } from "./labels";

const BADGE: Record<SafetyLabel, string> = {
  SAFE: "bg-forest-100 text-forest-800",
  CAUTION: "bg-caution-50 text-caution-ink",
  AVOID: "bg-avoid-50 text-avoid",
  UNRATED: "bg-unrated text-unrated-ink",
};

/** The map pins' colours, one per Safety Label. */
export const PIN_COLOUR: Record<SafetyLabel, string> = {
  SAFE: "bg-forest-700",
  CAUTION: "bg-caution-pin",
  AVOID: "bg-avoid",
  UNRATED: "bg-unrated-pin",
};

const MARK: Record<SafetyLabel, string> = { SAFE: "✓", CAUTION: "!", AVOID: "×", UNRATED: "–" };

/** A Safety Label as a small coloured tag, named with GLOSSARY.md's word. */
export function SafetyBadge({ label }: { label: SafetyLabel }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${BADGE[label]}`}>
      <span aria-hidden="true">{MARK[label]}</span>
      {SAFETY_LABEL_TEXT[label]}
    </span>
  );
}

/** What each pin colour means: a pin-coloured dot beside each Safety Label. */
export function SafetyLegend() {
  return (
    <ul aria-label="Safety Labels" className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
      {(Object.keys(BADGE) as SafetyLabel[]).map((label) => (
        <li key={label} className="flex items-center gap-1.5">
          <span
            aria-hidden="true"
            className={`size-3 rounded-full border-2 border-white shadow ${PIN_COLOUR[label]}`}
          />
          {SAFETY_LABEL_TEXT[label]}
        </li>
      ))}
    </ul>
  );
}
