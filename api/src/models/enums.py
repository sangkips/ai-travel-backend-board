"""Shared SQLAlchemy-compatible enums used across models.

Defining enums here prevents circular imports between model modules.
The same values are mirrored in the Strawberry GraphQL schema.
"""

import enum


class UserRole(enum.StrEnum):
    """Self-declared role chosen at sign-up."""

    TOURIST = "TOURIST"
    TOUR_GUIDE = "TOUR_GUIDE"
    DRIVER = "DRIVER"


class TourismType(enum.StrEnum):
    """Category of tourism experience associated with a review."""

    ADVENTURE = "ADVENTURE"
    CULTURAL = "CULTURAL"
    NIGHTLIFE = "NIGHTLIFE"
    FAMILY = "FAMILY"
    NATURE = "NATURE"
    RELAXATION = "RELAXATION"


class ModerationStatus(enum.StrEnum):
    """Where a Review stands in moderation (see GLOSSARY.md). Only APPROVED is public."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class Aspect(enum.StrEnum):
    """A fixed dimension a Place is rated on (see GLOSSARY.md). Safety is mandatory."""

    SAFETY = "SAFETY"
    FOOD = "FOOD"
    CLEANLINESS = "CLEANLINESS"
    VALUE = "VALUE"
    ACCESSIBILITY = "ACCESSIBILITY"
    TRANSPORT = "TRANSPORT"


class PlaceKind(enum.StrEnum):
    """What sort of Place it is (see GLOSSARY.md). Distinct from TourismType."""

    PARK_RESERVE = "PARK_RESERVE"
    CAMP_LODGE = "CAMP_LODGE"
    HOTEL = "HOTEL"
    RESTAURANT = "RESTAURANT"
    BEACH = "BEACH"
    ATTRACTION = "ATTRACTION"
    MARKET = "MARKET"
    VIEWPOINT = "VIEWPOINT"
    OTHER = "OTHER"


class SafetyLabel(enum.StrEnum):
    """Derived safety label computed from a place's counted Safety ratings."""

    SAFE = "SAFE"  # avg >= 4.0
    CAUTION = "CAUTION"  # avg >= 2.5
    AVOID = "AVOID"  # avg <  2.5
    UNRATED = "UNRATED"  # fewer than MIN_ASPECT_RATINGS ratings


class ReportReason(enum.StrEnum):
    """Why a user Reported a Review or Photo (see GLOSSARY.md: Report)."""

    SPAM = "SPAM"
    ABUSIVE = "ABUSIVE"
    EXPLICIT = "EXPLICIT"
    PERSONAL_INFO = "PERSONAL_INFO"
    OTHER = "OTHER"


class ModeratorDecision(enum.StrEnum):
    """A Moderator's decision on content that Needs Review: publish (or restore) it, or remove it."""

    APPROVE = "APPROVE"
    REJECT = "REJECT"


class NotificationKind(enum.StrEnum):
    """What a notification is about."""

    REVIEW_ON_YOUR_PLACE = "REVIEW_ON_YOUR_PLACE"  # to a Discoverer: a Review of their Place was published
    REVIEW_REJECTED = "REVIEW_REJECTED"  # to an author, with the reason
    PHOTO_REJECTED = "PHOTO_REJECTED"  # to a Photo's author, with the reason


class PhotoFiles(enum.StrEnum):
    """Where a Photo's cleaned files are in object storage."""

    NONE = "NONE"  # not made yet, or deleted
    HIDDEN = "HIDDEN"  # private, under hidden/ in the incoming bucket
    PUBLIC = "PUBLIC"  # in the public bucket


class CheckStage(enum.StrEnum):
    """When the Automated Check gave a Check Verdict (docs/adr/0006)."""

    FIRST_CHECK = "FIRST_CHECK"  # as the content was submitted
    SECOND_OPINION = "SECOND_OPINION"  # a closer look after the first check couldn't decide
    AFTER_REPORTS = "AFTER_REPORTS"  # a look after Reports hid it
