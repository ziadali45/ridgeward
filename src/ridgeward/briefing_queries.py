"""Briefing source queries and detail lines.

Split from ``briefing_sources`` at the composition seam: this
module answers "which rows are problems, and how does each read",
while ``briefing_sources`` only assembles the ordered source
table a duty lead scans.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ridgeward import (
    dining_venues,
    event_register,
    fleet_service_completion,
    kids_reports,
    retail_orders,
    spa_bookings,
    spa_rooms,
    spa_water,
    ticket_gate_reports,
    timeutil,
    tour_bookings,
)

Row = dict[str, object]
Detail = Callable[[Row], str]
# One attention source: area label, its problem rows, the row key
# naming the item, and how the row reads as a detail line. Order is
# the order a duty lead scans: terrain first, then people, then plant.
Source = tuple[str, list[Row], str, Detail]


def fatigue_detail(flag: Row) -> str:
    reasons = flag["reasons"]
    names = (
        ", ".join(str(reason["reason"]) for reason in reasons)
        if isinstance(reasons, list)
        else "flagged"
    )
    return f"fatigue flag: {names}"


def vet_detail(dog: Row) -> str:
    if dog["reason"] == "never_seen":
        return "no vet visit on record"
    return f"vet visit overdue since {dog['due_on']}"


def inspection_detail(entry: Row) -> str:
    if entry["inspection_state"] == "overdue":
        return (
            f"lift inspection overdue by {entry['inspection_overdue_days']}d "
            f"(due {entry['inspection_next_due_on']})"
        )
    if entry["inspection_state"] == "failed":
        return f"latest lift inspection failed on {entry['last_inspection_on']}"
    return "no lift inspection on record"


def as_of_moment(stamp: str) -> str:
    """Moment time-granular sources are judged at for one date.

    Today means now, so a rental or SLA deadline later today is not
    yet overdue; any other date is judged at its end, matching the
    date-granular sources beside it.
    """
    now = timeutil.now_stamp()
    return now if stamp == now[:10] else f"{stamp}T23:59:59"


def refused_gates(conn: sqlite3.Connection, stamp: str) -> list[Row]:
    gates = ticket_gate_reports.gate_report(conn, from_on=stamp, to_on=stamp)["gates"]
    if not isinstance(gates, list):
        return []
    return [gate for gate in gates if isinstance(gate, dict) and int(str(gate["refused"])) > 0]


def refused_detail(gate: Row) -> str:
    reasons = gate["refusal_reasons"]
    named = (
        ", ".join(f"{reason}: {count}" for reason, count in sorted(reasons.items()))
        if isinstance(reasons, dict)
        else "refused"
    )
    noun = "scan" if gate["refused"] == 1 else "scans"
    return f"{gate['refused']} refused {noun} today in zone {gate['zone_code']} ({named})"


def running_today(conn: sqlite3.Connection, stamp: str) -> list[Row]:
    """Events running across the briefing date, multi-day included."""
    return [
        event
        for event in event_register.list_events(conn, status="running")
        if str(event["starts_at"])[:10] <= stamp <= str(event["ends_at"])[:10]
    ]


def closed_unexpectedly(conn: sqlite3.Connection) -> list[Row]:
    """Closed venues still holding live reservations or open tabs.

    A plainly closed venue is a normal morning state and stays off
    the list; one guests are still booked into, or still sitting at,
    is the surprise a duty lead needs named.
    """
    return [
        venue
        for venue in dining_venues.list_venues(conn, status="closed")
        if int(str(venue["live_reservations"])) or int(str(venue["open_tabs"]))
    ]


def closed_detail(venue: Row) -> str:
    return (
        f"{venue['name']} is closed with {venue['live_reservations']} "
        f"live reservations and {venue['open_tabs']} open tabs"
    )


def overdue_orders(conn: sqlite3.Connection, stamp: str) -> list[Row]:
    """Unreceived purchase orders expected before the briefing date.

    Judged at the briefing date rather than today, so a past
    briefing names the orders that were already late that morning.
    """
    return [
        order
        for order in retail_orders.list_orders(conn)
        if order["status"] != "received"
        and order["expected_on"]
        and str(order["expected_on"]) < stamp
    ]


def unsigned_bookings(conn: sqlite3.Connection, stamp: str) -> list[Row]:
    """Live bookings on the day's departures without a signed waiver."""
    return [
        booking
        for booking in tour_bookings.list_bookings(conn, from_on=stamp, to_on=stamp)
        if booking["status"] in ("booked", "checked_in") and not booking["waiver_signed"]
    ]


def ratio_breaches(conn: sqlite3.Connection, stamp: str) -> list[Row]:
    """Kids rooms whose carer cover breaches the ratio that day."""
    rows = kids_reports.ratio(conn, as_of=stamp)["rows"]
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict) and row["breach"]]


def pools_without_check(conn: sqlite3.Connection, stamp: str) -> list[Row]:
    """Open pools whose latest water check that day is not in range.

    The spa summary rule, row by row: no check at all that day, or
    a latest check out of range, both leave the pool unchecked.
    """
    pools = []
    for room in spa_rooms.list_rooms(conn, kind="pool", status="open"):
        checks = spa_water.list_water_checks(
            conn, room_code=str(room["code"]), from_on=stamp, to_on=stamp
        )
        if not checks or not checks[-1]["in_range"]:
            pools.append(room)
    return pools


def unconfirmed_spa(conn: sqlite3.Connection, stamp: str) -> list[Row]:
    """Spa bookings starting that day still only booked, not confirmed."""
    return spa_bookings.list_bookings(conn, status="booked", from_on=stamp, to_on=stamp)


def overdue_service(conn: sqlite3.Connection) -> list[Row]:
    """Fleet service schedules at or past their meter interval."""
    return [row for row in fleet_service_completion.service_due(conn) if row["state"] == "overdue"]
