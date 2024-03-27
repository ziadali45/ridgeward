"""Shared mechanics for the lodge modules.

Exact-cent nightly pricing at basis-point season multipliers,
the deposit rule that earns confirmation, cancellation and
no-show settlement, early and late stay fees, per-night
inventory; folio totals live in ``lodge_folio_totals``.
The generic register mechanics
are reused from the dining and tour commons rather than
copied: they are the same rules under a second name, and a
second implementation would be a second chance to drift by a
cent or an audit row.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from ridgeward import timeutil
from ridgeward.dining_common import ratio_round
from ridgeward.errors import ConflictError
from ridgeward.stem_registers import StemRegisters
from ridgeward.ticketing_common import pct_of_cents
from ridgeward.tour_common import fee_terms, notice_cancellation
from ridgeward.vocab_lodge import (
    CANCELLATION_TIERS,
    CHECKIN_HOUR,
    CHECKOUT_HOUR,
    DEPOSIT_PCT,
    EARLY_FEE_TIERS,
    LATE_FEE_MAX_PCT,
    LATE_FEE_TIERS,
    NO_SHOW_FIRST_NIGHT_PCT,
    RESERVATION_LIVE_STATUSES,
)

__all__ = [
    "apply_inline_update",
    "apply_register_update",
    "cancellation_terms",
    "deposit_due_cents",
    "early_fee_cents",
    "late_fee_cents",
    "move_status",
    "nightly_rates",
    "no_show_terms",
    "register",
    "require_inventory",
]

# Stem to (table, entity, label): lodge plurals are irregular
# enough that deriving them by suffix would misname rows.
_STEMS: dict[str, tuple[str, str, str]] = {
    "property": ("lodge_properties", "lodge_property", "lodge property"),
    "room_type": ("lodge_room_types", "lodge_room_type", "lodge room type"),
    "room": ("lodge_rooms", "lodge_room", "lodge room"),
    "season": ("lodge_rate_seasons", "lodge_rate_season", "lodge rate season"),
    "reservation": ("lodge_reservations", "lodge_reservation", "lodge reservation"),
    "housekeeping": (
        "lodge_housekeeping_tasks",
        "lodge_housekeeping_task",
        "lodge housekeeping task",
    ),
}


_stem = StemRegisters("lodge", stems=_STEMS)
register, move_status, apply_register_update, apply_inline_update, creator, updater = (
    _stem.mechanics()
)


def nightly_rates(
    conn: sqlite3.Connection,
    room_type_pk: int,
    base_rate_cents: int,
    check_in: date,
    nights: int,
) -> list[int]:
    """Exact cents for each night, season multiplier applied per night.

    A season covering a night scales that night alone: base
    9,999 at 15,000 bps is 14,999 (14,998.5 half up), while a
    neighbouring uncovered night stays 9,999, so a stay
    straddling a season boundary prices each side honestly.
    Overlapping seasons for one room type are refused at
    creation, so at most one season covers any night.
    """
    seasons = conn.execute(
        "SELECT starts_on, ends_on, multiplier_bps FROM lodge_rate_seasons "
        "WHERE room_type_id = ? AND starts_on < ? AND ends_on >= ? ORDER BY starts_on",
        (
            room_type_pk,
            timeutil.format_date(check_in + timedelta(days=nights)),
            timeutil.format_date(check_in),
        ),
    ).fetchall()
    rates: list[int] = []
    for offset in range(nights):
        night = timeutil.format_date(check_in + timedelta(days=offset))
        bps = 10_000
        for season in seasons:
            if str(season["starts_on"]) <= night <= str(season["ends_on"]):
                bps = int(season["multiplier_bps"])
        rates.append(ratio_round(base_rate_cents * bps, 10_000))
    return rates


def deposit_due_cents(room_total_cents: int) -> int:
    """The deposit that earns confirmation: 25 percent, half up."""
    return pct_of_cents(room_total_cents, DEPOSIT_PCT)


def cancellation_terms(
    room_total_cents: int, deposit_paid_cents: int, check_in: date, cancelled_at: datetime
) -> dict[str, int]:
    """Fee, refund, and balance for cancelling before check-in.

    Whole days between the cancellation date and the check-in
    date pick the tier; the fee is that percent of the whole
    room total, and the deposit held settles it first, so a
    fee above the deposit leaves an exact balance due instead
    of a negative refund.
    """
    days_before = (check_in - cancelled_at.date()).days
    return notice_cancellation(
        room_total_cents,
        notice=days_before,
        notice_key="days_before",
        tiers=CANCELLATION_TIERS,
        paid_cents=deposit_paid_cents,
        due_key="balance_due_cents",
    )


def no_show_terms(first_night_cents: int, deposit_paid_cents: int) -> dict[str, int]:
    """Fee, refund, and balance when a confirmed guest never arrives."""
    return fee_terms(
        first_night_cents,
        NO_SHOW_FIRST_NIGHT_PCT,
        paid_cents=deposit_paid_cents,
        due_key="balance_due_cents",
    )


def early_fee_cents(first_night_cents: int, arrived_at: datetime, check_in: date) -> int:
    """Early check-in fee: a tiered percent of the first night.

    Only the check-in date itself can be early; arriving on a
    later date is a late arrival and pays nothing extra, and
    from 15:00 on the day the room is simply the guest's.
    """
    if arrived_at.date() != check_in or arrived_at.hour >= CHECKIN_HOUR:
        return 0
    fee_pct = next(pct for hour, pct in EARLY_FEE_TIERS if arrived_at.hour < hour)
    return pct_of_cents(first_night_cents, fee_pct)


def late_fee_cents(last_night_cents: int, left_at: datetime, check_out: date) -> int:
    """Late check-out fee: tiered percent, plus whole extra days.

    Minutes past 11:00 on the check-out date pick the tier;
    each further calendar day adds a whole last-night rate,
    so leaving at 11:00 the next day costs exactly one more
    night and leaving at 13:00 costs that plus a quarter.
    """
    if left_at.date() < check_out:
        return 0
    extra_days = (left_at.date() - check_out).days
    minutes_late = (left_at.hour - CHECKOUT_HOUR) * 60 + left_at.minute
    if minutes_late <= 0:
        tier_pct = 0
    else:
        tier_pct = LATE_FEE_MAX_PCT
        for limit, pct in LATE_FEE_TIERS:
            if minutes_late <= limit:
                tier_pct = pct
                break
    return extra_days * last_night_cents + pct_of_cents(last_night_cents, tier_pct)


def require_inventory(
    conn: sqlite3.Connection,
    room_type_pk: int,
    room_type_code: str,
    check_in: date,
    check_out: date,
    exclude_pk: int | None = None,
) -> int:
    """Refuse a stay no physical room of the type can cover.

    Inventory is the non-retired rooms of the type; every
    night of the stay must hold fewer live reservations of
    the type than that, counting held stays, because a hold
    that cannot be honoured is an overbooking with paperwork.
    Returns the inventory so callers can report it.
    """
    inventory = int(
        conn.execute(
            "SELECT COUNT(*) AS n FROM lodge_rooms WHERE room_type_id = ? AND status != 'retired'",
            (room_type_pk,),
        ).fetchone()["n"]
    )
    if inventory == 0:
        raise ConflictError(
            f"room type {room_type_code} has no rooms to sell", code="no_rooms_for_type"
        )
    live = ", ".join(f"'{status}'" for status in RESERVATION_LIVE_STATUSES)
    night = check_in
    while night < check_out:
        held = int(
            conn.execute(
                f"SELECT COUNT(*) AS n FROM lodge_reservations WHERE room_type_id = ? "
                f"AND status IN ({live}) AND check_in_on <= ? AND check_out_on > ? "
                "AND (? IS NULL OR id != ?)",
                (
                    room_type_pk,
                    timeutil.format_date(night),
                    timeutil.format_date(night),
                    exclude_pk,
                    exclude_pk,
                ),
            ).fetchone()["n"]
        )
        if held >= inventory:
            raise ConflictError(
                f"room type {room_type_code} is sold out on {timeutil.format_date(night)}: "
                f"{held} live reservation(s) for {inventory} room(s)",
                code="room_type_sold_out",
            )
        night += timedelta(days=1)
    return inventory
