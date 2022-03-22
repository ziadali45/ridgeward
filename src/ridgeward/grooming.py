"""Trail grooming runs and weekly grooming plans.

A run grooms one trail zone with one machine and operator. Two runs
cannot be in progress on the same trail at once, a retired or
out-of-service machine cannot groom, and completing a run records the
passes and fuel actually used.
"""

from __future__ import annotations

import sqlite3

from ridgeward import fleet, members, records, vocab, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_stamp, now_utc, parse_datetime
from ridgeward.validation import (
    optional_choice,
    optional_int,
    optional_text,
    require_choice,
    require_code,
    require_int,
    require_text,
)

_RUN_SELECT = (
    "SELECT g.*, z.code AS zone_code, v.code AS vehicle_code, "
    "m.code AS operator_code FROM grooming_runs g "
    "JOIN zones z ON z.id = g.zone_id "
    "LEFT JOIN vehicles v ON v.id = g.vehicle_id "
    "LEFT JOIN members m ON m.id = g.operator_member_id "
)
_RUN_FIELDS = (
    "id",
    "code",
    "zone_code",
    "vehicle_code",
    "operator_code",
    "status",
    "pattern",
    "planned_start",
    "started_at",
    "ended_at",
    "pass_count",
    "fuel_litres_tenths",
    "notes",
)
_PLAN_FIELDS = ("id", "zone_code", "weekday", "target_time", "pattern", "priority", "active")


def get_run(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _RUN_SELECT + "WHERE g.code = ?", code, "grooming run", "grooming_run_not_found"
    )
    return records.row_dict(row, _RUN_FIELDS)


def create_run(
    store: Store,
    actor: str,
    *,
    code: str,
    zone_code: str,
    planned_start: str,
    vehicle_code: str | None = None,
    operator_code: str | None = None,
    pattern: str = "corduroy",
    notes: str = "",
) -> dict[str, object]:
    clean_code = require_code(code, "grooming run code")
    clean_pattern = require_choice(pattern, "pattern", vocab.GROOMING_PATTERNS)
    planned = parse_datetime(planned_start, "planned_start")
    clean_notes = optional_text(notes, "notes")
    stamp = now_stamp()
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        if zone["kind"] not in ("trail", "terrain_park", "bowl"):
            raise ValidationError(
                f"zone {zone['code']} is a {zone['kind']}; grooming needs a trail, "
                "terrain park, or bowl",
                code="zone_not_groomable",
            )
        vehicle_pk = None
        if vehicle_code:
            vehicle = fleet.get_vehicle(store.conn, vehicle_code)
            if vehicle["kind"] not in ("snowcat", "loader"):
                raise ValidationError(
                    f"vehicle {vehicle['code']} is a {vehicle['kind']}; grooming needs "
                    "a snowcat or loader",
                    code="vehicle_not_groomer",
                )
            vehicle_pk = records.record_id(vehicle)
        operator_pk = members.member_id(store.conn, operator_code) if operator_code else None
        records.ensure_code_available(
            store.conn,
            "grooming_runs",
            clean_code,
            label="grooming run",
            error_code="duplicate_grooming_run_code",
        )
        new_id = records.insert(
            store.conn,
            "INSERT INTO grooming_runs(code, zone_id, vehicle_id, operator_member_id, "
            "status, pattern, planned_start, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'planned', ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone["id"],
                vehicle_pk,
                operator_pk,
                clean_pattern,
                format_datetime(planned),
                clean_notes,
                stamp,
                stamp,
            ),
        )
        store.audit(
            actor, "create", "grooming_run", new_id, {"code": clean_code, "zone": zone_code}
        )
    return get_run(store.conn, clean_code)


def advance_run(
    store: Store,
    actor: str,
    code: str,
    status: str,
    *,
    at: str | None = None,
    pass_count: int | None = None,
    fuel_litres_tenths: int | None = None,
) -> dict[str, object]:
    clean_status = require_choice(status, "status", vocab.GROOMING_STATUSES)
    when = parse_datetime(at, "at") if at else now_utc()
    clean_passes = optional_int(pass_count, "pass_count", minimum=1, maximum=100)
    clean_fuel = optional_int(fuel_litres_tenths, "fuel_litres_tenths", minimum=0, maximum=100_000)
    if clean_status == "completed" and clean_passes is None:
        raise ValidationError(
            "completing a grooming run needs the pass_count actually made",
            code="pass_count_required",
        )
    with store.write_transaction():
        run = get_run(store.conn, code)
        records.require_transition(
            vocab.GROOMING_TRANSITIONS, str(run["status"]), clean_status, "grooming run", code
        )
        if clean_status == "in_progress":
            clash = store.conn.execute(
                "SELECT g.code FROM grooming_runs g JOIN zones z ON z.id = g.zone_id "
                "WHERE z.code = ? AND g.status = 'in_progress' AND g.id != ?",
                (run["zone_code"], run["id"]),
            ).fetchone()
            if clash is not None:
                raise ConflictError(
                    f"run {clash['code']} is already grooming {run['zone_code']}",
                    code="grooming_overlap",
                )
            if run["vehicle_code"]:
                vehicle = fleet.get_vehicle(store.conn, str(run["vehicle_code"]))
                if vehicle["status"] != "in_service":
                    raise ConflictError(
                        f"vehicle {vehicle['code']} is {vehicle['status']}, not in service",
                        code="vehicle_not_in_service",
                    )
            store.conn.execute(
                "UPDATE grooming_runs SET status = ?, started_at = ?, updated_at = ? WHERE id = ?",
                (clean_status, format_datetime(when), now_stamp(), run["id"]),
            )
        elif clean_status == "completed":
            started = run["started_at"]
            if started and format_datetime(when) <= str(started):
                raise ValidationError(
                    "completion time must be after the run started", code="grooming_window_invalid"
                )
            store.conn.execute(
                "UPDATE grooming_runs SET status = ?, ended_at = ?, pass_count = ?, "
                "fuel_litres_tenths = ?, updated_at = ? WHERE id = ?",
                (
                    clean_status,
                    format_datetime(when),
                    clean_passes,
                    clean_fuel,
                    now_stamp(),
                    run["id"],
                ),
            )
        else:
            store.conn.execute(
                "UPDATE grooming_runs SET status = ?, updated_at = ? WHERE id = ?",
                (clean_status, now_stamp(), run["id"]),
            )
        store.audit(
            actor,
            "status",
            "grooming_run",
            records.record_id(run),
            {"code": run["code"], "from": run["status"], "to": clean_status},
        )
    return get_run(store.conn, code)


def list_runs(
    conn: sqlite3.Connection, *, zone_code: str | None = None, status: str | None = None
) -> list[dict[str, object]]:
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    clean_status = optional_choice(status, "status", vocab.GROOMING_STATUSES)
    return records.list_rows(
        conn,
        _RUN_SELECT + "WHERE (? IS NULL OR g.zone_id = ?) AND (? IS NULL OR g.status = ?) "
        "ORDER BY g.planned_start DESC, g.code",
        (zone_pk, zone_pk, clean_status, clean_status),
        _RUN_FIELDS,
    )


def set_plan(
    store: Store,
    actor: str,
    *,
    zone_code: str,
    weekday: str,
    target_time: str,
    pattern: str = "corduroy",
    priority: int = 3,
) -> dict[str, object]:
    clean_weekday = require_choice(weekday, "weekday", vocab.WEEKDAYS)
    clean_pattern = require_choice(pattern, "pattern", vocab.GROOMING_PATTERNS)
    clean_priority = require_int(priority, "priority", minimum=1, maximum=5)
    clean_time = require_text(target_time, "target_time", max_length=5)
    parts = clean_time.split(":")
    if (
        len(parts) != 2
        or not all(part.isdigit() and len(part) == 2 for part in parts)
        or int(parts[0]) > 23
        or int(parts[1]) > 59
    ):
        raise ValidationError(
            f"target_time must be HH:MM, got {target_time!r}", code="invalid_time"
        )
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        new_id = records.insert(
            store.conn,
            "INSERT INTO grooming_plans(zone_id, weekday, target_time, pattern, priority, "
            "active, created_at) VALUES (?, ?, ?, ?, ?, 1, ?) "
            "ON CONFLICT(zone_id, weekday) DO UPDATE SET target_time = excluded.target_time, "
            "pattern = excluded.pattern, priority = excluded.priority, active = 1",
            (zone["id"], clean_weekday, clean_time, clean_pattern, clean_priority, now_stamp()),
        )
        store.audit(
            actor,
            "grooming_plan",
            "zone",
            records.record_id(zone),
            {"zone": zone["code"], "weekday": clean_weekday, "plan_id": new_id},
        )
    row = store.conn.execute(
        "SELECT p.*, z.code AS zone_code FROM grooming_plans p "
        "JOIN zones z ON z.id = p.zone_id WHERE p.zone_id = ? AND p.weekday = ?",
        (zone["id"], clean_weekday),
    ).fetchone()
    return records.row_dict(row, _PLAN_FIELDS)


def list_plans(conn: sqlite3.Connection, *, weekday: str | None = None) -> list[dict[str, object]]:
    clean_weekday = optional_choice(weekday, "weekday", vocab.WEEKDAYS)
    return records.list_rows(
        conn,
        "SELECT p.*, z.code AS zone_code FROM grooming_plans p "
        "JOIN zones z ON z.id = p.zone_id "
        "WHERE p.active = 1 AND (? IS NULL OR p.weekday = ?) "
        "ORDER BY p.priority, p.target_time, z.code",
        (clean_weekday, clean_weekday),
        _PLAN_FIELDS,
    )


def grooming_summary(conn: sqlite3.Connection) -> dict[str, object]:
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM grooming_runs GROUP BY status"
    ).fetchall()
    totals = conn.execute(
        "SELECT COALESCE(SUM(pass_count), 0) AS passes, "
        "COALESCE(SUM(fuel_litres_tenths), 0) AS fuel FROM grooming_runs "
        "WHERE status = 'completed'"
    ).fetchone()
    ungroomed = conn.execute(
        "SELECT z.code FROM zones z WHERE z.kind = 'trail' AND z.status = 'open' "
        "AND NOT EXISTS (SELECT 1 FROM grooming_runs g WHERE g.zone_id = z.id "
        "AND g.status = 'completed' AND g.ended_at >= datetime('now', '-2 days')) "
        "ORDER BY z.code"
    ).fetchall()
    return {
        "runs_by_status": {row["status"]: row["n"] for row in by_status},
        "completed_passes": totals["passes"],
        "completed_fuel_litres_tenths": totals["fuel"],
        "open_trails_not_groomed_48h": [row["code"] for row in ungroomed],
    }
