"""K9 veterinary care and weight logs.

Every visit names the vet and may set the next due date; without one
the dog is due again after the default yearly interval. An injury
visit blocks deployment until a later checkup explicitly clears the
dog, so clearance is a recorded decision, never an assumption from
time passing. Weight is logged in exact tenths of a kilogram.
"""

from __future__ import annotations

from datetime import timedelta

from ridgeward import k9_common, records, timeutil, validation, vocab_k9
from ridgeward.errors import ValidationError
from ridgeward.k9_weights import add_weight, list_weights
from ridgeward.store import Store

__all__ = [
    "add_vet_visit",
    "add_weight",
    "list_vet_visits",
    "list_weights",
    "overdue_vet",
]

_VET_SELECT = (
    "SELECT v.*, d.code AS dog_code, d.status AS dog_status "
    "FROM k9_vet_visits v JOIN k9_dogs d ON d.id = v.dog_id "
)
_VET_FIELDS: tuple[str, ...] = records.field_tuple(
    "id dog_code dog_status on_date kind vet_name next_due_on cleared notes"
)


def _vet_dict(row: records.Row) -> dict[str, object]:
    visit = records.row_dict(row, _VET_FIELDS)
    visit["cleared"] = bool(visit["cleared"])
    if visit["next_due_on"] is None:
        seen = timeutil.parse_stored_date(str(visit["on_date"]))
        due = seen + timedelta(days=vocab_k9.VET_DEFAULT_INTERVAL_DAYS)
        visit["effective_due_on"] = timeutil.format_date(due)
    else:
        visit["effective_due_on"] = visit["next_due_on"]
    return visit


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
    with store.write_transaction():
        dog, when = k9_common.checked_dog_day(store.conn, dog_code, on_date)
        due_stamp = None
        if next_due_on:
            due = timeutil.parse_date(next_due_on, "next_due_on")
            if due <= when:
                raise ValidationError(
                    "next_due_on must be after on_date", code="vet_due_window_invalid"
                )
            due_stamp = timeutil.format_date(due)
        new_id = store.insert_stamped(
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
            ),
            {"dog": dog["code"], "kind": clean_kind, "cleared": cleared},
        )
    row = store.conn.execute(_VET_SELECT + "WHERE v.id = ?", (new_id,)).fetchone()
    return _vet_dict(row)


def list_vet_visits(
    conn: records.Connection,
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


def overdue_vet(conn: records.Connection, *, as_of: str | None = None) -> list[dict[str, object]]:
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
