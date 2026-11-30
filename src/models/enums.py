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


class SafetyLabel(enum.StrEnum):
    """Derived safety label computed from a place's counted Safety ratings."""

    SAFE = "SAFE"  # avg >= 4.0
    CAUTION = "CAUTION"  # avg >= 2.5
    AVOID = "AVOID"  # avg <  2.5
    UNRATED = "UNRATED"  # fewer than MIN_SAFETY_RATINGS ratings
