"""Recall clearing: releasing quarantined assets after inspection.

Split from recalls: issuing and matching stay there; an
asset leaves quarantine only after its recall rows carry
an inspection note.
"""

from __future__ import annotations

from ridgeward import assets, records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.recalls import get_recall
from ridgeward.store import Store


def affected_assets(
    conn: records.Connection, recall_code: str | None = None
) -> list[dict[str, object]]:
    recall_id: int | None = None
    if recall_code:
        recall_id = records.record_id(get_recall(conn, recall_code))
    return records.list_rows(
        conn,
        "SELECT r.code AS recall_code, a.code AS asset_code, a.serial_number, "
        "a.status AS asset_status, ra.quarantined_on, ra.cleared_on, ra.inspection_note "
        "FROM recall_assets ra JOIN recall_notices r ON r.id = ra.recall_id "
        "JOIN assets a ON a.id = ra.asset_id "
        "WHERE (? IS NULL OR ra.recall_id = ?) ORDER BY r.code, a.code",
        (recall_id, recall_id),
        (
            "recall_code",
            "asset_code",
            "serial_number",
            "asset_status",
            "quarantined_on",
            "cleared_on",
            "inspection_note",
        ),
    )


def clear_recall(
    store: Store,
    actor: str,
    code: str,
    *,
    note: str,
    asset_code: str | None = None,
    cleared_on: str | None = None,
) -> dict[str, object]:
    clean_note = validation.require_text(note, "inspection note", max_length=1000)
    cleared = timeutil.parse_date(cleared_on, "cleared_on") if cleared_on else timeutil.today_utc()
    if cleared > timeutil.today_utc():
        raise ValidationError("cleared_on must not be in the future", code="date_in_future")
    cleared_codes: list[str] = []
    with store.write_transaction():
        recall = get_recall(store.conn, code)
        if recall["status"] == "cleared":
            raise ValidationError(f"recall {recall['code']} is already cleared", code="no_changes")
        if cleared < timeutil.parse_stored_date(str(recall["issued_on"])):
            raise ValidationError(
                f"cleared_on {timeutil.format_date(cleared)} is before "
                f"issued_on {recall['issued_on']}",
                code="date_before_recall",
            )
        asset_id: int | None = None
        if asset_code:
            asset_id = records.record_id(assets.get_asset(store.conn, asset_code))
        pending = store.conn.execute(
            "SELECT ra.id, a.code AS asset_code FROM recall_assets ra "
            "JOIN assets a ON a.id = ra.asset_id WHERE ra.recall_id = ? "
            "AND ra.cleared_on IS NULL AND (? IS NULL OR ra.asset_id = ?) ORDER BY a.code",
            (recall["id"], asset_id, asset_id),
        ).fetchall()
        if asset_code and not pending:
            raise ConflictError(
                f"asset {asset_code} has no uncleared row under recall {recall['code']}",
                code="asset_not_under_recall",
            )
        stamp = timeutil.now_stamp()
        for row in pending:
            store.conn.execute(
                "UPDATE recall_assets SET cleared_on = ?, inspection_note = ?, "
                "updated_at = ? WHERE id = ?",
                (timeutil.format_date(cleared), clean_note, stamp, row["id"]),
            )
            cleared_codes.append(str(row["asset_code"]))
        remaining = store.conn.execute(
            "SELECT COUNT(*) AS n FROM recall_assets WHERE recall_id = ? AND cleared_on IS NULL",
            (recall["id"],),
        ).fetchone()
        if int(remaining["n"]) == 0:
            store.conn.execute(
                "UPDATE recall_notices SET status = 'cleared', cleared_on = ?, "
                "updated_at = ? WHERE id = ?",
                (timeutil.format_date(cleared), stamp, recall["id"]),
            )
        store.audit(
            actor,
            "recall_clear",
            "recall_notice",
            records.record_id(recall),
            {"code": recall["code"], "cleared_assets": cleared_codes},
        )
    result = get_recall(store.conn, code)
    result["cleared_assets"] = cleared_codes
    result["cleared_count"] = len(cleared_codes)
    return result
