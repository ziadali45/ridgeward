"""Shared handler plumbing: result type and the actor requirement."""

from __future__ import annotations

from ridgeward.config import Settings
from ridgeward.errors import ValidationError
from ridgeward.validation import require_actor

Result = tuple[object, int]


def actor(settings: Settings) -> str:
    """Mutations are audited, so a handler must resolve an actor first."""
    if settings.actor is None:
        raise ValidationError(
            "mutations require an actor: pass --actor or set RIDGEWARD_ACTOR",
            code="actor_required",
        )
    return require_actor(settings.actor)
