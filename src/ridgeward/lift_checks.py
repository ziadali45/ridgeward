"""Daily pre-operation checks: the checklist that gates opening.

Every check answers all eight items exactly once. A failed critical
item fails the check, drops the lift to maintenance (stopping and
closing its day if it was already operating), and blocks opening
until a later check that day passes every critical item. Failed
non-critical items are recorded on the check but do not block.
"""

from __future__ import annotations

import sqlite3

from ridgeward import lifts_common, members, records, timeutil, validation
from ridgeward.errors import NotFoundError
from ridgeward.store import Store

_CHECK_SELECT = (
    "SELECT c.*, l.code AS lift_code, m.code AS checker_code "
    "FROM lift_checks c JOIN lifts l ON l.id = c.lift_id "
    "JOIN members m ON m.id = c.checker_id "
)
_CHECK_FIELDS_TEXT = (
    "id lift_code checker_code checked_at result critical_failures "
    "failed_items notes"
)
_CHECK_FIELDS: tuple[str, ...] = tuple(_CHECK_FIELDS_TEXT.split())
_ITEM_FIELDS = ("item", "critical", "result")


def _items(conn: sqlite3.Connection, check_id: int) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT item, critical, result FROM lift_check_items "
        "WHERE check_id = ? ORDER BY id",
        (check_id,),
    ).fetchall()
    items = []
    for row in rows:
        entry = records.row_dict(row, _ITEM_FIELDS)
        entry["critical"] = bool(entry["critical"])
        items.append(entry)
    return items


def get_check(conn: sqlite3.Connection, check_id: int) -> dict[str, object]:
    clean_id = validation.require_int(check_id, "check id", minimum=1)
    row = conn.execute(_CHECK_SELECT + "WHERE c.id = ?", (clean_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"no lift check with id {clean_id}", code="check_not_found")
    check = records.row_dict(row, _CHECK_FIELDS)
    check["items"] = _items(conn, clean_id)
    return check


def record_check(
    store: Store,
    actor: str,
    *,
    lift_code: str,
    checker_code: str,
    results: str,
    checked_at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    answers = lifts_common.parse_check_results(results)
    when = lifts_common.event_datetime(checked_at, "checked_at")
    critical_failures = sum(1 for _n, critical, r in answers if critical and r == "fail")
    failed_items = sum(1 for _n, _c, r in answers if r == "fail")
    result = "fail" if critical_failures else "pass"
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        lift = lifts_common.get_lift(store.conn, lift_code, as_of=when.date())
        lifts_common.require_not_retired(lift, "be checked")
        checker_pk = members.active_member_id(store.conn, checker_code, "checker")
        check_id = store.insert_audited(
            actor,
            "record",
            "lift_check",
            "INSERT INTO lift_checks(lift_id, checker_id, checked_at, result, "
            "critical_failures, failed_items, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                lift["id"],
                checker_pk,
                timeutil.format_datetime(when),
                result,
                critical_failures,
                failed_items,
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"lift": lift["code"], "result": result, "critical_failures": critical_failures},
        )
        for item, critical, item_result in answers:
            store.conn.execute(
                "INSERT INTO lift_check_items(check_id, item, critical, result) "
                "VALUES (?, ?, ?, ?)",
                (check_id, item, int(critical), item_result),
            )
        if critical_failures:
            lifts_common.safety_stop(
                store, actor, lift, to_status="maintenance", at=when, reason="check_failed"
            )
    return get_check(store.conn, check_id)


def list_checks(
    conn: sqlite3.Connection,
    *,
    lift_code: str | None = None,
    result: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    from_day, to_day = lifts_common.date_range(from_on, to_on)
    lift_pk = None
    if lift_code:
        lift_pk = records.record_id(lifts_common.get_lift(conn, lift_code))
    clean_result = validation.optional_choice(result, "result", ("pass", "fail"))
    rows = conn.execute(
        _CHECK_SELECT
        + "WHERE (? IS NULL OR c.lift_id = ?) AND (? IS NULL OR c.result = ?) "
        "AND (? IS NULL OR date(c.checked_at) >= ?) "
        "AND (? IS NULL OR date(c.checked_at) <= ?) "
        "ORDER BY c.checked_at DESC, c.id DESC",
        (lift_pk,) * 2
        + (clean_result,) * 2
        + (from_day.isoformat() if from_day else None,) * 2
        + (to_day.isoformat() if to_day else None,) * 2,
    ).fetchall()
    return [records.row_dict(row, _CHECK_FIELDS) for row in rows]


def checks_missing(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    """Standby/operating lifts with no check at all on the as-of day.

    Maintenance, closed, and retired lifts owe no daily check, so
    they never appear here or in the summary count built on it.
    """
    on_day = lifts_common.as_of_date(as_of)
    rows = conn.execute(
        lifts_common.LIFT_SELECT
        + "WHERE l.status IN ('standby', 'operating') AND NOT EXISTS ("
        "SELECT 1 FROM lift_checks c WHERE c.lift_id = l.id "
        "AND date(c.checked_at) = ?) ORDER BY l.code",
        (on_day.isoformat(),),
    ).fetchall()
    missing = []
    for row in rows:
        lift = lifts_common.lift_dict(row, on_day)
        missing.append(
            {
                "lift_code": lift["code"],
                "name": lift["name"],
                "status": lift["status"],
                "zone_code": lift["zone_code"],
                "last_check_at": lift["last_check_at"],
                "last_check_result": lift["last_check_result"],
                "as_of": on_day.isoformat(),
            }
        )
    return missing
