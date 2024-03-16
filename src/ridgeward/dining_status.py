"""Dining status-reason transition helpers.

Split from ``dining_common``: comparable status sets, the
reason rules for status moves, and the booking prologue;
money and field cleaning stay there."""

from __future__ import annotations

from datetime import datetime

from ridgeward import validation
from ridgeward.dining_common import (
    moment,
    require_reason,
)
from ridgeward.errors import EnvironmentError_


def comparable_set(record: dict[str, object], field: str) -> dict[str, object]:
    """A record copy whose set field reads in its stored form.

    Views expose allergen-style sets as lists; ``apply_updates``
    compares against the stored comma-joined string, so handing
    it this copy makes restating the same set a no-op refusal
    instead of a phantom change.
    """
    comparable = dict(record)
    stored = record[field]
    comparable[field] = ",".join(stored) if isinstance(stored, list) else ""
    return comparable


def status_reason(
    status: str | None,
    statuses: tuple[str, ...],
    reason: str | None,
    *,
    required_for: tuple[str, ...],
    action: str,
) -> tuple[str | None, str]:
    """An optional status move and the reason it must state.

    Closing, retiring, cancelling, and their kin always say
    why; other moves record the reason when given. ``action``
    names the move for the refusal and may carry ``{status}``
    for the cleaned target. Validation order matches the
    inline form this replaces: status first, then reason.
    """
    clean_status = validation.require_choice(status, "status", statuses) if status else None
    if clean_status in required_for:
        return clean_status, require_reason(reason, action.format(status=clean_status))
    return clean_status, validation.optional_text(reason, "reason", max_length=300)


def required_status_reason(
    status: str,
    statuses: tuple[str, ...],
    reason: str | None,
    *,
    required_for: tuple[str, ...],
    action: str,
) -> tuple[str, str]:
    """A required status move and the reason it must state."""
    clean_status, clean_reason = status_reason(
        validation.require_choice(status, "status", statuses),
        statuses,
        reason,
        required_for=required_for,
        action=action,
    )
    if clean_status is None:
        raise EnvironmentError_("internal record shape broken: status move lost its status")
    return clean_status, clean_reason


def booking_status_prologue(
    status: str, statuses: tuple[str, ...], reason: str | None, settled_at_text: str | None
) -> tuple[str, str, datetime]:
    """A booking status move's cleaned status, reason, and moment.

    Cancellation always states why; other moves record the
    reason when given. Validation order is status, reason,
    then the settled-at moment.
    """
    clean_status, clean_reason = required_status_reason(
        status,
        statuses,
        reason,
        required_for=("cancelled",),
        action="move a booking to {status}",
    )
    return clean_status, clean_reason, moment(settled_at_text, "at")
