"""Briefing attention sources for lodge, banquet, and loyalty.

Each source reads its area the way the area summary does: overdue
housekeeping and rooms out of service, no-shows on the day,
overdue milestones on live bookings, enquiries without a
coordinator, spaces in maintenance, points expiring inside the
warning window, and suspended or closed members still holding a
balance. Composition lives in ``briefing``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ridgeward import (
    banquet_bookings,
    banquet_spaces,
    lodge_housekeeping,
    lodge_reservations,
    lodge_rooms,
    loyalty_members,
    loyalty_reports,
    timeutil,
)
from ridgeward.loyalty_common import account_states
from ridgeward.ticketing_common import num
from ridgeward.vocab_loyalty import EXPIRY_WARNING_DAYS

_Row = dict[str, object]
_Source = tuple[str, list[_Row], str, Callable[[_Row], str]]


def _overdue_milestones(conn: sqlite3.Connection, stamp: str) -> list[_Row]:
    """Incomplete milestones due before the date on live bookings."""
    rows = conn.execute(
        "SELECT ms.code, ms.kind, ms.due_on, b.code AS booking_code "
        "FROM banquet_milestones ms JOIN banquet_bookings b ON b.id = ms.booking_id "
        "WHERE ms.completed_at IS NULL AND ms.due_on < ? "
        "AND b.status IN ('enquiry', 'confirmed') ORDER BY ms.due_on, ms.code",
        (stamp,),
    ).fetchall()
    return [dict(row) for row in rows]


def _held_balances(conn: sqlite3.Connection, stamp: str) -> list[_Row]:
    """Suspended or closed loyalty members still holding points."""
    day = timeutil.parse_stored_date(stamp)
    states = account_states(conn, day)
    rows: list[_Row] = []
    for member in loyalty_members.list_members(conn):
        if member["status"] not in ("suspended", "closed"):
            continue
        state = states.get(num(member, "id"), {})
        balance = num(state, "balance_points") if state else 0
        if balance > 0:
            rows.append({**member, "balance_points": balance})
    return rows


def round12_sources(conn: sqlite3.Connection, stamp: str) -> list[_Source]:
    """Lodge, banquet, and loyalty attention, in scan order."""
    expiring = loyalty_reports.expiry_report(conn, as_of=stamp, within_days=EXPIRY_WARNING_DAYS)[
        "lots"
    ]
    return [
        (
            "lodge",
            lodge_housekeeping.list_tasks(conn, overdue_only=True, as_of=stamp),
            "code",
            lambda t: (
                f"{t['kind']} housekeeping for {t['room_code']} "
                f"was due {t['due_on']} and is {t['status']}"
            ),
        ),
        (
            "lodge",
            lodge_rooms.list_rooms(conn, status="maintenance")
            + lodge_rooms.list_rooms(conn, status="out_of_service"),
            "code",
            lambda r: f"room is {r['status']}: {r['status_reason']}",
        ),
        (
            "lodge",
            lodge_reservations.list_reservations(
                conn, status="no_show", from_on=stamp, to_on=stamp
            ),
            "code",
            lambda r: f"{r['guest_name']} did not arrive for check-in {r['check_in_on']}",
        ),
        (
            "banquet",
            _overdue_milestones(conn, stamp),
            "code",
            lambda m: f"{m['kind']} milestone for {m['booking_code']} was due {m['due_on']}",
        ),
        (
            "banquet",
            [
                booking
                for booking in banquet_bookings.list_bookings(conn, status="enquiry")
                if not booking["coordinator_code"]
            ],
            "code",
            lambda b: (
                f"{b['client_name']} enquiry for {b['starts_at']} has no coordinator assigned"
            ),
        ),
        (
            "banquet",
            banquet_spaces.list_spaces(conn, status="maintenance"),
            "code",
            lambda s: f"space is in maintenance: {s['status_reason']}",
        ),
        (
            "loyalty",
            expiring if isinstance(expiring, list) else [],
            "earn_code",
            lambda lot: (
                f"{lot['points_remaining']} points for {lot['member_code']} "
                f"expire {lot['expires_on']}"
            ),
        ),
        (
            "loyalty",
            _held_balances(conn, stamp),
            "code",
            lambda m: f"{m['status']} member still holds {m['balance_points']} points",
        ),
    ]
