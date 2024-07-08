"""Shared mechanics for the kids club modules.

Exact age in whole calendar months and the carer-ratio
aggregates every room view shares; enrolment money lives in
``kids_money``. The generic
register mechanics -- coded creation, audited field updates, date
ranges, list-filter parameters, name and reason cleaning, and
the windowed list query -- are reused from the dining and tour
commons rather than copied: they are the same rules under a
second name, and a second implementation would be a second
chance to drift by a cent or an audit row.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.member_certifications import valid_certification_kinds
from ridgeward.tour_common import audit_status, window_rows
from ridgeward.vocab_kids import AGE_BANDS, CARER_CERTIFICATIONS

# Re-exported for the kids modules, which state their registers
# locally but share these mechanics under one import.
__all__ = [
    "ConflictError",
    "ValidationError",
    "audit_status",
    "dc",
    "records",
    "timeutil",
    "validation",
    "window_rows",
]


def require_enrolled(enrolment: dict[str, object], refusal: str) -> None:
    """Refuse a move on an enrolment that is no longer live.

    The caller states the refusal after "is", with ``{status}``
    for the enrolment's actual status; the error code is the
    same everywhere.
    """
    if enrolment["status"] != "enrolled":
        raise ConflictError(
            f"enrolment {enrolment['code']} is {refusal.format(status=enrolment['status'])}",
            code="enrolment_not_live",
        )


def age_months(birth: date, on: date) -> int:
    """Whole calendar months old on a date, exact at the edges.

    A child born 15 March is 59 months on 14 March five years
    later and 60 on the birthday itself: the month completes
    only when the day of the month is reached, so programme age
    bounds in months admit and refuse on exact dates, never on
    a rounded year.
    """
    months = (on.year - birth.year) * 12 + on.month - birth.month
    return months - 1 if on.day < birth.day else months


def band_for_age(months: int) -> str | None:
    """The age band an exact age in months falls in, if any."""
    for band, (youngest, oldest, _ratio, _cap) in AGE_BANDS.items():
        if youngest <= months <= oldest:
            return band
    return None


def required_carers(children: int, age_band: str) -> int:
    """Present carers a headcount needs under the band ratio."""
    ratio = AGE_BANDS[age_band][2]
    return -(-children // ratio) if children > 0 else 0


def enrolled_children(conn: sqlite3.Connection, room_pk: int, day_text: str) -> int:
    """Live enrolments booked into one room on one day."""
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM kids_enrolments "
        "WHERE room_id = ? AND session_date = ? AND status = 'enrolled'",
        (room_pk, day_text),
    ).fetchone()
    return int(row["n"])


def present_children(conn: sqlite3.Connection, room_pk: int) -> int:
    """Children checked in and not yet collected from one room."""
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM kids_attendance WHERE room_id = ? AND status = 'present'",
        (room_pk,),
    ).fetchone()
    return int(row["n"])


def carer_counts(conn: sqlite3.Connection, room_pk: int, day_text: str) -> tuple[int, int]:
    """Present carers and present leads on duty in one room-day."""
    row = conn.execute(
        "SELECT COUNT(*) AS present, "
        "COALESCE(SUM(CASE WHEN role = 'lead' THEN 1 ELSE 0 END), 0) AS leads "
        "FROM kids_carers WHERE room_id = ? AND duty_date = ? AND status = 'present'",
        (room_pk, day_text),
    ).fetchone()
    return int(row["present"]), int(row["leads"])


def require_ratio(
    conn: sqlite3.Connection,
    *,
    room: dict[str, object],
    day_text: str,
    children: int,
    action: str,
) -> None:
    """Refuse an action the present carers cannot ratio-cover.

    The headcount is the caller's (enrolled for opening, present
    plus one for check-in); the cover is carers actually signed
    in that day, with at least one lead among them, so a roster
    on paper never opens a room or admits a child by itself.
    """
    present, leads = carer_counts(conn, int(str(room["id"])), day_text)
    needed = max(1, required_carers(children, str(room["age_band"])))
    if leads < 1 or present < needed:
        raise ConflictError(
            f"room {room['code']} cannot {action}: {children} children in band "
            f"{room['age_band']} need {needed} present carers including a lead, "
            f"have {present} present and {leads} leads on {day_text}",
            code="ratio_not_met",
        )


def missing_carer_certs(
    conn: sqlite3.Connection, member_pk: int, role: str, on_date: date
) -> list[str]:
    """Required certifications the carer lacks or holds expired."""
    held = valid_certification_kinds(conn, member_pk, on_date)
    return [kind for kind in CARER_CERTIFICATIONS[role] if kind not in held]


clean_person = dc.clean_name


def clean_day(value: str | None, field: str) -> date:
    """A required session or duty date, parsed strictly."""
    if not value:
        raise ValidationError(f"{field} is required", code="missing_field")
    return timeutil.parse_date(value, field)


window = dc.window_bounds


def bounded_int(bounds: dict[str, tuple[int, int]], value: int, field: str) -> int:
    """One integer field cleaned against a module's bounds table."""
    low, high = bounds[field]
    return validation.require_int(value, field, minimum=low, maximum=high)


def bounded_cleaner(bounds: dict[str, tuple[int, int]], field: str) -> validation.Cleaner:
    """The update cleaner matching ``bounded_int`` for one field."""
    low, high = bounds[field]
    return validation.bounded(field, high, low)
