"""Tour departure manifest aggregates and shared SQL fragments.

Live means booked or checked in: cancelled and no-show parties
hold no seats and sign no waivers that matter. Every view and
report that counts guests, unsigned waivers, or outstanding kit
states the arithmetic once, here.
"""

from __future__ import annotations

from ridgeward import records


def manifest(conn: records.Connection, departure_pk: int) -> dict[str, int]:
    """Live manifest aggregates for one departure, in one query.

    Live means booked or checked in: cancelled and no-show parties
    hold no seats, sign no waivers that matter, and are owed no
    refund when the departure itself cancels.
    """
    row = conn.execute(
        "SELECT COUNT(*) AS live_bookings, "
        "COALESCE(SUM(party_size), 0) AS live_guests, "
        "COALESCE(SUM(CASE WHEN status = 'checked_in' THEN party_size ELSE 0 END), 0) "
        "AS checked_in_guests, "
        "COALESCE(SUM(CASE WHEN status = 'booked' THEN party_size ELSE 0 END), 0) "
        "AS booked_guests, "
        "COALESCE(SUM(CASE WHEN waiver_signed = 0 THEN 1 ELSE 0 END), 0) "
        "AS unsigned_bookings, "
        "COALESCE(SUM(total_cents), 0) AS live_total_cents "
        "FROM tour_bookings WHERE departure_id = ? AND status IN ('booked', 'checked_in')",
        (departure_pk,),
    ).fetchone()
    keys_text = "live_bookings live_guests checked_in_guests booked_guests unsigned_bookings"
    keys = f"{keys_text} live_total_cents".split()
    return {key: int(row[key]) for key in keys}


EQUIPMENT_OUTSTANDING = (
    "(e.beacon_issued + e.shovel_issued + e.probe_issued "
    "- e.beacon_returned - e.shovel_returned - e.probe_returned "
    "- e.beacon_lost - e.shovel_lost - e.probe_lost)"
)


def guests_subquery(alias: str, condition: str) -> str:
    """Party-size sum over one departure's bookings matching a rule.

    The alias and condition are literal fragments from call sites
    in the tour modules, never user input; values stay bound.
    """
    return (
        "(SELECT COALESCE(SUM(b.party_size), 0) FROM tour_bookings b "
        f"WHERE b.departure_id = {alias}.id AND {condition})"
    )


def unsigned_subquery(alias: str) -> str:
    """Live bookings without a signed waiver on one departure."""
    return (
        "(SELECT COUNT(*) FROM tour_bookings b "
        f"WHERE b.departure_id = {alias}.id "
        "AND b.status IN ('booked', 'checked_in') AND b.waiver_signed = 0)"
    )
