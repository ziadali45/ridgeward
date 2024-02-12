"""Briefing attention sources: one problem list per operational area.

Each source names its area, its problem rows for the briefing
date, the row key naming the item, and how the row reads as a
detail line, in the order a duty lead scans. The queries and
detail lines live in ``briefing_queries``;
composition -- header counts, readiness, and the quiet-morning
rule -- lives in ``briefing``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from ridgeward import (
    briefing_sources_round12,
    debrief_actions,
    debriefs,
    facility_contractors,
    facility_inspections,
    fatigue_flags,
    fleet_work,
    guest_access,
    guest_reports,
    k9_health,
    kids_incidents,
    lift_defects,
    lift_inspections,
    lift_register,
    parking_incidents,
    parking_lots,
    retail_products,
    school_workload,
    snow_service,
    snow_sources,
    standdowns,
    terrain_reports,
    tour_departures,
    wellness_trends,
    work_order_aging,
)
from ridgeward.briefing_queries import (
    Row,
    as_of_moment,
    closed_detail,
    closed_unexpectedly,
    fatigue_detail,
    inspection_detail,
    overdue_orders,
    overdue_service,
    pools_without_check,
    ratio_breaches,
    refused_detail,
    refused_gates,
    running_today,
    unconfirmed_spa,
    unsigned_bookings,
    vet_detail,
)

_Row = Row
_Detail = Callable[[_Row], str]
# One attention source: area label, its problem rows, the row key
# naming the item, and how the row reads as a detail line. Order is
# the order a duty lead scans: terrain first, then people, then plant.
_Source = tuple[str, list[_Row], str, _Detail]


def sources(conn: sqlite3.Connection, stamp: str) -> list[_Source]:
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
        (
            "wellness",
            fatigue_flags.fatigue_flags(conn, on_date=stamp),
            "member_code",
            fatigue_detail,
        ),
        (
            "wellness",
            standdowns.active_on(conn, on_date=stamp),
            "code",
            lambda o: f"{o['member_code']} stood down ({o['reason']}) until {o['ends_on']}",
        ),
        (
            "wellness",
            wellness_trends.missing_checkins(conn, on_date=stamp),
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
            work_order_aging.overdue_work_orders(conn, as_of=stamp),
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
        ("k9", k9_health.overdue_vet(conn, as_of=stamp), "dog_code", vet_detail),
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
            inspection_detail,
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
            school_workload.overdue(conn, as_of=as_of_moment(stamp)),
            "code",
            lambda rental: (
                f"rental of {rental['item_code']} to {rental['customer_name']} "
                f"overdue since {rental['due_at']}"
            ),
        ),
        ("ticketing", refused_gates(conn, stamp), "gate_code", refused_detail),
        (
            "events",
            running_today(conn, stamp),
            "code",
            lambda e: (
                f"{e['name']} running in zone {e['zone_code']} "
                f"({e['confirmed_entries']} confirmed, "
                f"{e['checked_in_entries']} checked in)"
            ),
        ),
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
        *briefing_sources_round12.round12_sources(conn, stamp),
    ]
