"""Terrain-park features and their inspections.

Features live only in terrain_park zones. A failed inspection closes a
feature on the spot; a passing inspection reopens a closed feature
unless a scheduled or active maintenance closure still blocks it, and
the manual status command cannot reopen over a failed latest
inspection or a blocking closure either. Retired is terminal and a
retired feature cannot be inspected.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from ridgeward import records, timeutil, validation, vocab_terrain, zones
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store
from ridgeward.terrain_common import (
    active_member_id,
    apply_updates,
    as_of_date,
    event_datetime,
    past_date,
)

_FEATURE_SELECT = (
    "SELECT f.*, z.code AS zone_code, "
    "(SELECT COUNT(*) FROM feature_closures c WHERE c.feature_id = f.id "
    "AND c.status IN ('scheduled', 'active')) AS open_closures, "
    "(SELECT COUNT(*) FROM feature_inspections i WHERE i.feature_id = f.id) "
    "AS inspections_total, "
    "(SELECT COUNT(*) FROM feature_inspections i WHERE i.feature_id = f.id "
    "AND i.result = 'fail') AS inspections_failed, "
    "(SELECT i.result FROM feature_inspections i WHERE i.feature_id = f.id "
    "ORDER BY i.inspected_at DESC, i.id DESC LIMIT 1) AS last_inspection_result "
    "FROM terrain_features f JOIN zones z ON z.id = f.zone_id "
)
_FEATURE_FIELDS_TEXT = (
    "id code zone_code name kind difficulty status built_on size_m "
    "last_inspected_on open_closures inspections_total "
    "inspections_failed last_inspection_result notes"
)
_FEATURE_FIELDS: tuple[str, ...] = tuple(_FEATURE_FIELDS_TEXT.split())
_INSPECTION_SELECT = (
    "SELECT i.*, f.code AS feature_code, m.code AS member_code "
    "FROM feature_inspections i "
    "JOIN terrain_features f ON f.id = i.feature_id "
    "JOIN members m ON m.id = i.member_id "
)
_INSPECTION_FIELDS_TEXT = "id feature_code member_code inspected_at result landing_condition notes"
_INSPECTION_FIELDS: tuple[str, ...] = tuple(_INSPECTION_FIELDS_TEXT.split())


def _feature_dict(row: sqlite3.Row, as_of: date) -> dict[str, object]:
    feature = records.row_dict(row, _FEATURE_FIELDS)
    interval = vocab_terrain.FEATURE_INSPECTION_INTERVAL_DAYS[str(feature["kind"])]
    base = timeutil.parse_stored_date(str(feature["last_inspected_on"] or feature["built_on"]))
    due = base + timedelta(days=interval)
    late = max(0, (as_of - due).days)
    feature["inspection_interval_days"] = interval
    feature["next_inspection_due_on"] = timeutil.format_date(due)
    feature["inspection_overdue"] = late > 0 and feature["status"] != "retired"
    feature["overdue_days"] = late if feature["inspection_overdue"] else 0
    return feature


def get_feature(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _FEATURE_SELECT + "WHERE f.code = ?", code, "feature", "feature_not_found"
    )
    return _feature_dict(row, as_of_date(as_of))


def create_feature(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    size_m: int,
    kind: str,
    zone_code: str,
    difficulty: str = "medium",
    built_on: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "feature code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_kind = validation.require_choice(kind, "kind", vocab_terrain.FEATURE_KINDS)
    clean_difficulty = validation.require_choice(
        difficulty, "difficulty", vocab_terrain.FEATURE_DIFFICULTIES
    )
    size = validation.require_int(
        size_m, "size_m", minimum=1, maximum=vocab_terrain.MAX_FEATURE_SIZE_M
    )
    built = past_date(built_on, "built_on")
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        zone = zones.get_zone(store.conn, zone_code)
        if zone["kind"] != "terrain_park":
            raise ValidationError(
                f"zone {zone['code']} is a {zone['kind']}, not a terrain_park",
                code="zone_not_terrain_park",
            )
        records.ensure_code_available(
            store.conn, "terrain_features", clean_code, "feature", "duplicate_feature_code"
        )
        store.insert_audited(
            actor,
            "create",
            "terrain_feature",
            "INSERT INTO terrain_features(code, zone_id, name, kind, difficulty, status, "
            "built_on, size_m, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'open', ?, ?, ?, ?, ?)",
            (
                clean_code,
                zone["id"],
                clean_name,
                clean_kind,
                clean_difficulty,
                timeutil.format_date(built),
                size,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "zone": zone["code"], "kind": clean_kind},
        )
    return get_feature(store.conn, clean_code)


def list_features(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    difficulty: str | None = None,
    zone_code: str | None = None,
    overdue_only: bool = False,
    as_of: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_terrain.FEATURE_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab_terrain.FEATURE_KINDS)
    clean_difficulty = validation.optional_choice(
        difficulty, "difficulty", vocab_terrain.FEATURE_DIFFICULTIES
    )
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    when = as_of_date(as_of)
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _FEATURE_SELECT + "WHERE (? IS NULL OR f.status = ?) AND (? IS NULL OR f.kind = ?) "
        "AND (? IS NULL OR f.difficulty = ?) AND (? IS NULL OR f.zone_id = ?) "
        "AND (? IS NULL OR f.code LIKE ? ESCAPE '\\' OR f.name LIKE ? ESCAPE '\\') "
        "ORDER BY f.code",
        (clean_status,) * 2
        + (clean_kind,) * 2
        + (clean_difficulty,) * 2
        + (zone_pk,) * 2
        + (pattern,) * 3,
    ).fetchall()
    found = [_feature_dict(row, when) for row in rows]
    return [f for f in found if f["inspection_overdue"]] if overdue_only else found


def latest_inspection(conn: sqlite3.Connection, feature_id: int) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM feature_inspections WHERE feature_id = ? "
        "ORDER BY inspected_at DESC, id DESC LIMIT 1",
        (feature_id,),
    ).fetchone()
    return row


def blocking_closures(conn: sqlite3.Connection, feature_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT code FROM feature_closures WHERE feature_id = ? "
        "AND status IN ('scheduled', 'active') ORDER BY starts_on, code",
        (feature_id,),
    ).fetchall()
    return [str(row["code"]) for row in rows]


def update_feature(
    store: Store,
    actor: str,
    code: str,
    *,
    name: str | None = None,
    size_m: int | None = None,
    difficulty: str | None = None,
    notes: str | None = None,
) -> dict[str, object]:
    """Correct feature facts; retired features are frozen history."""
    updates: dict[str, object] = {}
    if name is not None:
        updates["name"] = validation.require_text(name, "name", max_length=160)
    if size_m is not None:
        updates["size_m"] = validation.require_int(
            size_m, "size_m", minimum=1, maximum=vocab_terrain.MAX_FEATURE_SIZE_M
        )
    if difficulty is not None:
        updates["difficulty"] = validation.require_choice(
            difficulty, "difficulty", vocab_terrain.FEATURE_DIFFICULTIES
        )
    if notes is not None:
        updates["notes"] = validation.optional_text(notes, "notes")
    with store.write_transaction():
        feature = get_feature(store.conn, code)
        if feature["status"] == "retired":
            raise ConflictError(
                f"feature {feature['code']} is retired and cannot be updated",
                code="feature_retired",
            )
        apply_updates(
            store,
            actor,
            table="terrain_features",
            entity="terrain_feature",
            record=feature,
            updates=updates,
        )
    return get_feature(store.conn, code)


def set_feature_status(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_terrain.FEATURE_STATUSES)
    with store.write_transaction():
        feature = get_feature(store.conn, code)
        records.require_transition(
            vocab_terrain.FEATURE_TRANSITIONS,
            str(feature["status"]),
            clean_status,
            "feature",
            str(feature["code"]),
        )
        if clean_status == "open":
            blocking = blocking_closures(store.conn, records.record_id(feature))
            if blocking:
                raise ConflictError(
                    f"feature {feature['code']} cannot open while closure "
                    f"{', '.join(blocking)} is scheduled or active",
                    code="feature_closure_blocking",
                )
            latest = latest_inspection(store.conn, records.record_id(feature))
            if latest is not None and latest["result"] == "fail":
                raise ConflictError(
                    f"feature {feature['code']} failed its latest inspection at "
                    f"{latest['inspected_at']}; a passing inspection must reopen it",
                    code="feature_inspection_failed",
                )
        store.conn.execute(
            "UPDATE terrain_features SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), feature["id"]),
        )
        store.audit(
            actor,
            "status",
            "terrain_feature",
            records.record_id(feature),
            {"code": feature["code"], "from": feature["status"], "to": clean_status},
        )
    return get_feature(store.conn, code)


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
        member_pk = active_member_id(store.conn, member_code, "inspector")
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


def list_inspections(conn: sqlite3.Connection, feature_code: str) -> list[dict[str, object]]:
    feature = get_feature(conn, feature_code)
    return records.list_rows(
        conn,
        _INSPECTION_SELECT + "WHERE i.feature_id = ? ORDER BY i.inspected_at, i.id",
        (feature["id"],),
        _INSPECTION_FIELDS,
    )


def inspections_due(
    conn: sqlite3.Connection, *, as_of: str | None = None
) -> list[dict[str, object]]:
    when = as_of_date(as_of)
    rows = conn.execute(_FEATURE_SELECT + "WHERE f.status != 'retired' ORDER BY f.code").fetchall()
    due = [_feature_dict(row, when) for row in rows]
    return sorted(
        (f for f in due if f["inspection_overdue"]),
        key=lambda f: (str(f["next_inspection_due_on"]), str(f["code"])),
    )
