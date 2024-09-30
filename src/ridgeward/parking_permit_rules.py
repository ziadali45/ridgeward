"""Parking permit sale rules: validity window and plate overlap.

The permit register sells and lists permits; whether a sale may
happen at all is decided here -- a day permit covers exactly
one day, no window runs backwards or past the stated maximum,
and one plate may not hold two live permits whose windows and
lot coverage could both cover the same entry.
"""

from __future__ import annotations

from datetime import date

from ridgeward import records, timeutil
from ridgeward.errors import ValidationError
from ridgeward.vocab_parking import MAX_PERMIT_DAYS


def check_window(kind: str, valid_from: date, valid_until: date) -> None:
    if valid_until < valid_from:
        raise ValidationError(
            "valid_until must not be before valid_from", code="invalid_permit_window"
        )
    days = (valid_until - valid_from).days + 1
    if kind == "day" and days != 1:
        raise ValidationError(
            f"a day permit covers exactly one day, got {days}", code="invalid_permit_window"
        )
    if days > MAX_PERMIT_DAYS:
        raise ValidationError(
            f"permit validity must be at most {MAX_PERMIT_DAYS} days, got {days}",
            code="invalid_permit_window",
        )


def overlapping_permit(
    conn: records.Connection,
    plate: str,
    lot_pk: int | None,
    valid_from: date,
    valid_until: date,
) -> records.Row | None:
    """A live permit for this plate whose window and lot coverage clash."""
    row: records.Row | None = conn.execute(
        "SELECT code FROM parking_permits WHERE plate = ? AND status = 'active' "
        "AND valid_from <= ? AND valid_until >= ? "
        "AND (lot_id IS NULL OR ? IS NULL OR lot_id = ?) ORDER BY code LIMIT 1",
        (
            plate,
            timeutil.format_date(valid_until),
            timeutil.format_date(valid_from),
            lot_pk,
            lot_pk,
        ),
    ).fetchone()
    return row
