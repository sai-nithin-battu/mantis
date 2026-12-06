"""Stops a run from scoring held-out labels or calling a live model."""

from __future__ import annotations

LIVE_EVALUATION_ENABLED = False


class EvaluationGuardError(RuntimeError):
    """The requested mode is outside the approved offline boundary."""


def require_development_split(split: str, *, approve_held_out: bool = False) -> None:
    """Development is the only split this milestone may execute."""
    if split == "hold" and not approve_held_out:
        raise EvaluationGuardError("Held-out execution requires explicit selection and approval.")
    if split == "hold" and approve_held_out:
        raise EvaluationGuardError("Held-out execution is not approved for this milestone.")
    if split != "dev":
        raise EvaluationGuardError("This milestone runs the development split only.")


def require_live_disabled() -> None:
    """Live Groq, Pinecone, and hosted judges stay off."""
    if LIVE_EVALUATION_ENABLED:
        raise EvaluationGuardError("Live evaluation was enabled in code. Refuse the run.")
    raise EvaluationGuardError(
        "Live evaluation is disabled. No Groq, Pinecone, or hosted judge call is made."
    )
