"""Check Verdict schemas returned by the service layer (GLOSSARY.md: Check Verdict)."""

from datetime import datetime

from pydantic import BaseModel

from src.models.check_verdicts import CheckVerdict
from src.models.enums import CheckStage, ModerationStatus


class CheckVerdictOut(BaseModel):
    """What the Automated Check decided at one stage, and why, as Moderators see it."""

    stage: CheckStage
    outcome: ModerationStatus
    reason: str | None
    checked_at: datetime

    @classmethod
    def from_verdict(cls, verdict: CheckVerdict) -> "CheckVerdictOut":
        """Build from the ORM row."""
        return cls(stage=verdict.stage, outcome=verdict.outcome, reason=verdict.reason, checked_at=verdict.created_at)
