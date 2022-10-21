"""Morning briefing: one attention list across every operational area.

Each area already knows how to report its own overdue and flagged
work. The briefing is the composition a duty lead reads first: the
terrain sweep, overdue debrief actions, fatigue flags, active
stand-downs, low snowmaking sources and overdue gun service,
overdue facility work and inspections, expired contractor
insurance, overdue vet visits, lifts held in maintenance or closed
with their inspection state and open critical defects, overdue
rentals, refused gate scans, full parking lots and open lot
incidents, low retail stock and overdue purchase orders, tour
departures on weather hold and live bookings without a signed
waiver, readiness counts, and the trailing error-journal total,
flattened into one ordered attention list with the dashboard counts
attached for context. An empty attention list is the only quiet
morning; the handler answers negative whenever it is not empty.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ridgeward import (
    debrief_actions,
    debriefs,
    dining_venues,
    error_journal,
    event_register,
    facility_contractors,
    facility_inspections,
    fatigue,
    guest_access,
    guest_reports,
    k9_health,
    lift_defects,
    lift_inspections,
    lift_register,
    parking_incidents,
    parking_lots,
    readiness,
    reports,
    retail_orders,
    retail_products,
    school_reports,
    snow_service,
    snow_sources,
    standdowns,
    terrain_reports,
    ticket_reports,
    timeutil,
    tour_bookings,
    tour_departures,
    wellness,
    work_orders,
)

# Dashboard keys worth repeating in the briefing header. The full
# dashboard stays one command away; these are the counts a lead
# scans before opening any area report.
_HEADER_KEYS = (
    "active_members",
    "open_zones",
    "closed_zones",
    "open_incidents",
    "equipment_overdue",
    "expired_certifications",
    "forecast_stale_regions",
    "segments_needs_repair",
    "segment_checks_overdue",
    "debrief_actions_overdue",
    "standdowns_active",
    "wellness_flags_today",
    "snow_guns_running",
    "snow_sources_low",
    "facilities_closed",
    "work_orders_overdue",
    "dogs_operational",
    "k9_deployments_open",
    "lifts_operating",
    "lifts_maintenance",
    "lifts_closed",
    "lift_defects_critical_open",
    "instructors_active",
    "bookings_today",
    "rentals_overdue",
    "passes_active",
    "scans_refused_today",
    "events_open",
    "events_running",
    "venues_open",
    "tabs_open",
    "lost_items_unclaimed",
    "complaints_open",
    "sla_overdue",
    "lots_full",
    "vehicles_inside",
    "parking_incidents_open",
    "shops_open",
    "low_stock_products",
    "retail_orders_overdue",
    "tour_departures_today",
    "tour_weather_holds_today",
    "tour_unsigned_bookings_today",
)


_Row = dict[str, object]
_Detail = Callable[[_Row], str]
# One attention source: area label, its problem rows, the row key
# naming the item, and how the row reads as a detail line. Order is
# the order a duty lead scans: terrain first, then people, then plant.
_Source = tuple[str, list[_Row], str, _Detail]


def _fatigue_detail(flag: _Row) -> str:
    reasons = flag["reasons"]
    names = (
        ", ".join(str(reason["reason"]) for reason in reasons)
        if isinstance(reasons, list)
        else "flagged"
    )
    return f"fatigue flag: {names}"


def _vet_detail(dog: _Row) -> str:
    if dog["reason"] == "never_seen":
        return "no vet visit on record"
    return f"vet visit overdue since {dog['due_on']}"


def _inspection_detail(entry: _Row) -> str:
    if entry["inspection_state"] == "overdue":
        return (
            f"lift inspection overdue by {entry['inspection_overdue_days']}d "
            f"(due {entry['inspection_next_due_on']})"
        )
    if entry["inspection_state"] == "failed":
        return f"latest lift inspection failed on {entry['last_inspection_on']}"
    return "no lift inspection on record"


def _as_of_moment(stamp: str) -> str:
    """Moment time-granular sources are judged at for one date.

    Today means now, so a rental or SLA deadline later today is not
    yet overdue; any other date is judged at its end, matching the
    date-granular sources beside it.
    """
    now = timeutil.now_stamp()
    return now if stamp == now[:10] else f"{stamp}T23:59:59"


def _refused_gates(conn: sqlite3.Connection, stamp: str) -> list[_Row]:
    gates = ticket_reports.gate_report(conn, from_on=stamp, to_on=stamp)["gates"]
    if not isinstance(gates, list):
        return []
    return [gate for gate in gates if isinstance(gate, dict) and int(str(gate["refused"])) > 0]


def _refused_detail(gate: _Row) -> str:
    reasons = gate["refusal_reasons"]
    named = (
        ", ".join(f"{reason}: {count}" for reason, count in sorted(reasons.items()))
        if isinstance(reasons, dict)
        else "refused"
    )
    noun = "scan" if gate["refused"] == 1 else "scans"
    return f"{gate['refused']} refused {noun} today in zone {gate['zone_code']} ({named})"


def _running_today(conn: sqlite3.Connection, stamp: str) -> list[_Row]:
    """Events running across the briefing date, multi-day included."""
    return [
        event
        for event in event_register.list_events(conn, status="running")
        if str(event["starts_at"])[:10] <= stamp <= str(event["ends_at"])[:10]
    ]


def _closed_unexpectedly(conn: sqlite3.Connection) -> list[_Row]:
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


def _closed_detail(venue: _Row) -> str:
    return (
        f"{venue['name']} is closed with {venue['live_reservations']} "
        f"live reservations and {venue['open_tabs']} open tabs"
    )


def _overdue_orders(conn: sqlite3.Connection, stamp: str) -> list[_Row]:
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


def _unsigned_bookings(conn: sqlite3.Connection, stamp: str) -> list[_Row]:
    """Live bookings on the day's departures without a signed waiver."""
    return [
        booking
        for booking in tour_bookings.list_bookings(conn, from_on=stamp, to_on=stamp)
        if booking["status"] in ("booked", "checked_in") and not booking["waiver_signed"]
    ]


def _sources(conn: sqlite3.Connection, stamp: str) -> list[_Source]:
    expired = facility_contractors.expired_insurance(conn, as_of=stamp)
    lifts_down = [
        lift
        for lift in lift_register.list_lifts(conn, as_of=stamp)
        if lift["status"] in ("maintenance", "closed")
    ]
    return [
        (
            "terrain",
            terrain_reports.sweep(conn, as_of=stamp),
            "code",
            lambda e: str(e.get("detail", e.get("kind", "overdue"))),
        ),
        (
            "debrief",
            debrief_actions.list_actions(conn, overdue_only=True, as_of=stamp),
            "code",
            lambda a: (
                f"action overdue by {a['days_overdue']}d "
                f"(owner {a['owner_code']}, due {a['due_on']})"
            ),
        ),
        (
            "debrief",
            debriefs.list_debriefs(conn, overdue_only=True, as_of=stamp),
            "code",
            lambda d: (
                f"debrief of {d['incident_code']} scheduled {d['scheduled_at']} still not held"
            ),
        ),
        ("wellness", fatigue.fatigue_flags(conn, on_date=stamp), "member_code", _fatigue_detail),
        (
            "wellness",
            standdowns.active_on(conn, on_date=stamp),
            "code",
            lambda o: f"{o['member_code']} stood down ({o['reason']}) until {o['ends_on']}",
        ),
        (
            "wellness",
            wellness.missing_checkins(conn, on_date=stamp),
            "member_code",
            lambda m: f"rostered on {m['shift_codes']} with no check-in",
        ),
        (
            "snowmaking",
            snow_sources.list_sources(conn, low_only=True),
            "code",
            lambda s: f"water source low at {s['level_litres']} of {s['capacity_litres']} litres",
        ),
        (
            "snowmaking",
            snow_service.overdue_service(conn, as_of=stamp),
            "code",
            lambda t: f"gun service for {t['gun_code']} overdue since {t['due_on']}",
        ),
        (
            "facilities",
            work_orders.overdue_work_orders(conn, as_of=stamp),
            "code",
            lambda o: f"work order at {o['facility_code']} overdue since {o['due_on']}",
        ),
        (
            "facilities",
            facility_inspections.overdue_inspections(conn, as_of=stamp),
            "facility_code",
            lambda i: (
                f"{i.get('kind', 'facility')} inspection overdue since {i.get('next_due_on', '')}"
            ),
        ),
        (
            "facilities",
            expired,
            "code",
            lambda c: f"contractor insurance expired {c['insurance_expires_on']}",
        ),
        ("k9", k9_health.overdue_vet(conn, as_of=stamp), "dog_code", _vet_detail),
        (
            "lifts",
            lifts_down,
            "code",
            lambda lift: f"{lift['name']} is {lift['status']} in zone {lift['zone_code']}",
        ),
        (
            "lifts",
            lift_inspections.inspections_due(conn, as_of=stamp),
            "lift_code",
            _inspection_detail,
        ),
        (
            "lifts",
            lift_defects.list_defects(conn, severity="critical", open_only=True),
            "code",
            lambda defect: (
                f"critical defect on {defect['lift_code']} {defect['status']} "
                f"since {defect['reported_at']}: {defect['title']}"
            ),
        ),
        (
            "school",
            school_reports.overdue(conn, as_of=_as_of_moment(stamp)),
            "code",
            lambda rental: (
                f"rental of {rental['item_code']} to {rental['customer_name']} "
                f"overdue since {rental['due_at']}"
            ),
        ),
        ("ticketing", _refused_gates(conn, stamp), "gate_code", _refused_detail),
        (
            "events",
            _running_today(conn, stamp),
            "code",
            lambda e: (
                f"{e['name']} running in zone {e['zone_code']} "
                f"({e['confirmed_entries']} confirmed, "
                f"{e['checked_in_entries']} checked in)"
            ),
        ),
        (
            "guest",
            guest_reports.sla_report(conn, as_of=_as_of_moment(stamp)),
            "code",
            lambda f: (
                f"{f['kind']} {f['severity']} past its {f['breach']} SLA "
                f"(response due {f['response_due_at']}, "
                f"resolution due {f['resolution_due_at']})"
            ),
        ),
        (
            "guest",
            guest_reports.retention_report(conn, as_of=stamp),
            "code",
            lambda i: (
                f"{i['kind']} in {i['storage_location']} at retention "
                f"since {i['retention_until']} "
                f"({i['days_past_retention']}d past)"
            ),
        ),
        (
            "guest",
            guest_access.list_requests(conn, unassigned_only=True, from_on=stamp),
            "code",
            lambda r: (
                f"{r['kind']} for {r['guest_name']} starts {r['starts_at']} with no guide assigned"
            ),
        ),
        ("dining", _closed_unexpectedly(conn), "code", _closed_detail),
        (
            "parking",
            parking_lots.list_lots(conn, full_only=True),
            "code",
            lambda lot: (
                f"{lot['name']} is full at {lot['occupancy']} of "
                f"{lot['capacity']} spaces in zone {lot['zone_code']}"
            ),
        ),
        (
            "parking",
            parking_incidents.list_incidents(conn, status="open"),
            "code",
            lambda i: (
                f"{i['kind']} ({i['severity']}) at {i['lot_code']} "
                f"since {i['occurred_at']}: {i['description']}"
            ),
        ),
        (
            "retail",
            retail_products.list_products(conn, low_only=True),
            "code",
            lambda p: (
                f"{p['name']} at {p['shop_code']} holds {p['stock_units']} "
                f"units, {p['shortfall_units']} short of its reorder "
                f"point {p['reorder_point']}"
            ),
        ),
        (
            "retail",
            _overdue_orders(conn, stamp),
            "code",
            lambda o: (
                f"purchase order for {o['shop_code']} from "
                f"{o['supplier_code']} expected {o['expected_on']} with "
                f"{o['units_outstanding']} units outstanding"
            ),
        ),
        (
            "tour",
            tour_departures.list_departures(
                conn, status="weather_hold", from_on=stamp, to_on=stamp
            ),
            "code",
            lambda d: (
                f"{d['product_name']} departing {d['starts_at']} is on "
                f"weather hold with {d['live_guests']} guests booked"
            ),
        ),
        (
            "tour",
            _unsigned_bookings(conn, stamp),
            "code",
            lambda b: (
                f"{b['guest_name']} party of {b['party_size']} on "
                f"{b['departure_code']} has no signed waiver"
            ),
        ),
    ]


def morning_briefing(conn: sqlite3.Connection, *, on_date: str | None = None) -> dict[str, object]:
    """Compose the briefing for one date (default: today, UTC)."""
    day = fatigue.report_day(on_date)
    stamp = timeutil.format_date(day)
    attention = [
        {"area": area, "item": str(row.get(item_key, "")), "detail": detail(row)}
        for area, rows, item_key, detail in _sources(conn, stamp)
        for row in rows
    ]
    board = reports.dashboard(conn)
    errors = error_journal.summary(conn, days=7)
    readiness_counts = readiness.readiness_report(conn, on_date=stamp)["counts"]
    return {
        "on_date": stamp,
        "attention_count": len(attention),
        "attention": attention,
        "header": {key: board.get(key, 0) for key in _HEADER_KEYS},
        "readiness_counts": readiness_counts,
        "error_events_7d": errors["total"],
        "quiet": not attention,
    }
