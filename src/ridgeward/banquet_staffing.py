"""Banquet staffing: exact ratios gating confirmation.

One plan per booking states how many servers, bartenders, and
chefs are rostered. The ratios are exact -- one server per 15
guests, one bartender per 50, one chef per 75, each rounded
up -- and the plan view states required, planned, and
shortfall per role, so a shortfall is a number, not an opinion.
Confirmation re-reads the plan and refuses while any role is
short; over-rostering is allowed and reported as planned.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, timeutil, validation
from ridgeward.banquet_booking_changes import planned_staffing, require_live_booking
from ridgeward.banquet_bookings import get_booking
from ridgeward.banquet_common import (
    required_staffing,
    staffing_shortfalls,
)
from ridgeward.dining_common import (
    clean_notes,
)
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.vocab_banquet import MAX_STAFF_COUNT

_ROLES = ("servers", "bartenders", "chefs")


def staffing_view(conn: sqlite3.Connection, booking: dict[str, object]) -> dict[str, object]:
    """Required, planned, and shortfall staffing for one booking."""
    guests = num(booking, "guests")
    planned = planned_staffing(conn, records.record_id(booking))
    shortfalls = staffing_shortfalls(guests, planned)
    return {
        "booking_code": booking["code"],
        "guests": guests,
        "required": required_staffing(guests),
        "planned": planned,
        "shortfalls": shortfalls,
        "meets_ratio": not any(shortfalls.values()),
    }


def get_staffing(conn: sqlite3.Connection, *, booking_code: str) -> dict[str, object]:
    return staffing_view(conn, get_booking(conn, booking_code))


def set_staffing(
    store: Store,
    actor: str,
    *,
    booking_code: str,
    servers: int,
    bartenders: int,
    chefs: int,
    notes: str = "",
) -> dict[str, object]:
    """Roster one live booking's staff, audited, in one transaction.

    The plan is replaced whole: the three counts stated are
    the roster, so a correction cannot leave a stale role
    behind from an earlier plan.
    """
    counts = {
        role: validation.require_int(value, role, minimum=0, maximum=MAX_STAFF_COUNT)
        for role, value in (("servers", servers), ("bartenders", bartenders), ("chefs", chefs))
    }
    with store.write_transaction():
        booking = get_booking(store.conn, booking_code)
        require_live_booking(booking, "take a staffing plan")
        stamp = timeutil.now_stamp()
        existing = store.conn.execute(
            "SELECT id FROM banquet_staffing WHERE booking_id = ?", (records.record_id(booking),)
        ).fetchone()
        if existing is None:
            store.insert_audited(
                actor,
                "create",
                "banquet_staffing",
                "INSERT INTO banquet_staffing(booking_id, servers, bartenders, "
                "chefs, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    records.record_id(booking),
                    counts["servers"],
                    counts["bartenders"],
                    counts["chefs"],
                    clean_notes(notes),
                    stamp,
                    stamp,
                ),
                {"booking_code": booking["code"], **counts},
                entity_id=records.record_id(booking),
            )
        else:
            store.execute_audited(
                actor,
                "update",
                "banquet_staffing",
                int(existing["id"]),
                "UPDATE banquet_staffing SET servers = ?, bartenders = ?, "
                "chefs = ?, notes = ?, updated_at = ? WHERE id = ?",
                (
                    counts["servers"],
                    counts["bartenders"],
                    counts["chefs"],
                    clean_notes(notes),
                    stamp,
                    int(existing["id"]),
                ),
                {"booking_code": booking["code"], **counts},
            )
    return staffing_view(store.conn, get_booking(store.conn, booking_code))
