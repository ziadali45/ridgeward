"""Shared mechanics for the lodge modules.

Exact-cent nightly pricing at basis-point season multipliers
and per-night inventory; stay fees live in ``lodge_fees`` and
folio totals in ``lodge_folio_totals``.
The generic register mechanics
are reused from the dining and tour commons rather than
copied: they are the same rules under a second name, and a
second implementation would be a second chance to drift by a
cent or an audit row.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from ridgeward import timeutil
from ridgeward.dining_common import ratio_round
from ridgeward.errors import ConflictError
from ridgeward.stem_registers import StemRegisters
from ridgeward.vocab_lodge import RESERVATION_LIVE_STATUSES

__all__ = [
    "apply_inline_update",
    "apply_register_update",
    "move_status",
    "nightly_rates",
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
