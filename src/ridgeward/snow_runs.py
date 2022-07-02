"""Snowmaking production runs: planned, started, completed, cancelled.

A planned run reserves one gun for an interval, optionally inside a
forecast weather window. Starting it flips the gun to running;
completing it records the actuals, draws the water from its source
as an audited adjustment, and stops the gun (to maintenance instead
of ready when a critical service task is open). A directly recorded
run lands completed for work logged after the fact. No two planned,
started, or completed runs for one gun may overlap, a run lasts at
most 24 hours, and the wet bulb must be -2.0 C or colder or the
droplets never freeze.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from ridgeward import (
    members,
    records,
    snow_guns,
    snow_sources,
    snow_windows,
    snowmaking_common,
    timeutil,
    validation,
    vocab_snowmaking,
)
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_RUN_SELECT = (
    "SELECT r.*, g.code AS gun_code, g.zone_id AS gun_zone_id, "
    "z.code AS zone_code, s.code AS source_code, m.code AS operator_code, "
    "w.code AS window_code, g.rated_flow_lpm AS gun_rated_flow_lpm "
    "FROM snow_runs r JOIN snow_guns g ON g.id = r.gun_id "
    "JOIN zones z ON z.id = g.zone_id "
    "JOIN snow_sources s ON s.id = r.source_id "
    "JOIN members m ON m.id = r.operator_id "
    "LEFT JOIN snow_windows w ON w.id = r.window_id "
)
_RUN_FIELDS_TEXT = (
    "id code gun_code zone_code source_code operator_code window_code status "
    "starts_at ends_at actual_started_at actual_ended_at planned_water_litres "
    "wet_bulb_c_x10 water_litres energy_kwh_x10 snow_depth_cm notes"
)
_RUN_FIELDS: tuple[str, ...] = tuple(_RUN_FIELDS_TEXT.split())


def effective_interval(run: dict[str, object]) -> tuple[datetime, datetime]:
    start = timeutil.parse_stored_datetime(str(run["actual_started_at"] or run["starts_at"]))
    end = timeutil.parse_stored_datetime(str(run["actual_ended_at"] or run["ends_at"]))
    return start, end


def _run_dict(row: sqlite3.Row) -> dict[str, object]:
    run = records.row_dict(row, _RUN_FIELDS)
    start, end = effective_interval(run)
    minutes = int((end - start).total_seconds()) // 60
    run["duration_minutes"] = minutes
    water = run["water_litres"]
    if isinstance(water, int) and minutes > 0:
        energy = int(str(run["energy_kwh_x10"]))
        run["flow_lpm_x10"] = snowmaking_common.flow_lpm_x10(water, minutes)
        run["kwh_per_m3_x100"] = snowmaking_common.kwh_per_m3_x100(energy, water)
        run["rated_flow_pct_x10"] = snowmaking_common.pct_x10(
            water, minutes * int(row["gun_rated_flow_lpm"])
        )
        run["depth_cm_per_kl_x10"] = snowmaking_common.ratio_round(
            int(str(run["snow_depth_cm"])) * 10_000, water
        )
    else:
        run["flow_lpm_x10"] = None
        run["kwh_per_m3_x100"] = None
        run["rated_flow_pct_x10"] = None
        run["depth_cm_per_kl_x10"] = None
    planned = run["planned_water_litres"]
    run["planned_water_pct_x10"] = (
        snowmaking_common.pct_x10(int(str(water)), int(str(planned)))
        if isinstance(water, int) and isinstance(planned, int)
        else None
    )
    return run


def get_run(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _RUN_SELECT + "WHERE r.code = ?", code, "snow run", "run_not_found"
    )
    return _run_dict(row)


def list_runs(
    conn: sqlite3.Connection,
    *,
    gun_code: str | None = None,
    source_code: str | None = None,
    operator_code: str | None = None,
    window_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_snowmaking.RUN_STATUSES)
    start_day, end_day = snowmaking_common.date_range(from_on, to_on)
    gun_pk = records.record_id(snow_guns.get_gun(conn, gun_code)) if gun_code else None
    source_pk = (
        records.record_id(snow_sources.get_source(conn, source_code)) if source_code else None
    )
    window_pk = (
        records.record_id(snow_windows.get_window(conn, window_code)) if window_code else None
    )
    rows = conn.execute(
        _RUN_SELECT + "WHERE (? IS NULL OR r.status = ?) AND (? IS NULL OR r.gun_id = ?) "
        "AND (? IS NULL OR r.source_id = ?) AND (? IS NULL OR r.window_id = ?) "
        "AND (? IS NULL OR m.code = ?) "
        "AND (? IS NULL OR date(COALESCE(r.actual_started_at, r.starts_at)) >= ?) "
        "AND (? IS NULL OR date(COALESCE(r.actual_started_at, r.starts_at)) <= ?) "
        "ORDER BY COALESCE(r.actual_started_at, r.starts_at), r.code",
        (clean_status,) * 2
        + (gun_pk,) * 2
        + (source_pk,) * 2
        + (window_pk,) * 2
        + (operator_code.upper() if operator_code else None,) * 2
        + (timeutil.format_date(start_day) if start_day else None,) * 2
        + (timeutil.format_date(end_day) if end_day else None,) * 2,
    ).fetchall()
    return [_run_dict(row) for row in rows]


def require_no_overlap(
    conn: sqlite3.Connection,
    gun: dict[str, object],
    start: datetime,
    end: datetime,
    *,
    exclude_id: int | None = None,
) -> None:
    row = conn.execute(
        "SELECT code FROM snow_runs WHERE gun_id = ? "
        "AND status IN ('planned', 'started', 'completed') "
        "AND (? IS NULL OR id != ?) "
        "AND COALESCE(actual_started_at, starts_at) < ? "
        "AND COALESCE(actual_ended_at, ends_at) > ? ORDER BY starts_at LIMIT 1",
        (
            gun["id"],
            exclude_id,
            exclude_id,
            timeutil.format_datetime(end),
            timeutil.format_datetime(start),
        ),
    ).fetchone()
    if row is not None:
        raise ConflictError(
            f"snow gun {gun['code']} already has run {row['code']} overlapping "
            f"{timeutil.format_datetime(start)} to {timeutil.format_datetime(end)}",
            code="run_overlap",
        )


def stop_gun(store: Store, gun: dict[str, object]) -> str:
    """A finished run stops its gun; open critical service holds it down."""
    stopped = (
        "maintenance"
        if snow_guns.open_critical_count(store.conn, records.record_id(gun)) > 0
        else "ready"
    )
    store.conn.execute(
        "UPDATE snow_guns SET status = ?, updated_at = ? WHERE id = ?",
        (stopped, timeutil.now_stamp(), gun["id"]),
    )
    return stopped


def resolve_parties(
    store: Store, gun_code: str, source_code: str, operator_code: str
) -> tuple[dict[str, object], dict[str, object], int]:
    """The runnable gun, its water source, and the active operator."""
    gun = snow_guns.get_gun(store.conn, gun_code)
    snow_guns.require_runnable(gun)
    source = snow_sources.get_source(store.conn, source_code)
    operator_pk = members.active_member_id(store.conn, operator_code, "operator")
    return gun, source, operator_pk


def plan_run(
    store: Store,
    actor: str,
    *,
    code: str,
    gun_code: str,
    source_code: str,
    operator_code: str,
    starts_at: str,
    ends_at: str,
    window_code: str | None = None,
    planned_water_litres: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "run code")
    start, end, _minutes = snowmaking_common.interval(
        starts_at, ends_at, max_hours=vocab_snowmaking.MAX_RUN_HOURS
    )
    planned_water = validation.optional_int(
        planned_water_litres,
        "planned_water_litres",
        minimum=1,
        maximum=vocab_snowmaking.MAX_WATER_LITRES,
    )
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        gun, source, operator_pk = resolve_parties(store, gun_code, source_code, operator_code)
        window_pk = None
        if window_code:
            window = snow_windows.get_window(store.conn, window_code)
            snow_windows.require_plannable(window, start, end)
            window_pk = window["id"]
        if planned_water is not None and planned_water > int(str(source["level_litres"])):
            raise ConflictError(
                f"planned water {planned_water} litres exceeds source "
                f"{source['code']} level {source['level_litres']}",
                code="insufficient_water",
            )
        require_no_overlap(store.conn, gun, start, end)
        records.ensure_code_available(
            store.conn, "snow_runs", clean_code, "snow run", "duplicate_run_code"
        )
        store.insert_audited(
            actor,
            "plan",
            "snow_run",
            "INSERT INTO snow_runs(code, gun_id, source_id, operator_id, window_id, "
            "status, starts_at, ends_at, planned_water_litres, notes, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, 'planned', ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                gun["id"],
                source["id"],
                operator_pk,
                window_pk,
                timeutil.format_datetime(start),
                timeutil.format_datetime(end),
                planned_water,
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"code": clean_code, "gun": gun["code"], "source": source["code"]},
        )
    return get_run(store.conn, clean_code)


def start_run(store: Store, actor: str, code: str, *, at: str | None = None) -> dict[str, object]:
    with store.write_transaction():
        run = get_run(store.conn, code)
        records.require_transition(
            vocab_snowmaking.RUN_TRANSITIONS,
            str(run["status"]),
            "started",
            "snow run",
            str(run["code"]),
        )
        gun = snow_guns.get_gun(store.conn, str(run["gun_code"]))
        snow_guns.require_runnable(gun)
        if gun["status"] == "running":
            raise ConflictError(f"snow gun {gun['code']} is already running", code="gun_running")
        planned_start = timeutil.parse_stored_datetime(str(run["starts_at"]))
        planned_end = timeutil.parse_stored_datetime(str(run["ends_at"]))
        started = timeutil.parse_datetime(at, "at") if at else planned_start
        if started >= planned_end:
            raise ValidationError(
                f"at {timeutil.format_datetime(started)} is not before the planned "
                f"end {run['ends_at']}",
                code="invalid_interval",
            )
        if run["window_code"]:
            window = snow_windows.get_window(store.conn, str(run["window_code"]))
            snow_windows.require_plannable(window, started, planned_end)
        require_no_overlap(store.conn, gun, started, planned_end, exclude_id=records.record_id(run))
        stamp = timeutil.now_stamp()
        store.conn.execute(
            "UPDATE snow_runs SET status = 'started', actual_started_at = ?, "
            "updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(started), stamp, run["id"]),
        )
        store.conn.execute(
            "UPDATE snow_guns SET status = 'running', updated_at = ? WHERE id = ?",
            (stamp, gun["id"]),
        )
        store.audit(
            actor,
            "start",
            "snow_run",
            records.record_id(run),
            {"code": run["code"], "gun": gun["code"], "at": timeutil.format_datetime(started)},
        )
    started_run = get_run(store.conn, code)
    started_run["gun_status"] = "running"
    return started_run


def cancel_run(store: Store, actor: str, code: str) -> dict[str, object]:
    with store.write_transaction():
        run = get_run(store.conn, code)
        records.require_transition(
            vocab_snowmaking.RUN_TRANSITIONS,
            str(run["status"]),
            "cancelled",
            "snow run",
            str(run["code"]),
        )
        gun = snow_guns.get_gun(store.conn, str(run["gun_code"]))
        store.conn.execute(
            "UPDATE snow_runs SET status = 'cancelled', updated_at = ? WHERE id = ?",
            (timeutil.now_stamp(), run["id"]),
        )
        gun_status = stop_gun(store, gun) if run["status"] == "started" else gun["status"]
        store.audit(
            actor,
            "cancel",
            "snow_run",
            records.record_id(run),
            {"code": run["code"], "gun": gun["code"], "from": run["status"]},
        )
    cancelled = get_run(store.conn, code)
    cancelled["gun_status"] = gun_status
    return cancelled
