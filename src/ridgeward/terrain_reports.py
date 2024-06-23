"""Terrain summary counts, split from per-zone readiness.

The summary is the register-wide rollup -- segments, features,
repairs, and overdue work -- while ``terrain_readiness`` answers
the per-zone morning question and is re-exported here.
"""

from __future__ import annotations

import sqlite3

from ridgeward import timeutil
from ridgeward.terrain_boundary_checks import overdue_checks
from ridgeward.terrain_common import as_of_date, grouped_counts
from ridgeward.terrain_inspections import inspections_due
from ridgeward.terrain_readiness import readiness
from ridgeward.terrain_repairs import list_repairs

__all__ = [
    "readiness",
    "summary",
]


def summary(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    when = as_of_date(as_of)
    stamp = timeutil.format_date(when)
    overdue_repairs = list_repairs(conn, overdue_only=True, as_of=stamp)
    return {
        "as_of": stamp,
        "segments_by_status": grouped_counts(
            conn, "SELECT status, COUNT(*) FROM boundary_segments GROUP BY status"
        ),
        "segments_by_kind": grouped_counts(
            conn, "SELECT kind, COUNT(*) FROM boundary_segments GROUP BY kind"
        ),
        "boundary_length_m": int(
            conn.execute(
                "SELECT COALESCE(SUM(length_m), 0) FROM boundary_segments WHERE status != 'closed'"
            ).fetchone()[0]
        ),
        "features_by_status": grouped_counts(
            conn, "SELECT status, COUNT(*) FROM terrain_features GROUP BY status"
        ),
        "features_by_kind": grouped_counts(
            conn, "SELECT kind, COUNT(*) FROM terrain_features GROUP BY kind"
        ),
        "open_repairs_by_priority": grouped_counts(
            conn,
            "SELECT priority, COUNT(*) FROM boundary_repairs "
            "WHERE status IN ('open', 'in_progress') GROUP BY priority",
        ),
        "closures_by_status": grouped_counts(
            conn, "SELECT status, COUNT(*) FROM feature_closures GROUP BY status"
        ),
        "segments_ok_length_m": int(
            conn.execute(
                "SELECT COALESCE(SUM(length_m), 0) FROM boundary_segments WHERE status = 'ok'"
            ).fetchone()[0]
        ),
        "features_open": int(
            conn.execute("SELECT COUNT(*) FROM terrain_features WHERE status = 'open'").fetchone()[
                0
            ]
        ),
        "unassigned_open_repairs": int(
            conn.execute(
                "SELECT COUNT(*) FROM boundary_repairs "
                "WHERE status IN ('open', 'in_progress') "
                "AND assigned_member_id IS NULL"
            ).fetchone()[0]
        ),
        "checks_last_7d": int(
            conn.execute(
                "SELECT COUNT(*) FROM boundary_checks "
                "WHERE date(checked_at) > date(?, '-7 days') "
                "AND date(checked_at) <= ?",
                (stamp, stamp),
            ).fetchone()[0]
        ),
        "inspections_last_7d": int(
            conn.execute(
                "SELECT COUNT(*) FROM feature_inspections "
                "WHERE date(inspected_at) > date(?, '-7 days') "
                "AND date(inspected_at) <= ?",
                (stamp, stamp),
            ).fetchone()[0]
        ),
        "boundary_length_by_kind_m": {
            str(row[0]): int(row[1])
            for row in conn.execute(
                "SELECT kind, SUM(length_m) FROM boundary_segments "
                "WHERE status != 'closed' GROUP BY kind"
            ).fetchall()
        },
        "zones_without_segments": [
            str(row[0])
            for row in conn.execute(
                "SELECT z.code FROM zones z WHERE NOT EXISTS "
                "(SELECT 1 FROM boundary_segments s WHERE s.zone_id = z.id) "
                "ORDER BY z.code"
            ).fetchall()
        ],
        "park_zones_without_features": [
            str(row[0])
            for row in conn.execute(
                "SELECT z.code FROM zones z WHERE z.kind = 'terrain_park' "
                "AND NOT EXISTS "
                "(SELECT 1 FROM terrain_features f WHERE f.zone_id = z.id) "
                "ORDER BY z.code"
            ).fetchall()
        ],
        "overdue_checks": len(overdue_checks(conn, as_of=stamp)),
        "overdue_inspections": len(inspections_due(conn, as_of=stamp)),
        "overdue_repairs": len(overdue_repairs),
    }
