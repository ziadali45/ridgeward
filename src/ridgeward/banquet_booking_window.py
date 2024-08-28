"""Banquet event window and slot-hold rules.

Split from ``banquet_bookings``, which keeps booking
creation and listing. An event window is bounded in length,
and a space or coordinator already holding an overlapping
occupying booking refuses the slot -- the same checks at
creation, change, and confirmation.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from ridgeward import records, timeutil, tour_common
from ridgeward.errors import ValidationError
from ridgeward.vocab_banquet import BOOKING_OCCUPYING_STATUSES, MAX_EVENT_MINUTES


def _event_window(starts_at: str, ends_at: str) -> tuple[datetime, datetime]:
    starts, ends = timeutil.event_window(
        starts_at, ends_at, message="ends_at must be after starts_at", code="invalid_window"
    )
    if ends - starts > timedelta(minutes=MAX_EVENT_MINUTES):
        raise ValidationError(
            f"an event runs at most {MAX_EVENT_MINUTES} minutes", code="event_too_long"
        )
    return starts, ends

def check_holds(
    conn: records.Connection,
    *,
    space: dict[str, object],
    coordinator: dict[str, object] | None,
    starts: datetime,
    ends: datetime,
    exclude_booking_pk: int | None = None,
) -> None:
    """Space and coordinator overlap rules for one slot."""
    owners = [("space_id", records.record_id(space), f"space {space['code']}")]
    if coordinator is not None:
        owners.append(
            ("coordinator_id", records.record_id(coordinator), f"coordinator {coordinator['code']}")
        )
    tour_common.require_no_overlaps(
        conn,
        tuple(owners),
        table="banquet_bookings",
        starts_at=starts,
        ends_at=ends,
        occupying=BOOKING_OCCUPYING_STATUSES,
        error_code="banquet_overlap",
        exclude_booking_pk=exclude_booking_pk,
    )
