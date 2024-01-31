"""Terrain-park feature inspections.

Recording an inspection, listing a feature's inspections, and the
due report. A failed inspection closes the feature on the spot; a
passing inspection reopens a closed feature unless a scheduled or
active maintenance closure still blocks it; a retired feature
cannot be inspected. The feature register stays in
``terrain_features``.
"""

from __future__ import annotations

from ridgeward import members, records, timeutil, validation, vocab_terrain
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.terrain_common import as_of_date, event_datetime
from ridgeward.terrain_features import (
    _FEATURE_SELECT,
    _feature_dict,
    blocking_closures,
    get_feature,
    latest_inspection,
)

_INSPECTION_SELECT = (
    "SELECT i.*, f.code AS feature_code, m.code AS member_code "
    "FROM feature_inspections i "
    "JOIN terrain_features f ON f.id = i.feature_id "
    "JOIN members m ON m.id = i.member_id "
)
_INSPECTION_FIELDS_TEXT = "id feature_code member_code inspected_at result landing_condition notes"
_INSPECTION_FIELDS: tuple[str, ...] = tuple(_INSPECTION_FIELDS_TEXT.split())


def record_inspection(
    store: Store,
    actor: str,
    *,
    feature_code: str,
    member_code: str,
    result: str,
    inspected_at: str | None = None,
    landing_condition: str = "good",
    notes: str = "",
) -> dict[str, object]:
    clean_result = validation.require_choice(result, "result", vocab_terrain.INSPECTION_RESULTS)
    clean_landing = validation.require_choice(
        landing_condition, "landing_condition", vocab_terrain.LANDING_CONDITIONS
    )
    when = event_datetime(inspected_at, "inspected_at")
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        feature = get_feature(store.conn, feature_code)
        if feature["status"] == "retired":
            raise ConflictError(
                f"feature {feature['code']} is retired and cannot be inspected",
                code="feature_retired",
            )
        member_pk = members.active_member_id(store.conn, member_code, "inspector")
        if when.date() < timeutil.parse_stored_date(str(feature["built_on"])):
            raise ValidationError(
                f"inspected_at {timeutil.format_datetime(when)} is before the feature "
                f"was built {feature['built_on']}",
                code="inspection_before_built",
            )
        latest = latest_inspection(store.conn, records.record_id(feature))
        if latest is not None and timeutil.format_datetime(when) < str(latest["inspected_at"]):
            raise ConflictError(
                f"inspection at {timeutil.format_datetime(when)} predates the latest "
                f"inspection at {latest['inspected_at']} for feature {feature['code']}",
                code="inspection_out_of_order",
            )
        inspection_id = store.insert_audited(
            actor,
            "record",
            "feature_inspection",
            "INSERT INTO feature_inspections(feature_id, member_id, inspected_at, result, "
            "landing_condition, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                feature["id"],
                member_pk,
                timeutil.format_datetime(when),
                clean_result,
                clean_landing,
                clean_notes,
                stamp,
                stamp,
            ),
            {"feature": feature["code"], "result": clean_result},
        )
        blocking = blocking_closures(store.conn, records.record_id(feature))
        if clean_result == "fail":
            new_status = "closed"
        elif feature["status"] == "closed" and not blocking:
            new_status = "open"
        else:
            new_status = str(feature["status"])
        store.conn.execute(
            "UPDATE terrain_features SET status = ?, last_inspected_on = ?, "
            "updated_at = ? WHERE id = ?",
            (new_status, timeutil.format_date(when.date()), stamp, feature["id"]),
        )
        row = store.conn.execute(_INSPECTION_SELECT + "WHERE i.id = ?", (inspection_id,)).fetchone()
    inspection = records.row_dict(row, _INSPECTION_FIELDS)
    inspection["feature_status"] = new_status
    inspection["blocked_by_closure"] = bool(
        clean_result == "pass" and feature["status"] == "closed" and blocking
    )
    return inspection


def list_inspections(conn: records.Connection, feature_code: str) -> list[dict[str, object]]:
    feature = get_feature(conn, feature_code)
    return records.list_rows(
        conn,
        _INSPECTION_SELECT + "WHERE i.feature_id = ? ORDER BY i.inspected_at, i.id",
        (feature["id"],),
        _INSPECTION_FIELDS,
    )


def inspections_due(
    conn: records.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    when = as_of_date(as_of)
    rows = conn.execute(_FEATURE_SELECT + "WHERE f.status != 'retired' ORDER BY f.code").fetchall()
    due = [_feature_dict(row, when) for row in rows]
    return sorted(
        (f for f in due if f["inspection_overdue"]),
        key=lambda f: (str(f["next_inspection_due_on"]), str(f["code"])),
    )
