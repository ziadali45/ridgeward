"""K9 veterinary care and weight logs.

Every visit names the vet and may set the next due date; without one
the dog is due again after the default yearly interval. An injury
visit blocks deployment until a later checkup explicitly clears the
dog, so clearance is a recorded decision, never an assumption from
time passing. Weight is logged in exact tenths of a kilogram.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from ridgeward import k9_common, records, timeutil, validation, vocab_k9
from ridgeward.errors import ValidationError
from ridgeward.store import Store

_VET_SELECT = (
    "SELECT v.*, d.code AS dog_code, d.status AS dog_status "
    "FROM k9_vet_visits v JOIN k9_dogs d ON d.id = v.dog_id "
)
_VET_FIELDS_TEXT = "id dog_code dog_status on_date kind vet_name next_due_on cleared notes"
_VET_FIELDS: tuple[str, ...] = tuple(_VET_FIELDS_TEXT.split())
_WEIGHT_SELECT = (
    "SELECT w.*, d.code AS dog_code FROM k9_weight_logs w JOIN k9_dogs d ON d.id = w.dog_id "
)
_WEIGHT_FIELDS = ("id", "dog_code", "on_date", "kg_x10", "notes")


def _vet_dict(row: sqlite3.Row) -> dict[str, object]:
    visit = records.row_dict(row, _VET_FIELDS)
    visit["cleared"] = bool(visit["cleared"])
    if visit["next_due_on"] is None:
        seen = timeutil.parse_stored_date(str(visit["on_date"]))
        due = seen + timedelta(days=vocab_k9.VET_DEFAULT_INTERVAL_DAYS)
        visit["effective_due_on"] = timeutil.format_date(due)
    else:
        visit["effective_due_on"] = visit["next_due_on"]
    return visit


def _checked_dog_day(store: Store, dog_code: str, on_date: str) -> tuple[dict[str, object], date]:
    when = timeutil.parse_date(on_date, "on_date")
    if when > timeutil.today_utc():
        raise ValidationError("on_date must not be in the future", code="date_in_future")
    dog = k9_common.get_dog(store.conn, dog_code)
    if when < timeutil.parse_stored_date(str(dog["born_on"])):
        raise ValidationError("on_date must not precede the dog's birth", code="date_before_birth")
    return dog, when


def add_vet_visit(
    store: Store,
    actor: str,
    *,
    dog_code: str,
    on_date: str,
    kind: str,
    vet_name: str,
    next_due_on: str | None = None,
    cleared: bool = False,
    notes: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab_k9.VET_KINDS)
    clean_vet = validation.require_text(vet_name, "vet_name", max_length=120)
    if cleared and clean_kind == "injury":
        raise ValidationError(
            "an injury visit cannot clear the dog; clearance is a later checkup",
            code="clearance_on_injury",
        )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        dog, when = _checked_dog_day(store, dog_code, on_date)
        due_stamp = None
        if next_due_on:
            due = timeutil.parse_date(next_due_on, "next_due_on")
            if due <= when:
                raise ValidationError(
                    "next_due_on must be after on_date", code="vet_due_window_invalid"
                )
            due_stamp = timeutil.format_date(due)
        new_id = store.insert_audited(
            actor,
            "create",
            "k9_vet_visit",
            "INSERT INTO k9_vet_visits(dog_id, on_date, kind, vet_name, "
            "next_due_on, cleared, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                dog["id"],
                timeutil.format_date(when),
                clean_kind,
                clean_vet,
                due_stamp,
                1 if cleared else 0,
                clean_notes,
                stamp,
                stamp,
            ),
            {"dog": dog["code"], "kind": clean_kind, "cleared": cleared},
        )
    row = store.conn.execute(_VET_SELECT + "WHERE v.id = ?", (new_id,)).fetchone()
    return _vet_dict(row)


def list_vet_visits(
    conn: sqlite3.Connection,
    *,
    dog_code: str | None = None,
    kind: str | None = None,
) -> list[dict[str, object]]:
    clean_kind = validation.optional_choice(kind, "kind", vocab_k9.VET_KINDS)
    dog_pk = records.record_id(k9_common.get_dog(conn, dog_code)) if dog_code else None
    rows = conn.execute(
        _VET_SELECT + "WHERE (? IS NULL OR v.dog_id = ?) AND (? IS NULL OR v.kind = ?) "
        "ORDER BY d.code, v.on_date, v.id",
        (dog_pk, dog_pk, clean_kind, clean_kind),
    ).fetchall()
    return [_vet_dict(row) for row in rows]


def overdue_vet(conn: sqlite3.Connection, *, as_of: str | None = None) -> list[dict[str, object]]:
    """Non-retired dogs past their vet due date, or never seen."""
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    stamp = timeutil.format_date(when)
    rows = conn.execute(
        "SELECT d.code AS dog_code, d.status AS dog_status, "
        "h.code AS handler_code, v.on_date AS last_visit_on, "
        "v.kind AS last_visit_kind, v.next_due_on AS next_due_on "
        "FROM k9_dogs d JOIN members h ON h.id = d.handler_id "
        "LEFT JOIN k9_vet_visits v ON v.dog_id = d.id AND v.on_date <= ? "
        "AND NOT EXISTS (SELECT 1 FROM k9_vet_visits newer "
        "WHERE newer.dog_id = d.id AND newer.on_date <= ? "
        "AND (newer.on_date > v.on_date "
        "OR (newer.on_date = v.on_date AND newer.id > v.id))) "
        "WHERE d.status != 'retired' ORDER BY d.code",
        (stamp, stamp),
    ).fetchall()
    overdue = []
    for row in rows:
        if row["last_visit_on"] is None:
            overdue.append(
                {
                    "dog_code": row["dog_code"],
                    "dog_status": row["dog_status"],
                    "handler_code": row["handler_code"],
                    "last_visit_on": None,
                    "last_visit_kind": None,
                    "due_on": None,
                    "days_overdue": None,
                    "reason": "never_seen",
                }
            )
            continue
        if row["next_due_on"] is not None:
            due = timeutil.parse_stored_date(str(row["next_due_on"]))
        else:
            seen = timeutil.parse_stored_date(str(row["last_visit_on"]))
            due = seen + timedelta(days=vocab_k9.VET_DEFAULT_INTERVAL_DAYS)
        if due < when:
            overdue.append(
                {
                    "dog_code": row["dog_code"],
                    "dog_status": row["dog_status"],
                    "handler_code": row["handler_code"],
                    "last_visit_on": row["last_visit_on"],
                    "last_visit_kind": row["last_visit_kind"],
                    "due_on": timeutil.format_date(due),
                    "days_overdue": (when - due).days,
                    "reason": "overdue",
                }
            )
    overdue.sort(key=lambda item: (item["days_overdue"] is not None, -(item["days_overdue"] or 0)))
    return overdue


def add_weight(
    store: Store,
    actor: str,
    *,
    dog_code: str,
    on_date: str,
    kg_x10: int,
    notes: str = "",
) -> dict[str, object]:
    weight = validation.require_int(
        kg_x10,
        "kg_x10",
        minimum=vocab_k9.MIN_WEIGHT_KG_X10,
        maximum=vocab_k9.MAX_WEIGHT_KG_X10,
    )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        dog, when = _checked_dog_day(store, dog_code, on_date)
        previous = store.conn.execute(
            "SELECT kg_x10 FROM k9_weight_logs WHERE dog_id = ? AND on_date <= ? "
            "ORDER BY on_date DESC, id DESC LIMIT 1",
            (dog["id"], timeutil.format_date(when)),
        ).fetchone()
        new_id = store.insert_audited(
            actor,
            "create",
            "k9_weight",
            "INSERT INTO k9_weight_logs(dog_id, on_date, kg_x10, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                dog["id"],
                timeutil.format_date(when),
                weight,
                clean_notes,
                stamp,
                stamp,
            ),
            {"dog": dog["code"], "kg_x10": weight},
        )
    row = store.conn.execute(_WEIGHT_SELECT + "WHERE w.id = ?", (new_id,)).fetchone()
    record = records.row_dict(row, _WEIGHT_FIELDS)
    record["change_kg_x10"] = weight - int(previous["kg_x10"]) if previous else None
    return record


def list_weights(conn: sqlite3.Connection, dog_code: str) -> list[dict[str, object]]:
    """Weight history for one dog, oldest first, with exact changes."""
    dog_pk = records.record_id(k9_common.get_dog(conn, dog_code))
    rows = conn.execute(
        _WEIGHT_SELECT + "WHERE w.dog_id = ? ORDER BY w.on_date, w.id", (dog_pk,)
    ).fetchall()
    history = []
    previous: int | None = None
    for row in rows:
        record = records.row_dict(row, _WEIGHT_FIELDS)
        weight = int(str(record["kg_x10"]))
        record["change_kg_x10"] = weight - previous if previous is not None else None
        previous = weight
        history.append(record)
    return history
