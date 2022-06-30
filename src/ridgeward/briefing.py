"""Morning briefing: one attention list across every operational area.

Each area already knows how to report its own overdue and flagged
work. The briefing is the composition a duty lead reads first: the
terrain sweep, overdue debrief actions, fatigue flags, active
stand-downs, low snowmaking sources and overdue gun service,
overdue facility work and inspections, expired contractor
insurance, overdue vet visits, readiness counts, and the trailing
error-journal total,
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
    error_journal,
    facility_contractors,
    facility_inspections,
    fatigue,
    k9_health,
    readiness,
    reports,
    snow_service,
    snow_sources,
    standdowns,
    terrain_reports,
    timeutil,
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


def _sources(conn: sqlite3.Connection, stamp: str) -> list[_Source]:
    expired = [
        contractor
        for contractor in facility_contractors.list_contractors(conn)
        if contractor["status"] == "active" and contractor["insurance_expired"]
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
