"""Lift wind holds: downtime inside an operating day.

Split from lift_operations: opening and closing the day
stay there; holds are the day downtime, measured in exact
minutes between hold and resume.
"""

from __future__ import annotations

from datetime import datetime

from ridgeward import lift_moves, lifts_common, records, timeutil, validation
from ridgeward import vocab_lifts as vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.lift_operations import open_operation_row
from ridgeward.store import Store

_HOLD_FIELDS_TEXT = "id operation_id lift_code started_at ended_at wind_kmh reason"


HOLD_FIELDS: tuple[str, ...] = tuple(_HOLD_FIELDS_TEXT.split())


def _within_day(opened_at: str, at: datetime, field: str) -> None:
    opened = timeutil.parse_stored_datetime(opened_at)
    if at <= opened or at.date() != opened.date():
        raise ValidationError(
            f"{field} must be after the {opened_at} opening, on the same day",
            code="invalid_interval",
        )


def hold_lift(
    store: Store,
    actor: str,
    code: str,
    *,
    wind_kmh: int,
    reason: str,
    at: str | None = None,
) -> dict[str, object]:
    when = lifts_common.event_datetime(at, "at")
    wind = validation.require_int(wind_kmh, "wind_kmh", minimum=0, maximum=vocab.MAX_WIND_KMH)
    clean_reason = validation.require_text(reason, "reason", max_length=200)
    with store.write_transaction():
        lift = lifts_common.get_lift(store.conn, code, as_of=when.date())
        row = open_operation_row(store.conn, lift)
        _within_day(str(row["opened_at"]), when, "at")
        active = store.conn.execute(
            "SELECT id FROM lift_holds WHERE operation_id = ? AND ended_at IS NULL",
            (row["id"],),
        ).fetchone()
        if active is not None:
            raise ConflictError(
                f"lift {lift['code']} is already on wind hold", code="lift_already_held"
            )
        hold_id = lift_moves.insert_event(
            store,
            actor,
            "hold",
            "lift_hold",
            "INSERT INTO lift_holds(operation_id, lift_id, started_at, wind_kmh, "
            "reason, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (row["id"], lift["id"], timeutil.format_datetime(when), wind, clean_reason),
            {"lift": lift["code"], "wind_kmh": wind, "reason": clean_reason},
        )
        limit = int(str(lift["wind_limit_kmh"]))
    hold = _fetch_hold(store.conn, hold_id)
    hold["wind_limit_kmh"] = limit
    hold["over_limit"] = wind >= limit
    return hold


def resume_lift(store: Store, actor: str, code: str, *, at: str | None = None) -> dict[str, object]:
    when = lifts_common.event_datetime(at, "at")
    with store.write_transaction():
        lift = lifts_common.get_lift(store.conn, code, as_of=when.date())
        row = open_operation_row(store.conn, lift)
        hold = store.conn.execute(
            "SELECT id, started_at FROM lift_holds WHERE operation_id = ? AND ended_at IS NULL",
            (row["id"],),
        ).fetchone()
        if hold is None:
            raise ConflictError(f"lift {lift['code']} is not on wind hold", code="lift_not_held")
        started = timeutil.parse_stored_datetime(str(hold["started_at"]))
        if when <= started or when.date() != started.date():
            raise ValidationError(
                f"at must be after the {hold['started_at']} hold start, on the same day",
                code="invalid_interval",
            )
        store.execute_audited(
            actor,
            "resume",
            "lift_hold",
            int(hold["id"]),
            "UPDATE lift_holds SET ended_at = ?, updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(when), timeutil.now_stamp(), hold["id"]),
            {"lift": lift["code"], "minutes": lifts_common.minutes_between(started, when)},
        )
        hold_id = int(hold["id"])
        limit = int(str(lift["wind_limit_kmh"]))
    resumed = _fetch_hold(store.conn, hold_id)
    resumed["wind_limit_kmh"] = limit
    resumed["over_limit"] = int(str(resumed["wind_kmh"])) >= limit
    return resumed


def _fetch_hold(conn: records.Connection, hold_id: int) -> dict[str, object]:
    row = conn.execute(
        "SELECT h.*, l.code AS lift_code FROM lift_holds h "
        "JOIN lifts l ON l.id = h.lift_id WHERE h.id = ?",
        (hold_id,),
    ).fetchone()
    hold = records.row_dict(row, HOLD_FIELDS)
    if hold["ended_at"]:
        started = timeutil.parse_stored_datetime(str(hold["started_at"]))
        ended = timeutil.parse_stored_datetime(str(hold["ended_at"]))
        hold["minutes"] = lifts_common.minutes_between(started, ended)
    else:
        hold["minutes"] = None
    return hold
