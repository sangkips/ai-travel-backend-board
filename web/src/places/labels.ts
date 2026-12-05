import type { Aspect, PlaceKind, SafetyLabel } from "@/gql/graphql";

/** Safety Label names as GLOSSARY.md writes them. */
export const SAFETY_LABEL_TEXT: Record<SafetyLabel, string> = {
  SAFE: "Safe",
  CAUTION: "Caution",
  AVOID: "Avoid",
  UNRATED: "Unrated",
};

/** Place Kind names as GLOSSARY.md writes them. */
export const PLACE_KIND_TEXT: Record<PlaceKind, string> = {
  PARK_RESERVE: "Park/Reserve",
  CAMP_LODGE: "Camp/Lodge",
  HOTEL: "Hotel",
  RESTAURANT: "Restaurant",
  BEACH: "Beach",
  ATTRACTION: "Attraction",
  MARKET: "Market",
  VIEWPOINT: "Viewpoint",
  OTHER: "Other",
};

/** Aspect names as GLOSSARY.md writes them, Safety first. */
export const ASPECT_TEXT: Record<Aspect, string> = {
  SAFETY: "Safety",
  FOOD: "Food",
  CLEANLINESS: "Cleanliness",
  VALUE: "Value",
  ACCESSIBILITY: "Accessibility",
  TRANSPORT: "Transport",
};
