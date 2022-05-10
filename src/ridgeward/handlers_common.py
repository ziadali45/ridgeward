"""Shared handler plumbing: result type and the actor requirement."""

from __future__ import annotations

from ridgeward import validation
from ridgeward.config import Settings
from ridgeward.errors import ValidationError

Result = tuple[object, int]


def actor(settings: Settings) -> str:
    """Mutations are audited, so a handler must resolve an actor first."""
    if settings.actor is None:
        raise ValidationError(
            "mutations require an actor: pass --actor or set RIDGEWARD_ACTOR", code="actor_required"
        )
    return validation.require_actor(settings.actor)
