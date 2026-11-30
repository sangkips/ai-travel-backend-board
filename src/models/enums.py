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
