"""Shared mechanics for the kids club modules.

Exact age in whole calendar months, exact-cent sibling and
cancellation money, the late-pickup block arithmetic, and the
carer-ratio aggregates every room view shares. The generic
register mechanics -- coded creation, audited field updates, date
ranges, list-filter parameters, name and reason cleaning, and
the windowed list query -- are reused from the dining and tour
commons rather than copied: they are the same rules under a
second name, and a second implementation would be a second
chance to drift by a cent or an audit row.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from ridgeward import members, timeutil, validation
from ridgeward.dining_common import mapped_getter
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.tour_common import (
    apply_updates,
    as_of_date,
    audit_status,
    clean_name,
    clean_notes,
    create_coded,
    date_range,
    day_summary,
    moment,
    num,
    pct_of_cents,
    ratio_round,
    require_reason,
    status_counts,
    window_rows,
)
from ridgeward.vocab_kids import (
    AGE_BANDS,
    CANCELLATION_TIERS,
    CARER_CERTIFICATIONS,
    LATE_BLOCK_MINUTES,
    SIBLING_DISCOUNT_LATER_PCT,
    SIBLING_DISCOUNT_PCT,
)

__all__ = [
    "apply_updates",
    "as_of_date",
    "audit_status",
    "clean_name",
    "clean_notes",
    "create_coded",
    "date_range",
    "day_summary",
    "mapped_getter",
    "moment",
    "num",
    "pct_of_cents",
    "ratio_round",
    "require_reason",
    "status_counts",
    "window_rows",
]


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


def sibling_pct(prior_live_siblings: int) -> int:
    """Discount percent from live siblings already enrolled that day."""
    if prior_live_siblings >= 2:
        return SIBLING_DISCOUNT_LATER_PCT
    return SIBLING_DISCOUNT_PCT if prior_live_siblings == 1 else 0


def enrolment_money(price_cents: int, prior_live_siblings: int) -> dict[str, int]:
    """The exact-cent money block an enrolment is created with.

    9,999 cents with one sibling already enrolled is a 10 percent
    discount of 1,000 (999.9 rounded half up) and a total of
    8,999, with no cent created or lost between the figures.
    """
    pct = sibling_pct(prior_live_siblings)
    discount = pct_of_cents(price_cents, pct)
    return {"discount_pct": pct, "discount_cents": discount, "total_cents": price_cents - discount}


def cancellation_terms(total_cents: int, session: date, cancelled_on: date) -> dict[str, int]:
    """Fee and refund for cancelling on one date before the session.

    Whole days remaining pick the tier -- free at least a day
    ahead, half kept on the session day -- the fee rounds half
    up on the enrolment total, and the refund is the rest, so
    fee plus refund always equals the total paid.
    """
    days_before = (session - cancelled_on).days
    fee_pct = next(pct for threshold, pct in CANCELLATION_TIERS if days_before >= threshold)
    fee = pct_of_cents(total_cents, fee_pct)
    return {
        "days_before": days_before,
        "fee_pct": fee_pct,
        "cancellation_fee_cents": fee,
        "refund_cents": total_cents - fee,
    }


def late_terms(end_minute: int, rate_cents: int, checked_out: datetime) -> dict[str, int]:
    """Late pickup minutes, started blocks, and exact fee.

    The scheduled end is a minute after midnight on the session
    date; every started 15 minutes past it is one block at the
    snapshotted rate, so one minute late and fifteen minutes
    late cost the same and sixteen costs two blocks.
    """
    out_minute = checked_out.hour * 60 + checked_out.minute
    late_minutes = max(0, out_minute - end_minute)
    blocks = -(-late_minutes // LATE_BLOCK_MINUTES)
    return {
        "late_minutes": late_minutes,
        "late_blocks": blocks,
        "late_fee_cents": blocks * rate_cents,
    }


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
    held = members.valid_certification_kinds(conn, member_pk, on_date)
    return [kind for kind in CARER_CERTIFICATIONS[role] if kind not in held]


def clean_person(name: str, field: str) -> str:
    """A child, guardian, or pickup name, validated like a register name."""
    return validation.require_text(name, field, max_length=160)


def clean_day(value: str | None, field: str) -> date:
    """A required session or duty date, parsed strictly."""
    if not value:
        raise ValidationError(f"{field} is required", code="missing_field")
    return timeutil.parse_date(value, field)


def window(from_on: str | None, to_on: str | None) -> tuple[str | None, str | None]:
    """An optional report window as stored date text."""
    days = date_range(from_on, to_on)
    start, end = (timeutil.format_date(day) if day else None for day in days)
    return start, end


def bounded_int(bounds: dict[str, tuple[int, int]], value: int, field: str) -> int:
    """One integer field cleaned against a module's bounds table."""
    low, high = bounds[field]
    return validation.require_int(value, field, minimum=low, maximum=high)


def bounded_cleaner(bounds: dict[str, tuple[int, int]], field: str) -> validation.Cleaner:
    """The update cleaner matching ``bounded_int`` for one field."""
    low, high = bounds[field]
    return validation.bounded(field, high, low)
