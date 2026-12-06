import { useSubscription } from "@apollo/client/react";
import { useState } from "react";
import { useAuth } from "@/auth/AuthProvider";
import { graphql } from "@/gql";
import { SAFETY_LABEL_TEXT } from "@/places/labels";

const PlaceSecurityAlertDocument = graphql(`
  subscription PlaceSecurityAlert($placeId: ID!) {
    placeSecurityAlert(placeId: $placeId) {
      id
      safetyLabel
      averageSafetyScore
      totalReviews
      aspects {
        aspect
        average
        ratingCount
      }
    }
  }
`);

/**
 * While a signed-in visitor has a Place open, its Safety Label changes live: the Place updates in the cache
 * (the alert carries it) and a status line says so.
 */
export function SafetyLabelAlert({ placeId }: { placeId: string }) {
  const { me } = useAuth();
  const [message, setMessage] = useState<string | null>(null);
  useSubscription(PlaceSecurityAlertDocument, {
    variables: { placeId },
    skip: !me,
    onData: ({ data }) => {
      const label = data.data?.placeSecurityAlert.safetyLabel;
      if (label) setMessage(`Safety Label changed: now ${SAFETY_LABEL_TEXT[label]}`);
    },
  });
  if (!message) return null;
  return (
    <p role="status" className="rounded bg-caution-50 px-3 py-2 text-sm text-caution-ink">
      {message}
    </p>
  );
}
