"""Briefing attention sources for guest-facing areas.

Split from ``briefing_sources``: guest, parking, retail, tour,
kids, spa, and fleet problem lists, in duty-lead scan order.
Patrol, wellness, snowmaking, facilities, lifts, school, and
events sources stay in ``briefing_sources``.
"""

from __future__ import annotations

import sqlite3

from ridgeward import (
    fleet_work,
    guest_access,
    guest_reports,
    kids_incidents,
    parking_incidents,
    parking_lots,
    retail_products,
    tour_departures,
)
from ridgeward.briefing_queries import (
    Source,
    as_of_moment,
    closed_detail,
    closed_unexpectedly,
    overdue_orders,
    overdue_service,
    pools_without_check,
    ratio_breaches,
    unconfirmed_spa,
    unsigned_bookings,
)


def guest_sources(conn: sqlite3.Connection, stamp: str) -> list[Source]:
    return [
        (
            "guest",
            guest_reports.sla_report(conn, as_of=as_of_moment(stamp)),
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
        ("dining", closed_unexpectedly(conn), "code", closed_detail),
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
            overdue_orders(conn, stamp),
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
            unsigned_bookings(conn, stamp),
            "code",
            lambda b: (
                f"{b['guest_name']} party of {b['party_size']} on "
                f"{b['departure_code']} has no signed waiver"
            ),
        ),
        (
            "kids",
            ratio_breaches(conn, stamp),
            "room_code",
            lambda r: (
                f"{r['present']} children present and {r['enrolled']} enrolled "
                f"with {r['carers_present']} carers ({r['leads_present']} leads) "
                f"breaches the {r['age_band']} ratio"
            ),
        ),
        (
            "kids",
            kids_incidents.list_incidents(conn, unnotified_only=True, from_on=stamp, to_on=stamp),
            "code",
            lambda i: (
                f"{i['severity']} {i['kind']} for {i['child_name']} in "
                f"{i['room_code']} at {i['occurred_at']} with the parent not notified"
            ),
        ),
        (
            "spa",
            pools_without_check(conn, stamp),
            "code",
            lambda r: f"{r['name']} is open without an in-range water check today",
        ),
        (
            "spa",
            unconfirmed_spa(conn, stamp),
            "code",
            lambda b: (
                f"{b['guest_name']} party of {b['party_size']} in {b['room_code']} "
                f"at {b['starts_at']} is booked but not confirmed"
            ),
        ),
        (
            "fleet",
            overdue_service(conn),
            "code",
            lambda s: (
                f"{s['kind']} service for {s['vehicle_code']} is overdue "
                f"(remaining hours {s['remaining_hours']}, km {s['remaining_km']})"
            ),
        ),
        (
            "fleet",
            fleet_work.list_work_orders(conn, status="open", priority="critical"),
            "code",
            lambda w: (
                f"critical work order on {w['vehicle_code']} since {w['opened_on']}: {w['fault']}"
            ),
        ),
    ]
