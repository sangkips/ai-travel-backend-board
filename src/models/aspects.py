"""Where each Aspect's ratings and aggregates live (see GLOSSARY.md: Aspect).

Each Aspect has one nullable rating column on ``reviews`` and an average +
counted-ratings pair on ``places``. Safety keeps its original column names.
"""

from dataclasses import dataclass

from src.models.enums import Aspect


@dataclass(frozen=True)
class AspectColumns:
    """Column names backing one Aspect."""

    review_rating: str
    place_average: str
    place_rating_count: str


ASPECT_COLUMNS: dict[Aspect, AspectColumns] = {
    Aspect.SAFETY: AspectColumns("safety_score", "average_safety_score", "safety_rating_count"),
    **{
        aspect: AspectColumns(
            f"{aspect.value.lower()}_rating",
            f"{aspect.value.lower()}_average",
            f"{aspect.value.lower()}_rating_count",
        )
        for aspect in Aspect
        if aspect is not Aspect.SAFETY
    },
}
