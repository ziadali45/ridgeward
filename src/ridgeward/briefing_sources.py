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

from ridgeward import (
    briefing_sources_guest,
    briefing_sources_round12,
    debrief_actions,
    debriefs,
    facility_contractors,
    facility_inspections,
    fatigue_flags,
    k9_health,
    lift_defects,
    lift_inspections,
    lift_register,
    school_workload,
    snow_service,
    snow_sources,
    standdowns,
    terrain_reports,
    wellness_trends,
    work_order_aging,
)
from ridgeward.briefing_queries import (
    Source,
    as_of_moment,
    fatigue_detail,
    inspection_detail,
    refused_detail,
    refused_gates,
    running_today,
    vet_detail,
)


def sources(conn: sqlite3.Connection, stamp: str) -> list[Source]:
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
        *briefing_sources_guest.guest_sources(conn, stamp),
        *briefing_sources_round12.round12_sources(conn, stamp),
    ]
