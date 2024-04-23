"""Terrain sweep: zones needing attention, worst first.

Split from terrain_reports: summary and per-zone readiness
stay there; the sweep lists what is blocking opening so
the morning check has one ordered answer.
"""

from __future__ import annotations

import sqlite3

from ridgeward import (
    terrain_boundary_checks,
    terrain_common,
    terrain_inspections,
    terrain_repairs,
    timeutil,
)


def sweep(conn: sqlite3.Connection, *, as_of: str | None = None) -> list[dict[str, object]]:
    """The morning work list: everything overdue, worst first.

    Open critical repairs lead, then overdue boundary checks, overdue
    feature inspections, and other overdue repairs; inside each band
    the longest-overdue item comes first. An empty sweep is the only
    quiet morning, so the handler answers negative when it is not.
    """
    when = terrain_common.as_of_date(as_of)
    stamp = timeutil.format_date(when)
    items: list[dict[str, object]] = []
    for repair in terrain_repairs.list_repairs(conn, as_of=stamp):
        if repair["status"] not in ("open", "in_progress"):
            continue
        if repair["priority"] == "critical":
            band = 0
        elif repair["overdue"]:
            band = 3
        else:
            continue
        items.append(
            {
                "band": band,
                "kind": "repair",
                "code": repair["code"],
                "zone_code": repair["zone_code"],
                "detail": f"{repair['priority']} repair on {repair['segment_code']}",
                "overdue_days": repair["overdue_days"],
                "due_on": repair["due_on"],
            }
        )
    for segment in terrain_boundary_checks.overdue_checks(conn, as_of=stamp):
        items.append(
            {
                "band": 1,
                "kind": "boundary_check",
                "code": segment["code"],
                "zone_code": segment["zone_code"],
                "detail": f"{segment['kind']} segment {segment['status']}",
                "overdue_days": segment["overdue_days"],
                "due_on": segment["next_due_on"],
            }
        )
    for feature in terrain_inspections.inspections_due(conn, as_of=stamp):
        items.append(
            {
                "band": 2,
                "kind": "feature_inspection",
                "code": feature["code"],
                "zone_code": feature["zone_code"],
                "detail": f"{feature['kind']} feature {feature['status']}",
                "overdue_days": feature["overdue_days"],
                "due_on": feature["next_inspection_due_on"],
            }
        )
    items.sort(
        key=lambda item: (
            int(str(item["band"])),
            -int(str(item["overdue_days"])),
            str(item["code"]),
        )
    )
    for item in items:
        del item["band"]
    return items
