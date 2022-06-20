"""Snow guns: the register, manual status moves, and corrections.

A gun's running status is earned by a started production run and
released by completing or cancelling that run, so the manual status
command only moves a gun between ready, maintenance, and retired.
Retired is terminal and freezes corrections. A gun cannot return
from maintenance to ready while a critical service task is open.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, snowmaking_common, timeutil, validation, vocab_snowmaking, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_GUN_SELECT = (
    "SELECT g.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM snow_runs r WHERE r.gun_id = g.id) AS runs_total, "
    "(SELECT COUNT(*) FROM snow_runs r WHERE r.gun_id = g.id "
    "AND r.status = 'completed') AS completed_runs, "
    "(SELECT COALESCE(SUM(r.water_litres), 0) FROM snow_runs r "
    "WHERE r.gun_id = g.id AND r.status = 'completed') AS total_water_litres, "
    "(SELECT COALESCE(SUM(r.energy_kwh_x10), 0) FROM snow_runs r "
    "WHERE r.gun_id = g.id AND r.status = 'completed') AS total_energy_kwh_x10, "
    "(SELECT COALESCE(SUM(r.snow_depth_cm), 0) FROM snow_runs r "
    "WHERE r.gun_id = g.id AND r.status = 'completed') AS total_snow_depth_cm, "
    "(SELECT COUNT(*) FROM snow_service_tasks t WHERE t.gun_id = g.id "
    "AND t.status IN ('open', 'in_progress')) AS open_service_tasks, "
    "(SELECT COUNT(*) FROM snow_service_tasks t WHERE t.gun_id = g.id "
    "AND t.status IN ('open', 'in_progress') AND t.priority = 'critical') "
    "AS open_critical_service, "
    "(SELECT MAX(COALESCE(r.actual_ended_at, r.ends_at)) FROM snow_runs r "
    "WHERE r.gun_id = g.id AND r.status = 'completed') AS last_run_ended_at "
    "FROM snow_guns g JOIN zones z ON z.id = g.zone_id "
)
_GUN_FIELDS_TEXT = (
    "id code zone_code name kind status rated_flow_lpm installed_on runs_total "
    "completed_runs total_water_litres total_energy_kwh_x10 total_snow_depth_cm "
    "open_service_tasks open_critical_service last_run_ended_at notes"
)
_GUN_FIELDS: tuple[str, ...] = tuple(_GUN_FIELDS_TEXT.split())


def _gun_dict(row: sqlite3.Row) -> dict[str, object]:
    gun = records.row_dict(row, _GUN_FIELDS)
    gun["season_kwh_per_m3_x100"] = snowmaking_common.kwh_per_m3_x100(
        int(str(gun["total_energy_kwh_x10"])), int(str(gun["total_water_litres"]))
    )
    return gun


def get_gun(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _GUN_SELECT + "WHERE g.code = ?", code, "snow gun", "gun_not_found"
    )
    return _gun_dict(row)


def create_gun(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    zone_code: str,
    kind: str,
    rated_flow_lpm: int,
    installed_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "gun code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_kind = validation.require_choice(kind, "kind", vocab_snowmaking.GUN_KINDS)
    rated = validation.require_int(
        rated_flow_lpm,
        "rated_flow_lpm",
        minimum=vocab_snowmaking.MIN_RATED_FLOW_LPM,
        maximum=vocab_snowmaking.MAX_RATED_FLOW_LPM,
    )
    installed = snowmaking_common.past_date(installed_on, "installed_on")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code)
        records.ensure_code_available(
            store.conn, "snow_guns", clean_code, "snow gun", "duplicate_gun_code"
        )
        store.insert_audited(
            actor,
            "create",
            "snow_gun",
            "INSERT INTO snow_guns(code, zone_id, name, kind, status, rated_flow_lpm, "
            "installed_on, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'ready', ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone_pk,
                clean_name,
                clean_kind,
                rated,
                timeutil.format_date(installed),
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"code": clean_code, "zone": zone_code, "kind": clean_kind},
        )
    return get_gun(store.conn, clean_code)


def list_guns(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    zone_code: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_snowmaking.GUN_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab_snowmaking.GUN_KINDS)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _GUN_SELECT + "WHERE (? IS NULL OR g.status = ?) AND (? IS NULL OR g.kind = ?) "
        "AND (? IS NULL OR g.zone_id = ?) "
        "AND (? IS NULL OR g.code LIKE ? ESCAPE '\\' OR g.name LIKE ? ESCAPE '\\') "
        "ORDER BY g.code",
        (clean_status,) * 2 + (clean_kind,) * 2 + (zone_pk,) * 2 + (pattern,) * 3,
    ).fetchall()
    return [_gun_dict(row) for row in rows]


def open_critical_count(conn: sqlite3.Connection, gun_id: int) -> int:
    row = conn.execute(
        "SELECT COUNT(*) FROM snow_service_tasks WHERE gun_id = ? "
        "AND status IN ('open', 'in_progress') AND priority = 'critical'",
        (gun_id,),
    ).fetchone()
    return int(row[0])


def set_gun_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_snowmaking.GUN_STATUSES)
    with store.write_transaction():
        gun = get_gun(store.conn, code)
        records.require_transition(
            vocab_snowmaking.GUN_TRANSITIONS,
            str(gun["status"]),
            clean_status,
            "snow gun",
            str(gun["code"]),
        )
        if clean_status == "ready" and int(str(gun["open_critical_service"])) > 0:
            raise ConflictError(
                f"snow gun {gun['code']} has open critical service and stays in maintenance",
                code="gun_held_by_critical_service",
            )
        if clean_status == "retired":
            planned = store.conn.execute(
                "SELECT COUNT(*) FROM snow_runs WHERE gun_id = ? "
                "AND status IN ('planned', 'started')",
                (gun["id"],),
            ).fetchone()
            if int(planned[0]) > 0:
                raise ConflictError(
                    f"snow gun {gun['code']} still has planned or started runs; "
                    "cancel them before retiring",
                    code="gun_has_open_runs",
                )
        store.conn.execute(
            "UPDATE snow_guns SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), gun["id"]),
        )
        store.audit(
            actor,
            "status",
            "snow_gun",
            records.record_id(gun),
            {"code": gun["code"], "from": gun["status"], "to": clean_status},
        )
    return get_gun(store.conn, code)


def update_gun(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    rated_flow_lpm: int | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct gun facts; retired guns are frozen, running keeps its rating."""
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = validation.require_text(name, "name", max_length=160)
    if rated_flow_lpm is not None:
        updates["rated_flow_lpm"] = validation.require_int(
            rated_flow_lpm,
            "rated_flow_lpm",
            minimum=vocab_snowmaking.MIN_RATED_FLOW_LPM,
            maximum=vocab_snowmaking.MAX_RATED_FLOW_LPM,
        )
    if notes is not None:
        updates["notes"] = validation.optional_text(notes, "notes")
    with store.write_transaction():
        gun = get_gun(store.conn, code)
        if gun["status"] == "retired":
            raise ConflictError(
                f"snow gun {gun['code']} is retired and cannot be corrected",
                code="gun_retired",
            )
        if "rated_flow_lpm" in updates and gun["status"] == "running":
            raise ValidationError(
                f"snow gun {gun['code']} is running; its rating cannot change mid-run",
                code="gun_running",
            )
        snowmaking_common.apply_updates(
            store, actor, table="snow_guns", entity="snow_gun", record=gun, updates=updates
        )
    return get_gun(store.conn, code)


def require_runnable(gun: dict[str, object]) -> None:
    """Refuse work on a gun that is retired or in maintenance."""
    if gun["status"] in ("retired", "maintenance"):
        raise ConflictError(
            f"snow gun {gun['code']} is {gun['status']} and cannot make snow",
            code=f"gun_{gun['status']}",
        )
