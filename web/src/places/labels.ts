import type {
  Aspect,
  CheckStage,
  ModerationStatus,
  PlaceKind,
  ReportReason,
  SafetyLabel,
  TourismType,
  UserRole,
} from "@/gql/graphql";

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

/** Tourism Type names as GLOSSARY.md writes them. */
export const TOURISM_TYPE_TEXT: Record<TourismType, string> = {
  ADVENTURE: "Adventure",
  CULTURAL: "Cultural",
  NIGHTLIFE: "Nightlife",
  FAMILY: "Family",
  NATURE: "Nature",
  RELAXATION: "Relaxation",
};

/** Reviewer Role names as GLOSSARY.md writes them. */
export const REVIEWER_ROLE_TEXT: Record<UserRole, string> = {
  TOURIST: "Tourist",
  TOUR_GUIDE: "Tour Guide",
  DRIVER: "Driver",
};

/** Report reasons as GLOSSARY.md writes them. */
export const REPORT_REASON_TEXT: Record<ReportReason, string> = {
  SPAM: "Spam",
  ABUSIVE: "Abusive",
  EXPLICIT: "Explicit",
  PERSONAL_INFO: "Personal info",
  OTHER: "Other",
};

/** What each Report Reason covers, shown under it on the Report page. */
export const REPORT_REASON_HINT: Record<ReportReason, string> = {
  SPAM: "Ads, touting for business, or the same text again and again",
  ABUSIVE: "Threats, hate speech or harassment",
  EXPLICIT: "Sexual or graphic content",
  PERSONAL_INFO: "Phone numbers, emails or home addresses",
  OTHER: "Anything else that breaks the rules",
};

/** Moderation Status names as GLOSSARY.md writes them. */
export const MODERATION_STATUS_TEXT: Record<ModerationStatus, string> = {
  PENDING: "Pending",
  APPROVED: "Approved",
  REJECTED: "Rejected",
  NEEDS_REVIEW: "Needs Review",
};

/** When the Automated Check gave a Check Verdict (docs/adr/0006). */
export const CHECK_STAGE_TEXT: Record<CheckStage, string> = {
  FIRST_CHECK: "When posted",
  SECOND_OPINION: "Second opinion",
  AFTER_REPORTS: "After Reports",
};
