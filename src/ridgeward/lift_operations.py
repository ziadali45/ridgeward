"""Operating days and wind holds: the lift's daily log.

Opening is the only way into ``operating`` and it enforces every
blocker the register derives -- standby status, a passing check that
day, a current inspection, no open critical defect -- plus the
observed wind against the lift's own limit when one is reported.
Closing ends the day (and any active hold) and returns the lift to
standby. Holds inside a day are its downtime, measured in exact
minutes; a hold may start below the wind limit (gusts, icing), and
the record says whether the reported wind was over the limit.
"""

from __future__ import annotations

from ridgeward import lift_moves, lifts_common, members, records, timeutil, validation
from ridgeward import vocab_lifts as vocab
from ridgeward.errors import ConflictError
from ridgeward.store import Store

_OPERATION_SELECT = (
    "SELECT o.*, l.code AS lift_code, m.code AS operator_code, "
    "(SELECT COUNT(*) FROM lift_holds h WHERE h.operation_id = o.id) AS holds, "
    "(SELECT COALESCE(SUM((CAST(strftime('%s', h.ended_at) AS INTEGER) "
    "- CAST(strftime('%s', h.started_at) AS INTEGER)) / 60), 0) "
    "FROM lift_holds h WHERE h.operation_id = o.id AND h.ended_at IS NOT NULL) "
    "AS hold_minutes, "
    "(SELECT COUNT(*) FROM lift_holds h WHERE h.operation_id = o.id "
    "AND h.ended_at IS NULL) AS active_holds "
    "FROM lift_operations o JOIN lifts l ON l.id = o.lift_id "
    "JOIN members m ON m.id = o.operator_id "
)
_OPERATION_FIELDS_TEXT = (
    "id lift_code operator_code opened_at closed_at status close_reason "
    "holds hold_minutes active_holds notes"
)
OPERATION_FIELDS: tuple[str, ...] = tuple(_OPERATION_FIELDS_TEXT.split())


def _operation_dict(row: records.Row) -> dict[str, object]:
    operation = records.row_dict(row, OPERATION_FIELDS)
    operation["active_hold"] = bool(operation.pop("active_holds"))
    if operation["closed_at"]:
        opened = timeutil.parse_stored_datetime(str(operation["opened_at"]))
        closed = timeutil.parse_stored_datetime(str(operation["closed_at"]))
        minutes = lifts_common.minutes_between(opened, closed)
        operation["minutes"] = minutes
        operation["running_minutes"] = minutes - int(str(operation["hold_minutes"]))
    else:
        operation["minutes"] = None
        operation["running_minutes"] = None
    return operation


def _fetch_operation(conn: records.Connection, operation_id: int) -> dict[str, object]:
    row = conn.execute(_OPERATION_SELECT + "WHERE o.id = ?", (operation_id,)).fetchone()
    return _operation_dict(row)


def open_operation_row(conn: records.Connection, lift: dict[str, object]) -> records.Row:
    row: records.Row | None = conn.execute(
        _OPERATION_SELECT + "WHERE o.lift_id = ? AND o.status = 'open'", (lift["id"],)
    ).fetchone()
    if row is None:
        raise ConflictError(
            f"lift {lift['code']} has no open operating day", code="lift_not_operating"
        )
    return row


def open_lift(
    store: Store,
    actor: str,
    code: str,
    *,
    operator_code: str,
    at: str | None = None,
    wind_kmh: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    when = lifts_common.event_datetime(at, "at")
    wind = validation.optional_int(wind_kmh, "wind_kmh", minimum=0, maximum=vocab.MAX_WIND_KMH)
    with store.write_transaction():
        lift = lifts_common.get_lift(store.conn, code, as_of=when.date())
        operator_pk = members.active_member_id(store.conn, operator_code, "operator")
        blockers = lifts_common.open_blockers(lift, when.date())
        if blockers:
            raise ConflictError(
                f"lift {lift['code']} cannot open on {when.date().isoformat()}: "
                + ", ".join(blockers),
                code="lift_cannot_open",
            )
        if wind is not None and wind >= int(str(lift["wind_limit_kmh"])):
            raise ConflictError(
                f"wind {wind} km/h is at or over lift {lift['code']}'s "
                f"{lift['wind_limit_kmh']} km/h limit",
                code="wind_over_limit",
            )
        operation_id = lift_moves.insert_event(
            store,
            actor,
            "open",
            "lift_operation",
            "INSERT INTO lift_operations(lift_id, operator_id, opened_at, status, "
            "notes, created_at, updated_at) VALUES (?, ?, ?, 'open', ?, ?, ?)",
            (
                lift["id"],
                operator_pk,
                timeutil.format_datetime(when),
                validation.optional_text(notes, "notes"),
            ),
            {"lift": lift["code"], "operator": operator_code, "wind_kmh": wind},
        )
        lift_moves.set_status(store, actor, lift, "operating", reason="opened")
    return _fetch_operation(store.conn, operation_id)


def close_lift(
    store: Store,
    actor: str,
    code: str,
    *,
    at: str | None = None,
    reason: str = "scheduled",
) -> dict[str, object]:
    when = lifts_common.event_datetime(at, "at")
    clean_reason = validation.require_text(reason, "reason", max_length=200)
    with store.write_transaction():
        lift = lifts_common.get_lift(store.conn, code, as_of=when.date())
        row = open_operation_row(store.conn, lift)
        lift_moves.close_open_operation(store, actor, lift, at=when, reason=clean_reason)
        lift_moves.set_status(store, actor, lift, "standby", reason="closed")
        operation_id = int(row["id"])
    return _fetch_operation(store.conn, operation_id)


def list_operations(
    conn: records.Connection,
    *,
    lift_code: str | None = None,
    status: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    start, end = lift_moves.period_params(from_on, to_on)
    lift_pk = lift_moves.lift_pk(conn, lift_code)
    clean_status = validation.optional_choice(status, "status", vocab.OPERATION_STATUSES)
    rows = conn.execute(
        _OPERATION_SELECT + "WHERE (? IS NULL OR o.lift_id = ?) AND (? IS NULL OR o.status = ?) "
        "AND (? IS NULL OR date(o.opened_at) >= ?) "
        "AND (? IS NULL OR date(o.opened_at) <= ?) "
        "ORDER BY o.opened_at DESC, o.id DESC",
        (lift_pk,) * 2 + (clean_status,) * 2 + (start,) * 2 + (end,) * 2,
    ).fetchall()
    return [_operation_dict(row) for row in rows]
