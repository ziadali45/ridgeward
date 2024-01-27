"""Signage inspections, overdue signs, and the safety summary.

Inspections drive a sign's condition and status: a damaged or
missing sign needs repair until an inspection records the repair
or replacement, and the next inspection due date is always derived
from the last one. Campaigns and the sign register stay in
``safety``.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import members, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.safety import (
    _SIGN_FIELDS,
    _SIGN_SELECT,
    DEFAULT_INSPECTION_INTERVAL_DAYS,
    get_sign,
    list_signs,
)
from ridgeward.store import Store

_INSPECTION_FIELDS_TEXT = "id sign_code inspector_code inspected_on condition action notes"
_INSPECTION_FIELDS: tuple[str, ...] = tuple(_INSPECTION_FIELDS_TEXT.split())


def inspect_sign(
    store: Store,
    actor: str,
    *,
    sign_code: str,
    condition: str,
    action: str = "none",
    inspector_code: str | None = None,
    inspected_on: str | None = None,
    interval_days: int = DEFAULT_INSPECTION_INTERVAL_DAYS,
    notes: str = "",
) -> dict[str, object]:
    clean_condition = validation.require_choice(condition, "condition", vocab.SIGN_CONDITIONS)
    clean_action = validation.require_choice(action, "action", vocab.INSPECTION_ACTIONS)
    inspected = (
        timeutil.parse_date(inspected_on, "inspected_on") if inspected_on else timeutil.today_utc()
    )
    if inspected > timeutil.today_utc():
        raise ValidationError("inspected_on must not be in the future", code="date_in_future")
    clean_interval = validation.require_int(interval_days, "interval_days", minimum=7, maximum=730)
    clean_notes = validation.optional_text(notes, "notes")
    if clean_action in ("repaired", "replaced") and clean_condition in ("damaged", "missing"):
        raise ValidationError(
            f"a {clean_action} sign cannot still be recorded as {clean_condition}",
            code="inspection_condition_conflict",
        )
    with store.write_transaction():
        sign = get_sign(store.conn, sign_code)
        if sign["status"] == "removed" and clean_action != "replaced":
            raise ConflictError(
                f"sign {sign['code']} is removed; only a replacement inspection applies",
                code="sign_removed",
            )
        inspector_pk = members.member_id(store.conn, inspector_code) if inspector_code else None
        new_id = records.insert(
            store.conn,
            "INSERT INTO sign_inspections(sign_id, inspector_member_id, inspected_on, "
            "condition, action, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                sign["id"],
                inspector_pk,
                timeutil.format_date(inspected),
                clean_condition,
                clean_action,
                clean_notes,
                timeutil.now_stamp(),
            ),
        )
        if clean_action == "removed" or clean_condition == "missing":
            new_status = "removed" if clean_action == "removed" else "needs_repair"
        elif clean_condition in ("damaged", "faded", "obscured") and clean_action == "none":
            new_status = "needs_repair"
        else:
            new_status = "in_place"
        store.execute_audited(
            actor,
            "sign_inspection",
            "sign",
            records.record_id(sign),
            "UPDATE signs SET status = ?, condition = ?, last_inspected_on = ?, "
            "next_due_on = ?, updated_at = ? WHERE id = ?",
            (
                new_status,
                clean_condition,
                timeutil.format_date(inspected),
                timeutil.format_date(inspected + timedelta(days=clean_interval)),
                timeutil.now_stamp(),
                sign["id"],
            ),
            {
                "code": sign["code"],
                "condition": clean_condition,
                "action": clean_action,
                "status": new_status,
            },
        )
    row = store.conn.execute(
        "SELECT i.*, s.code AS sign_code, m.code AS inspector_code FROM sign_inspections i "
        "JOIN signs s ON s.id = i.sign_id "
        "LEFT JOIN members m ON m.id = i.inspector_member_id WHERE i.id = ?",
        (new_id,),
    ).fetchone()
    inspection = records.row_dict(row, _INSPECTION_FIELDS)
    inspection["sign_status"] = new_status
    return inspection


def list_inspections(conn: records.Connection, sign_code: str) -> list[dict[str, object]]:
    sign = get_sign(conn, sign_code)
    return records.list_rows(
        conn,
        "SELECT i.*, s.code AS sign_code, m.code AS inspector_code FROM sign_inspections i "
        "JOIN signs s ON s.id = i.sign_id "
        "LEFT JOIN members m ON m.id = i.inspector_member_id "
        "WHERE i.sign_id = ? ORDER BY i.inspected_on DESC, i.id DESC",
        (sign["id"],),
        _INSPECTION_FIELDS,
    )


def overdue_signs(conn: records.Connection) -> list[dict[str, object]]:
    """In-place signs past their inspection due date, worst first."""
    return records.list_rows(
        conn,
        _SIGN_SELECT + "WHERE s.status != 'removed' AND s.next_due_on IS NOT NULL "
        "AND s.next_due_on < date('now') ORDER BY s.next_due_on, s.code",
        (),
        _SIGN_FIELDS,
    )


def safety_summary(conn: records.Connection) -> dict[str, object]:
    campaigns = conn.execute(
        "SELECT status, COUNT(*) AS n FROM safety_campaigns GROUP BY status"
    ).fetchall()
    signs = conn.execute("SELECT status, COUNT(*) AS n FROM signs GROUP BY status").fetchall()
    overdue = overdue_signs(conn)
    return {
        "campaigns_by_status": {row["status"]: row["n"] for row in campaigns},
        "signs_by_status": {row["status"]: row["n"] for row in signs},
        "overdue_inspections": [sign["code"] for sign in overdue],
        "needs_repair": [sign["code"] for sign in list_signs(conn, status="needs_repair")],
    }
