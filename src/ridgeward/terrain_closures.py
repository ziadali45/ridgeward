"""Scheduled terrain-feature maintenance closures.

Closures for one feature may not overlap while scheduled or active.
Activating a closure puts the feature into maintenance; completing or
cancelling an active closure drops it to closed, pending a passing
inspection, so the work crew never hands a feature straight back to
the public.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, terrain_common, terrain_features, timeutil, validation, vocab_terrain
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_CLOSURE_SELECT = (
    "SELECT c.*, f.code AS feature_code, z.code AS zone_code "
    "FROM feature_closures c "
    "JOIN terrain_features f ON f.id = c.feature_id "
    "JOIN zones z ON z.id = f.zone_id "
)
_CLOSURE_FIELDS_TEXT = "id code feature_code zone_code starts_on ends_on reason status notes"
_CLOSURE_FIELDS: tuple[str, ...] = tuple(_CLOSURE_FIELDS_TEXT.split())


def get_closure(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _CLOSURE_SELECT + "WHERE c.code = ?", code, "closure", "closure_not_found"
    )
    return records.row_dict(row, _CLOSURE_FIELDS)


def create_closure(
    store: Store,
    actor: str,
    *,
    code: str,
    feature_code: str,
    starts_on: str,
    ends_on: str,
    reason: str,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "closure code")
    clean_reason = validation.require_text(reason, "reason", max_length=300)
    starts = timeutil.parse_date(starts_on, "starts_on")
    ends = timeutil.parse_date(ends_on, "ends_on")
    if ends < starts:
        raise ValidationError(
            f"ends_on {timeutil.format_date(ends)} is before starts_on "
            f"{timeutil.format_date(starts)}",
            code="closure_ends_before_starts",
        )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        feature = terrain_features.get_feature(store.conn, feature_code)
        if feature["status"] == "retired":
            raise ConflictError(
                f"feature {feature['code']} is retired; closures no longer apply",
                code="feature_retired",
            )
        overlap = store.conn.execute(
            "SELECT code FROM feature_closures WHERE feature_id = ? "
            "AND status IN ('scheduled', 'active') AND starts_on <= ? AND ends_on >= ? "
            "ORDER BY starts_on, code LIMIT 1",
            (feature["id"], timeutil.format_date(ends), timeutil.format_date(starts)),
        ).fetchone()
        if overlap is not None:
            raise ConflictError(
                f"closure overlaps {overlap['code']} for feature {feature['code']}",
                code="closure_overlap",
            )
        records.ensure_code_available(
            store.conn, "feature_closures", clean_code, "closure", "duplicate_closure_code"
        )
        store.insert_audited(
            actor,
            "create",
            "feature_closure",
            "INSERT INTO feature_closures(code, feature_id, starts_on, ends_on, reason, "
            "status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'scheduled', ?, ?, ?)",
            (
                clean_code,
                feature["id"],
                timeutil.format_date(starts),
                timeutil.format_date(ends),
                clean_reason,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "feature": feature["code"]},
        )
    return get_closure(store.conn, clean_code)


def list_closures(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    feature_code: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab_terrain.CLOSURE_STATUSES)
    feature_pk = (
        records.record_id(terrain_features.get_feature(conn, feature_code))
        if feature_code
        else None
    )
    pattern = validation.search_pattern(search)
    return records.list_rows(
        conn,
        _CLOSURE_SELECT + "WHERE (? IS NULL OR c.status = ?) AND (? IS NULL OR c.feature_id = ?) "
        "AND (? IS NULL OR c.code LIKE ? ESCAPE '\\' OR c.reason LIKE ? ESCAPE '\\') "
        "ORDER BY c.starts_on, c.code",
        (clean_status, clean_status, feature_pk, feature_pk, pattern, pattern, pattern),
        _CLOSURE_FIELDS,
    )


def advance_closure(store: Store, actor: str, code: str, status: str) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_terrain.CLOSURE_STATUSES)
    with store.write_transaction():
        closure = get_closure(store.conn, code)
        records.require_transition(
            vocab_terrain.CLOSURE_TRANSITIONS,
            str(closure["status"]),
            clean_status,
            "closure",
            str(closure["code"]),
        )
        feature = terrain_features.get_feature(store.conn, str(closure["feature_code"]))
        if clean_status == "active":
            if feature["status"] == "retired":
                raise ConflictError(
                    f"feature {feature['code']} is retired; the closure cannot activate",
                    code="feature_retired",
                )
            feature_status: str | None = "maintenance"
        elif closure["status"] == "active" and feature["status"] == "maintenance":
            # Completed or cancelled mid-work: closed pending inspection.
            feature_status = "closed"
        else:
            feature_status = None
        stamp = timeutil.now_stamp()
        store.conn.execute(
            "UPDATE feature_closures SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, stamp, closure["id"]),
        )
        if feature_status is not None:
            store.conn.execute(
                "UPDATE terrain_features SET status = ?, updated_at = ? WHERE id = ?",
                (feature_status, stamp, feature["id"]),
            )
        store.audit(
            actor,
            "advance",
            "feature_closure",
            records.record_id(closure),
            {
                "code": closure["code"],
                "from": closure["status"],
                "to": clean_status,
                "feature_status": feature_status,
            },
        )
    result = get_closure(store.conn, code)
    result["feature_status"] = terrain_features.get_feature(
        store.conn, str(result["feature_code"])
    )["status"]
    return result


def sync_closures(store: Store, actor: str, *, on: str | None = None) -> dict[str, object]:
    """Bring closures in line with the calendar for one day.

    Scheduled closures whose window has started activate (feature to
    maintenance); active closures whose window has ended complete
    (feature to closed pending inspection). Each move is audited
    through the same advance path a manual command would take, and a
    second sync on the same day changes nothing.
    """
    when = terrain_common.past_date(on, "on") if on else timeutil.today_utc()
    stamp = timeutil.format_date(when)
    activated: list[str] = []
    completed: list[str] = []
    with store.write_transaction():
        starting = store.conn.execute(
            "SELECT code FROM feature_closures WHERE status = 'scheduled' "
            "AND starts_on <= ? AND ends_on >= ? ORDER BY starts_on, code",
            (stamp, stamp),
        ).fetchall()
        for row in starting:
            advance_closure(store, actor, str(row["code"]), "active")
            activated.append(str(row["code"]))
        ending = store.conn.execute(
            "SELECT code FROM feature_closures WHERE status = 'active' "
            "AND ends_on < ? ORDER BY ends_on, code",
            (stamp,),
        ).fetchall()
        for row in ending:
            advance_closure(store, actor, str(row["code"]), "completed")
            completed.append(str(row["code"]))
        missed = store.conn.execute(
            "SELECT code FROM feature_closures WHERE status = 'scheduled' "
            "AND ends_on < ? ORDER BY ends_on, code",
            (stamp,),
        ).fetchall()
        for row in missed:
            advance_closure(store, actor, str(row["code"]), "completed")
            completed.append(str(row["code"]))
    return {"on": stamp, "activated": activated, "completed": completed}
