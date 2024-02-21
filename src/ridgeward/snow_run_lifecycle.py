"""Snowmaking run lifecycle: starting and cancelling runs.

Starting earns the run against gun, source, and party checks;
cancelling releases them. Planning and overlap rules stay in
snow_runs."""

from __future__ import annotations

from ridgeward import (
    records,
    snow_guns,
    snow_windows,
    timeutil,
    vocab_snowmaking,
)
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.snow_runs import get_run, require_no_overlap, stop_gun
from ridgeward.store import Store


def start_run(store: Store, actor: str, code: str, *, at: str | None = None) -> dict[str, object]:
    with store.write_transaction():
        run = get_run(store.conn, code)
        records.require_transition(vocab_snowmaking.RUN_TRANSITIONS, run, "started", "snow run")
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
        store.execute_audited(
            actor,
            "start",
            "snow_run",
            records.record_id(run),
            "UPDATE snow_guns SET status = 'running', updated_at = ? WHERE id = ?",
            (stamp, gun["id"]),
            {"code": run["code"], "gun": gun["code"], "at": timeutil.format_datetime(started)},
        )
    started_run = get_run(store.conn, code)
    started_run["gun_status"] = "running"
    return started_run


def cancel_run(store: Store, actor: str, code: str) -> dict[str, object]:
    with store.write_transaction():
        run = get_run(store.conn, code)
        records.require_transition(vocab_snowmaking.RUN_TRANSITIONS, run, "cancelled", "snow run")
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
