"""Morning briefing: one attention list across every operational area.

Each area already knows how to report its own overdue and flagged
work. The briefing is the composition a duty lead reads first: the
terrain sweep, overdue debrief actions, fatigue flags, active
stand-downs, readiness counts, and the trailing error-journal total,
flattened into one ordered attention list with the dashboard counts
attached for context. An empty attention list is the only quiet
morning; the handler answers negative whenever it is not empty.
"""

from __future__ import annotations

import sqlite3

from ridgeward import (
    debrief_actions,
    debriefs,
    error_journal,
    fatigue,
    readiness,
    reports,
    standdowns,
    terrain_reports,
    timeutil,
    wellness,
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
)


def _attention(area: str, item: str, detail: str) -> dict[str, object]:
    return {"area": area, "item": item, "detail": detail}


def morning_briefing(conn: sqlite3.Connection, *, on_date: str | None = None) -> dict[str, object]:
    """Compose the briefing for one date (default: today, UTC)."""
    day = fatigue.report_day(on_date)
    stamp = timeutil.format_date(day)
    attention: list[dict[str, object]] = []

    for entry in terrain_reports.sweep(conn, as_of=stamp):
        attention.append(
            _attention(
                "terrain",
                str(entry.get("code", "")),
                str(entry.get("detail", entry.get("kind", "overdue"))),
            )
        )
    for action in debrief_actions.list_actions(conn, overdue_only=True, as_of=stamp):
        attention.append(
            _attention(
                "debrief",
                str(action["code"]),
                f"action overdue by {action['days_overdue']}d "
                f"(owner {action['owner_code']}, due {action['due_on']})",
            )
        )
    for debrief in debriefs.list_debriefs(conn, overdue_only=True, as_of=stamp):
        attention.append(
            _attention(
                "debrief",
                str(debrief["code"]),
                f"debrief of {debrief['incident_code']} scheduled "
                f"{debrief['scheduled_at']} still not held",
            )
        )
    for flag in fatigue.fatigue_flags(conn, on_date=stamp):
        reasons = flag["reasons"]
        names = (
            ", ".join(str(reason["reason"]) for reason in reasons)
            if isinstance(reasons, list)
            else "flagged"
        )
        attention.append(_attention("wellness", str(flag["member_code"]), f"fatigue flag: {names}"))
    for order in standdowns.active_on(conn, on_date=stamp):
        attention.append(
            _attention(
                "wellness",
                str(order["code"]),
                f"{order['member_code']} stood down ({order['reason']}) until {order['ends_on']}",
            )
        )

    for missing in wellness.missing_checkins(conn, on_date=stamp):
        attention.append(
            _attention(
                "wellness",
                str(missing["member_code"]),
                f"rostered on {missing['shift_codes']} with no check-in",
            )
        )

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
